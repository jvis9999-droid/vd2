#!/usr/bin/env python3
"""Re-sync project/manifest.json scene timings to the actual narration audio.

The manifest was left on an older, longer timeline (40634 frames = 1354s) while
the pre-built voiceover.mp3 + scene-1.vtt run 1216s (36482 frames). The render
places scenes at absolute startFrame and caps the composition at totalFrames,
so the picture drifted up to 138s ahead of the narration and the last 20 scenes
never rendered at all.

This script derives each scene's true narration start from the word-level VTT
(exact token matching with interpolation for scenes whose TTS text differs, e.g.
"300" vs "three hundred") and rewrites startFrame / durationInFrames /
totalFrames to match the audio. Nothing else in the manifest is touched.

Usage:
  python scripts/sync_timing_from_vtt.py           # dry run
  python scripts/sync_timing_from_vtt.py --commit  # write manifest.json
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "project" / "manifest.json"
VTT = ROOT / "remotion-template" / "public" / "assets" / "scene-1.vtt"
VOICEOVER = ROOT / "remotion-template" / "public" / "assets" / "voiceover.mp3"
BACKUP = ROOT / "build" / "manifest_before_timing_sync.json"
FPS = 30
MIN_F, MAX_F = 60, 240  # 2s .. 8s editorial rail


def log(msg):
    print(f"[sync-timing] {msg}", flush=True)


def parse_vtt(text):
    words = []
    pat = re.compile(
        r"(\d\d):(\d\d):(\d\d)\.(\d\d\d) --> (\d\d):(\d\d):(\d\d)\.(\d\d\d)\s*\n([^\n]+)")
    for m in pat.finditer(text):
        start = (int(m.group(1)) * 3600 + int(m.group(2)) * 60
                 + int(m.group(3)) + int(m.group(4)) / 1000)
        words.append((start, m.group(9).strip()))
    return words


def norm(tok):
    return re.sub(r"[^a-z0-9]", "", tok.lower())


def scene_tokens(sentence, n):
    toks = [norm(t) for t in re.findall(r"[A-Za-z0-9']+", sentence or "")]
    return [t for t in toks if t][:n]


def match_scenes(scenes, words):
    """Monotonic exact-token matching; returns {scene_id: audio_start}."""
    starts, cursor, unmatched = {}, 0, []
    for sc in scenes:
        sid = sc.get("id")
        sentence = sc.get("sentence") or sc.get("narration") or ""
        found = None
        for n in (6, 5, 4, 3):
            toks = scene_tokens(sentence, n)
            if len(toks) < 3:
                continue
            for i in range(cursor, len(words) - len(toks) + 1):
                if [norm(w[1]) for w in words[i:i + len(toks)]] == toks:
                    found = i
                    break
            if found is not None:
                break
        if found is None:
            unmatched.append(sid)
            continue
        starts[sid] = words[found][0]
        cursor = found + 1
    return starts, unmatched


def interpolate(scenes, starts, unmatched):
    """Fill unmatched scenes uniformly between their nearest matched neighbours."""
    ids = [sc.get("id") for sc in scenes]
    matched_idx = [i for i, sid in enumerate(ids) if sid in starts]
    if not matched_idx:
        raise RuntimeError("no scene matched the VTT at all")
    for sid in unmatched:
        i = ids.index(sid)
        prev_i = max((j for j in matched_idx if j < i), default=None)
        next_i = min((j for j in matched_idx if j > i), default=None)
        if prev_i is None:
            t_next = starts[ids[next_i]]
            starts[sid] = max(0.0, t_next - (next_i - i) * 1.0)
        elif next_i is None:
            t_prev = starts[ids[prev_i]]
            avg = 5.8
            starts[sid] = t_prev + (i - prev_i) * avg
        else:
            t0, t1 = starts[ids[prev_i]], starts[ids[next_i]]
            frac = (i - prev_i) / (next_i - prev_i)
            starts[sid] = t0 + (t1 - t0) * frac
    return starts


def voiceover_frames():
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(VOICEOVER)],
        capture_output=True, text=True, check=True)
    dur = float(r.stdout.strip())
    return dur, max(1, int(round(dur * FPS)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", action="store_true")
    args = ap.parse_args()

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    scenes = manifest["scenes"]
    words = parse_vtt(VTT.read_text(encoding="utf-8"))
    log(f"vtt: {len(words)} words, last starts at {words[-1][0]:.2f}s")

    starts, unmatched = match_scenes(scenes, words)
    log(f"matched {len(starts)}/{len(scenes)} scenes exactly; "
        f"{len(unmatched)} interpolated: {unmatched}")
    starts = interpolate(scenes, starts, unmatched)

    vo_dur, total_frames = voiceover_frames()
    log(f"voiceover {vo_dur:.2f}s -> totalFrames {total_frames}")

    # ---- derive frames -----------------------------------------------------
    old_total = int(manifest.get("totalFrames") or 0)
    frame_starts = []
    for sc in scenes:
        frame_starts.append(int(round(starts[sc["id"]] * FPS)))
    # strictly increasing, >= 1 frame apart
    for i in range(1, len(frame_starts)):
        if frame_starts[i] <= frame_starts[i - 1]:
            frame_starts[i] = frame_starts[i - 1] + 1
    if frame_starts[0] < 0:
        frame_starts[0] = 0

    durations = []
    for i, st in enumerate(frame_starts):
        end = frame_starts[i + 1] if i + 1 < len(frame_starts) else total_frames
        durations.append(max(1, end - st))
    # keep the tail inside the composition
    if frame_starts[-1] + durations[-1] > total_frames:
        durations[-1] = total_frames - frame_starts[-1]

    # ---- report ------------------------------------------------------------
    drift = [(sc["id"],
              int(sc.get("startFrame") or 0) / FPS,
              starts[sc["id"]],
              int(sc.get("startFrame") or 0) / FPS - starts[sc["id"]])
             for sc in scenes]
    log("drift before fix (manifest - audio):")
    for i in (0, 24, 49, 99, 149, 187, 207):
        sid, mf, au, d = drift[i]
        log(f"  {sid:>8} manifest {mf:7.1f}s  audio {au:7.1f}s  drift {d:+6.1f}s")

    short = [(scenes[i].get("id"), d) for i, d in enumerate(durations) if d < MIN_F]
    long_ = [(scenes[i].get("id"), d) for i, d in enumerate(durations) if d > MAX_F]
    log(f"durations: min {min(durations)}f ({min(durations)/FPS:.1f}s), "
        f"max {max(durations)}f ({max(durations)/FPS:.1f}s), "
        f"avg {sum(durations)/len(durations):.0f}f")
    if short:
        log(f"WARN {len(short)} scenes under {MIN_F}f: {short[:6]}")
    if long_:
        log(f"WARN {len(long_)} scenes over {MAX_F}f: {long_[:6]}")

    # ---- write -------------------------------------------------------------
    if not args.commit:
        log("dry run (pass --commit to write)")
        return

    if not BACKUP.is_file():
        shutil.copyfile(MANIFEST, BACKUP)
        log(f"backup -> {BACKUP}")
    for sc, st, du in zip(scenes, frame_starts, durations):
        sc["startFrame"] = st
        sc["durationInFrames"] = du
        if "start_frame" in sc:
            sc["start_frame"] = st
            sc["end_frame"] = st + du
    manifest["totalFrames"] = total_frames
    MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False),
                        encoding="utf-8")
    log(f"wrote {len(scenes)} scene timings, totalFrames {old_total} -> {total_frames}")


if __name__ == "__main__":
    main()
