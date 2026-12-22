#!/usr/bin/env python3
"""
build_audio.py — 3-mode audio switcher for vidrush documentary.

Modes (set "audio_engine" in project/<episode>/manifest.json; default "edge-tts"):

  1. edge-tts  (default): free, zero-quota .mp3 narration via Microsoft edge-tts.
     Voice: en-US-AndrewMultilingualNeural, rate: +2%, pitch: +0Hz.
     Produces word-level VTT timestamps via an even split over the measured
     duration (WordBoundary events are not emitted by this voice).

  2. ai-studio: Gemini TTS (gemini-2.5-flash-preview-tts) with automatic
     multi-key rotation across GEMINI_API_KEY_1 / _2 / _3 on HTTP 429 rate
     limits. Produces an even-split word VTT (approximate timestamps).

  3. custom: use pre-made .mp3/.wav files referenced per scene via audioFile.
     If a sidecar <scene-id>.vtt exists it is reused; otherwise an even-split
     VTT is written.

Episode subfolders:
  Run with `--episode <name>` to target `project/<name>/manifest.json` and write
  audio into `project/<name>/out/` instead of the legacy `project/manifest.json`
  + `public/assets/` layout. Each episode keeps its own script.txt, manifest.json
  and out/ folder.

Outputs (legacy): public/assets/<scene-id>.mp3 + .vtt
Outputs (episode):  project/<episode>/out/<scene-id>.mp3 + .vtt
                    plus a merged project/<episode>/out/voiceover_preview.mp3
Updates the episode manifest: scenes[].audioFile, startFrame (cumulative),
durationInFrames (from ffprobe), plus top-level audio_engine.
Runs locally and on GitHub Actions (Linux). Never renders video.
"""

import asyncio
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------------------
# Episode-aware path resolution
# ---------------------------------------------------------------------------


def parse_args(argv):
    """Return (episode_name_or_None, merge_flag)."""
    episode = None
    merge = True
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("-h", "--help"):
            return ("help", None)
        if arg == "--episode" and i + 1 < len(argv):
            episode = argv[i + 1]
            i += 2
            continue
        if arg == "--no-merge":
            merge = False
            i += 1
            continue
        i += 1
    return (episode, merge)


def episode_paths(episode):
    """Return (manifest_path, assets_dir, out_dir) for an episode or legacy layout."""
    if episode:
        ep_dir = ROOT / "project" / episode
        return ep_dir / "manifest.json", ep_dir / "out", ep_dir
    # Legacy layout
    return ROOT / "project" / "manifest.json", ROOT / "public" / "assets", ROOT / "public" / "assets"


def log(msg):
    print(f"[build_audio] {msg}", flush=True)


DEFAULT_VOICE = "en-US-AndrewMultilingualNeural"
DEFAULT_RATE = "+2%"
DEFAULT_PITCH = "+0Hz"
GEMINI_TTS_MODEL = "gemini-2.5-flash-preview-tts"
FPS = 30


def gemini_keys():
    keys = []
    for i in (1, 2, 3):
        k = os.environ.get(f"GEMINI_API_KEY_{i}")
        if k:
            keys.append(k)
    if not keys and os.environ.get("GEMINI_API_KEY"):
        keys.append(os.environ["GEMINI_API_KEY"])
    return keys


def narration_text(text):
    """Add natural spoken pauses after chapter markers and headline numbers."""
    text = re.sub(r"(?i)\b(chapter\s+[a-z0-9]+)\b(?![.,;:!?])", r"\1,", text)
    number = r"(?:\d[\d,.]*|one hundred|one|two|three|four|five|six|seven|eight|nine|ten|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)"
    text = re.sub(rf"(?i)\b({number}\s+(?:billion|million|thousand|percent|psi)\b)", r"\1,", text)
    return text


TTS_PRONUNCIATION_MAP = {
    "ghost": "gohst",
    "instant": "in-stunt",
    "Forest City": "Forest City",
    "Johor": "Johor",
    "Iskandar": "Iskandar",
    "Causeway": "Causeway",
}


def spoken_text(text):
    """Apply pronunciation overrides to TTS input only; screen text unchanged."""
    for source, replacement in TTS_PRONUNCIATION_MAP.items():
        text = re.sub(rf"\b{re.escape(source)}\b", replacement, text, flags=re.IGNORECASE)
    return text


def tts_edge(text, out_mp3, out_vtt, voice=DEFAULT_VOICE, rate=DEFAULT_RATE, pitch=DEFAULT_PITCH):
    """Generate MP3 + word-level VTT via edge-tts CLI.

    edge-tts emits audio events typed "audio" (lowercase). WordBoundary events
    are not emitted by this voice, so VTT is an even split over the measured
    duration (consistent with ai-studio / custom modes).
    Retries on transient service closures (close 1006 / rate limiting).
    """
    import edge_tts

    import edge_tts.exceptions as _e

    audio_chunks = []
    # Attempt 1: Default voice. Attempt 2: Alternative voice. Attempt 3: Default voice again.
    voices = [voice, "en-US-AvaMultilingualNeural", voice]
    
    last_err = None
    for attempt in range(3):
        audio_chunks.clear()
        current_voice = voices[attempt]
        
        async def _run():
            communicate = edge_tts.Communicate(
                narration_text(spoken_text(text)), current_voice, rate=rate, pitch=pitch
            )
            async for event in communicate.stream():
                if event["type"] == "audio":
                    audio_chunks.append(event["data"])

        try:
            asyncio.run(_run())
        except _e.ConnectionClosedBeforeAudio as e:
            last_err = e
            log(f"edge-tts connection closed (attempt {attempt+1}/3) with voice {current_voice}, retrying")
            import time as _t
            _t.sleep(5 * (attempt + 1))
            continue
        except Exception as e:
            last_err = e
            break

        if audio_chunks:
            break
        last_err = last_err or RuntimeError("edge-tts returned no audio")

    if not audio_chunks:
        raise RuntimeError(f"edge-tts failed after retries: {last_err}")

    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    out_mp3.write_bytes(b"".join(audio_chunks))

    duration = wav_duration(out_mp3)
    even_split_vtt(text, duration, out_vtt)
    log(f"edge-tts: {len(text.split())} words, {duration:.2f}s")


def _ts(seconds):
    ms = int(round(seconds * 1000))
    h = ms // 3_600_000
    ms %= 3_600_000
    m = ms // 60_000
    ms %= 60_000
    s = ms // 1000
    ms %= 1000
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def tts_ai_studio(text, out_mp3, api_keys):
    """Gemini TTS with multi-key rotation on HTTP 429."""
    if not api_keys:
        raise RuntimeError("ai-studio mode needs GEMINI_API_KEY_1/2/3 (or GEMINI_API_KEY)")

    url_base = "https://generativelanguage.googleapis.com/v1beta/models/{}:streamGenerateContent?key={}"
    body = {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "responseMimeType": "audio/L16",
            "speechConfig": {
                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": "Puck"}}
            },
        },
    }
    data = json.dumps(body).encode("utf-8")

    last_err = None
    for attempt in range(len(api_keys) * 3):
        key = api_keys[attempt % len(api_keys)]
        url = url_base.format(GEMINI_TTS_MODEL, key)
        req = urllib.request.Request(
            url, data=data, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                pcm = resp.read()
            if pcm:
                import tempfile

                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                    wav_path = tmp.name
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-f", "s16le", "-ar", "24000", "-ac", "1",
                        "-i", "pipe:0", "-ar", "24000", str(out_mp3),
                    ],
                    input=pcm, check=True, capture_output=True,
                )
                return
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code == 429:
                log(f"ai-studio 429 on key index {attempt % len(api_keys)}, rotating")
                time.sleep(1)
                continue
            raise
        except Exception as e:
            last_err = e
            break
        except Exception as e:
            last_err = e
            break
    raise RuntimeError(f"ai-studio TTS failed after key rotation: {last_err}")


def even_split_vtt(text, duration_sec, out_vtt):
    """Approximate even-split word VTT (used by ai-studio / custom)."""
    words = text.split()
    if not words:
        out_vtt.write_text("WEBVTT\n\n", encoding="utf-8")
        return
    per = duration_sec / len(words)
    lines = ["WEBVTT", ""]
    t = 0.0
    for w in words:
        start = _ts(t)
        end = _ts(t + per)
        lines.append(f"{start} --> {end}")
        lines.append(w)
        lines.append("")
        t += per
    out_vtt.parent.mkdir(parents=True, exist_ok=True)
    out_vtt.write_text("\n".join(lines), encoding="utf-8")


def wav_duration(mp3_path):
    out = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(mp3_path),
        ],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return float(out)


def merge_audio(scene_mp3s, out_mp3):
    """Concatenate per-scene MP3s into a single merged preview file."""
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    concat_list = out_mp3.parent / "audio_concat.txt"
    with open(concat_list, "w") as f:
        for af in scene_mp3s:
            f.write(f"file '{af}'\n")
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", str(concat_list), "-c", "copy", str(out_mp3),
        ],
        check=True, capture_output=True,
    )
    concat_list.unlink(missing_ok=True)
    log(f"Merged {len(scene_mp3s)} scene audio files -> {out_mp3}")


def build(manifest_path, assets_dir, out_dir, merge):
    manifest = json.loads(manifest_path.read_text())
    engine = manifest.get("audio_engine", "edge-tts")
    voice = manifest.get("tts_voice") or DEFAULT_VOICE
    rate = manifest.get("tts_rate") or DEFAULT_RATE
    pitch = manifest.get("tts_pitch") or DEFAULT_PITCH
    log(f"audio_engine = {engine} | voice={voice} rate={rate} pitch={pitch}")

    api_keys = gemini_keys() if engine == "ai-studio" else []
    scenes = manifest.get("scenes", [])
    cursor = 0
    scene_mp3s = []

    for i, scene in enumerate(scenes):
        sid = scene.get("id", f"scene-{i+1}")
        sentence = scene.get("sentence") or scene.get("narration") or scene.get("text", "")
        out_mp3 = assets_dir / f"{sid}.mp3"
        out_vtt = assets_dir / f"{sid}.vtt"

        if engine == "custom":
            existing = scene.get("audioFile")
            if existing:
                src = ROOT / existing
                if src.exists():
                    import shutil
                    shutil.copyfile(src, out_mp3)
                    log(f"custom mode: copied {existing} -> {out_mp3.name}")
                else:
                    raise FileNotFoundError(
                        f"custom mode: audioFile not found for {sid}: {existing}"
                    )
            elif not out_mp3.exists():
                raise FileNotFoundError(
                    f"custom mode: no audioFile and no {assets_dir}/{sid}.mp3"
                )
            side_vtt = ROOT / scene.get("timestampFile") if scene.get("timestampFile") else None
            if side_vtt and side_vtt.exists():
                import shutil
                shutil.copyfile(side_vtt, out_vtt)
            elif out_vtt.exists():
                pass
            else:
                dur = wav_duration(out_mp3)
                even_split_vtt(sentence, dur, out_vtt)

        elif engine == "edge-tts":
            if not sentence:
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                        "-t", "1", "-ar", "24000", "-ac", "1", str(out_mp3),
                    ],
                    check=True, capture_output=True,
                )
                out_vtt.write_text("WEBVTT\n\n", encoding="utf-8")
                log(f"edge-tts: {sid} (silent placeholder, no sentence)")
            else:
                scene_rate = scene.get("tts_rate", rate)
                scene_pitch = scene.get("tts_pitch", pitch)
                tts_edge(sentence, out_mp3, out_vtt, voice=voice, rate=scene_rate, pitch=scene_pitch)
                log(f"edge-tts: {sid} ({len(sentence.split())} words) rate={scene_rate} pitch={scene_pitch}")

        elif engine == "ai-studio":
            if not sentence:
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                        "-t", "1", "-ar", "24000", "-ac", "1", str(out_mp3),
                    ],
                    check=True, capture_output=True,
                )
                out_vtt.write_text("WEBVTT\n\n", encoding="utf-8")
                log(f"ai-studio: {sid} (silent placeholder, no sentence)")
            else:
                tts_ai_studio(spoken_text(sentence), out_mp3, api_keys)
                dur = wav_duration(out_mp3)
                even_split_vtt(sentence, dur, out_vtt)
                log(f"ai-studio: {sid}")

        else:
            raise ValueError(f"unknown audio_engine: {engine}")

        duration = wav_duration(out_mp3)
        duration_in_frames = max(1, int(round(duration * FPS)))
        scene_out = {
            **scene,
            "id": sid,
            "audioFile": str(out_mp3.relative_to(ROOT)),
            "startFrame": cursor,
            "durationInFrames": duration_in_frames,
        }
        scene_out["timestampFile"] = str(out_vtt.relative_to(ROOT))
        scenes[i] = scene_out
        scene_mp3s.append(out_mp3)
        cursor += duration_in_frames

    synced = {
        **manifest,
        "scenes": scenes,
        "audio_engine": engine,
        "totalFrames": cursor,
        "tts_voice": voice,
        "tts_rate": rate,
        "tts_pitch": pitch,
    }
    manifest_path.write_text(json.dumps(synced, indent=2))
    log(f"Wrote {manifest_path} — {len(scenes)} scenes, {cursor} frames total "
        f"({cursor/FPS:.1f}s @ {FPS}fps)")

    if merge and scene_mp3s:
        merged = (out_dir or assets_dir) / "voiceover_preview.mp3"
        merge_audio(scene_mp3s, merged)
        total_dur = wav_duration(merged)
        log(f"voiceover_preview.mp3 total duration: {total_dur:.4f}s ({total_dur:.2f}s)")

    return synced


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help"):
        print("Usage: python scripts/build_audio.py [--episode <name>] [--no-merge]")
        print("")
        print("  --episode <name>   Target project/<name>/manifest.json and write audio to")
        print("                     project/<name>/out/ (default: legacy project/manifest.json")
        print("                     + public/assets/).")
        print("  --no-merge         Skip concatenating per-scene MP3s into voiceover_preview.mp3")
        print("")
        print("Generates per-scene MP3 + VTT and updates the manifest with audioFile,")
        print("startFrame and durationInFrames (edge-tts default). Never renders video.")
        return
    episode, merge = parse_args(sys.argv[1:])
    if episode == "help":
        main()
        return
    manifest_path, assets_dir, out_dir = episode_paths(episode)
    if not manifest_path.exists():
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")
    assets_dir.mkdir(parents=True, exist_ok=True)
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
    build(manifest_path, assets_dir, out_dir, merge)


if __name__ == "__main__":
    main()
