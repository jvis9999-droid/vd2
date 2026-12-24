#!/usr/bin/env python3
"""Footage relevance audit: judge every real-media scene's clip against its narration.

Builds labelled contact sheets from the per-scene ``_poster.jpg`` stills and asks
Gemini 2.5 Flash, panel by panel, whether the footage actually supports the
narration that plays over it. Never renders video, never reads images into the
chat - everything stays inside this script.

Usage:
  python scripts/footage_audit.py run                # audit every media scene
  python scripts/footage_audit.py run --start 1 --end 60
  python scripts/footage_audit.py report             # print last audit summary
  python scripts/footage_audit.py apply              # rewrite queries for mismatches
"""

import argparse
import base64
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "project" / "manifest.json"
PUBLIC = ROOT / "remotion-template" / "public"
REPORT = ROOT / "build" / "footage_audit.json"
SHEET_DIR = ROOT / "build" / "audit_sheets"

MODEL = os.environ.get("GOMOTION_VISION_MODEL", "gemini-3-flash-preview")
URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent?key={}"

CELL_W, CELL_H, LABEL_H = 480, 270, 46
COLS, ROWS = 4, 3

OUT_DIR = ROOT / "out" / "ep01-saturation-diving"
FRAME_DIR = ROOT / "build" / "audit_frames"
FPS = 30

GRAPHIC_COMPONENTS = {
    "ThesisStatementCard", "SilhouetteTerritoryMap", "ActorNodeBoard",
    "TelemetryCurveAndGauge", "KineticQuoteCard", "InteractiveMapPin",
    "LegalDocHighlight", "AnimatedBarChart", "SplitChecklistPanel",
}


def log(msg):
    print(f"[footage-audit] {msg}", flush=True)


def load_env():
    for env_path in (ROOT / ".env",
                     Path(r"C:\Users\iskan\.config\opencode\.env")):
        if not env_path.exists():
            continue
        for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and v and k not in os.environ:
                os.environ[k] = v


def api_keys():
    keys = [os.environ.get(f"GEMINI_API_KEY_{i}", "").strip() for i in (1, 2, 3)]
    keys = [k for k in keys if k]
    single = os.environ.get("GEMINI_API_KEY", "").strip()
    if single and single not in keys:
        keys.append(single)
    return keys


def gemini_json(prompt, image_bytes, keys, tries=12):
    """POST one sheet + prompt to Gemini, return parsed JSON (key rotation + backoff)."""
    body = {
        "contents": [{
            "parts": [
                {"inline_data": {"mime_type": "image/jpeg",
                                 "data": base64.b64encode(image_bytes).decode()}},
                {"text": prompt},
            ]
        }],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.2,
            "maxOutputTokens": 16384,
            "thinkingConfig": {"thinkingBudget": 1024},
        },
    }
    last = None
    for attempt in range(tries):
        key = keys[attempt % len(keys)]
        try:
            resp = requests.post(URL.format(MODEL, key), json=body, timeout=180)
            if resp.status_code == 429:
                last = f"429 on key {(attempt % len(keys)) + 1}"
                time.sleep(min(60, 20 + 10 * attempt))
                continue
            resp.raise_for_status()
            text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text)
        except Exception as exc:  # noqa: BLE001
            last = str(exc)[:300]
            time.sleep(4 * (attempt + 1))
    raise RuntimeError(f"Gemini call failed: {last}")


def font(size):
    for name in ("arialbd.ttf", "arial.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:  # noqa: BLE001
            continue
    return ImageFont.load_default()


def draft_video():
    """Newest rendered draft on disk (1080p master or fresh 360p pass)."""
    candidates = [OUT_DIR / "DRAFT_1080p.mp4", OUT_DIR / "DRAFT_360p.mp4"]
    candidates = [p for p in candidates if p.is_file() and p.stat().st_size > 0]
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def extract_frame(video, scene_idx, start, dur, dest):
    """Grab the mid-scene frame from the rendered draft (ground truth)."""
    if dest.is_file() and dest.stat().st_size > 2000:
        return True
    t = max(0.0, (start + dur * 0.5) / FPS)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(video),
           "-frames:v", "1", "-vf", f"scale={CELL_W}:-2", "-q:v", "4", str(dest)]
    try:
        return subprocess.run(cmd, capture_output=True, timeout=180).returncode == 0
    except Exception:  # noqa: BLE001
        return False


def load_scenes():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    video = draft_video()
    if video:
        FRAME_DIR.mkdir(parents=True, exist_ok=True)
        # Drop stills from a previous draft so this pass audits the new render.
        for old in FRAME_DIR.glob("scene_*.jpg"):
            old.unlink()
        log(f"auditing rendered frames from {video.name}")
    out = []
    for idx, scene in enumerate(manifest["scenes"], 1):
        if scene.get("component") in GRAPHIC_COMPONENTS or scene.get("media_type") == "graphic":
            continue
        still = FRAME_DIR / f"scene_{idx:02d}.jpg"
        if video and extract_frame(video, idx, int(scene.get("startFrame") or 0),
                                   int(scene.get("durationInFrames") or 0), still):
            source = still
        else:
            poster_rel = str(scene.get("poster") or "").strip()
            source = PUBLIC / poster_rel.replace("\\", "/") if poster_rel else None
            if source is None or not source.is_file():
                source = PUBLIC / "media" / f"scene_{idx:02d}_poster.jpg"
            if not source.is_file():
                continue
        out.append({
            "index": idx,
            "id": scene.get("id") or f"scene-{idx}",
            "poster": source,
            "narration": (scene.get("sentence") or scene.get("title") or "").strip(),
            "title": (scene.get("title") or "").strip(),
            "query": (scene.get("media_query") or "").strip(),
            "component": scene.get("component") or "",
        })
    return out


def build_sheets(entries):
    SHEET_DIR.mkdir(parents=True, exist_ok=True)
    for old in SHEET_DIR.glob("sheet_*.jpg"):
        old.unlink()
    label_f, small_f = font(26), font(20)
    sheets = []
    per = COLS * ROWS
    for sheet_no, start in enumerate(range(0, len(entries), per), 1):
        chunk = entries[start:start + per]
        rows = (len(chunk) + COLS - 1) // COLS
        canvas = Image.new("RGB", (COLS * CELL_W, rows * (CELL_H + LABEL_H)), (11, 14, 20))
        draw = ImageDraw.Draw(canvas)
        for pos, entry in enumerate(chunk):
            col, row = pos % COLS, pos // COLS
            x, y = col * CELL_W, row * (CELL_H + LABEL_H)
            try:
                img = Image.open(entry["poster"]).convert("RGB")
                img = img.resize((CELL_W, CELL_H))
            except Exception:  # noqa: BLE001
                img = Image.new("RGB", (CELL_W, CELL_H), (40, 40, 40))
            canvas.paste(img, (x, y))
            tag = f"S{entry['index']}"
            draw.rectangle([x, y, x + 92, y + 34], fill=(250, 204, 21))
            draw.text((x + 8, y + 4), tag, fill=(0, 0, 0), font=label_f)
            caption = entry["narration"].replace("\n", " ")[:66]
            draw.rectangle([x, y + CELL_H, x + CELL_W, y + CELL_H + LABEL_H], fill=(11, 14, 20))
            draw.text((x + 6, y + CELL_H + 12), caption, fill=(226, 232, 240), font=small_f)
        path = SHEET_DIR / f"sheet_{sheet_no:02d}.jpg"
        canvas.save(path, quality=86)
        sheets.append((path, chunk))
    return sheets


def prompt_for(chunk):
    lines = [
        "You are the footage editor for a documentary about commercial saturation diving "
        "(deep-sea divers living at 300 metres in the North Sea inside a pressurised "
        "habitat, diving bells, heliox breathing gas, hot-water suits, decompression).",
        "",
        "Each panel of the contact sheet is labelled S<number> in a yellow badge, and the "
        "narration that plays over that panel is printed under it. Judge only whether the "
        "PICTURE supports the narration - not whether the text is correct.",
        "",
        "verdict meanings:",
        '- "match": the picture genuinely illustrates or supports the narration',
        '- "partial": thematically related ocean/industrial footage but generic or weak',
        '- "mismatch": wrong subject, unrelated, or misleading for this narration',
        "",
        "For every panel return:",
        '- "label": "S<n>" exactly as shown',
        '- "shows": 4-8 words describing what is literally visible in the panel',
        '- "verdict": "match" | "partial" | "mismatch"',
        '- "fix_query": when verdict is not "match", one concrete stock-footage search '
        "query of 2-4 concrete visual nouns naming a FILMABLE subject "
        '(e.g. "diving bell underwater", "hyperbaric chamber interior", "offshore rig deck"); '
        "never an abstract concept, never a full sentence. Empty string when verdict is match.",
        "",
        "SCENES:",
    ]
    for entry in chunk:
        lines.append(f"S{entry['index']} [{entry['id']}] narration: {entry['narration']}")
    lines.append("")
    lines.append(
        'Return ONLY JSON: {"verdicts":[{"label":"S1","shows":"...","verdict":"...",'
        '"fix_query":"..."}],"summary":"one sentence"}'
    )
    return "\n".join(lines)


def video_sig():
    video = draft_video()
    if not video:
        return "none"
    return f"{video.name}:{int(video.stat().st_mtime)}"


def write_report(verdicts, sig, partial):
    verdicts = sorted(verdicts, key=lambda v: v["index"])
    counts = {}
    for v in verdicts:
        counts[v["verdict"]] = counts.get(v["verdict"], 0) + 1
    report = {
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "model": MODEL,
        "video_sig": sig,
        "partial": partial,
        "total": len(verdicts),
        "counts": counts,
        "verdicts": verdicts,
    }
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def run(start=None, end=None):
    load_env()
    keys = api_keys()
    if not keys:
        sys.exit("no GEMINI_API_KEY found in environment or .env")
    entries = load_scenes()
    if start or end:
        entries = [e for e in entries if (start or 1) <= e["index"] <= (end or 10**6)]

    # Resume: keep verdicts already collected for this same draft video, so a
    # mid-run 429 never throws away completed sheets.
    sig = video_sig()
    prior = {}
    if REPORT.is_file():
        try:
            old_report = json.loads(REPORT.read_text(encoding="utf-8"))
            if old_report.get("video_sig") == sig:
                prior = {v["id"]: v for v in old_report.get("verdicts", [])}
        except Exception:  # noqa: BLE001
            prior = {}
    todo = [e for e in entries if e["id"] not in prior]
    log(f"{len(entries)} media scenes to audit: {len(prior)} already done, "
        f"{len(todo)} to go, {len(keys)} Gemini key(s)")
    sheets = build_sheets(todo)
    verdicts = list(prior.values())
    for sheet_no, (path, chunk) in enumerate(sheets, 1):
        log(f"sheet {sheet_no}/{len(sheets)} ({len(chunk)} panels)")
        data = gemini_json(prompt_for(chunk), path.read_bytes(), keys)
        got = {v.get("label"): v for v in data.get("verdicts", [])}
        for entry in chunk:
            v = got.get(f"S{entry['index']}", {})
            verdicts.append({
                "index": entry["index"],
                "id": entry["id"],
                "narration": entry["narration"],
                "query": entry["query"],
                "shows": v.get("shows", ""),
                "verdict": v.get("verdict", "unknown"),
                "fix_query": (v.get("fix_query") or "").strip(),
            })
        write_report(verdicts, sig, partial=True)
        time.sleep(1)

    report = write_report(verdicts, sig, partial=False)
    log(f"counts: {report['counts']}")
    log(f"report -> {REPORT}")
    print_report(report)
    return report


def print_report(report):
    bad = [v for v in report["verdicts"] if v["verdict"] in ("mismatch", "unknown")]
    weak = [v for v in report["verdicts"] if v["verdict"] == "partial"]
    print(f"\nMISMATCH ({len(bad)}):")
    for v in bad:
        print(f"  S{v['index']:>3} {v['id']:<10} shows={v['shows']!r:<45} "
              f"narr={v['narration'][:58]!r} fix={v['fix_query']!r}")
    print(f"\nPARTIAL ({len(weak)}):")
    for v in weak:
        print(f"  S{v['index']:>3} {v['id']:<10} shows={v['shows']!r:<45} "
              f"narr={v['narration'][:58]!r} fix={v['fix_query']!r}")


def report_only():
    if not REPORT.is_file():
        sys.exit(f"no report at {REPORT} - run `footage_audit.py run` first")
    print_report(json.loads(REPORT.read_text(encoding="utf-8")))


def apply_fixes(min_verdict=("mismatch",), clear_media=True, dry_run=True):
    """Rewrite media_query/fallback_queries for flagged scenes; optionally clear
    the local media/poster fields so the cloud prepare step re-fetches them."""
    if not REPORT.is_file():
        sys.exit(f"no report at {REPORT} - run `footage_audit.py run` first")
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    flagged = {v["id"]: v for v in report["verdicts"]
               if v["verdict"] in min_verdict and v.get("fix_query")}
    changed = 0
    for scene in manifest["scenes"]:
        sid = scene.get("id")
        if sid not in flagged:
            continue
        fix = flagged[sid]["fix_query"]
        old_q = scene.get("media_query", "")
        scene["media_query"] = fix
        fbs = [f for f in (scene.get("fallback_queries") or []) if f != fix]
        fbs = ([old_q] if old_q and old_q != fix else []) + fbs
        scene["fallback_queries"] = (fbs + ["industrial offshore deck", "north sea waves"])[:3]
        if clear_media:
            scene["media"] = ""
            scene["poster"] = ""
            scene["media_source"] = "RE-FETCH PENDING"
        changed += 1
        flag = "DRY " if dry_run else "FIX"
        log(f"{flag} S{scene.get('id')}: '{old_q}' -> '{fix}'")
    if not dry_run:
        MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        log(f"manifest updated for {changed} scenes -> {MANIFEST}")
    else:
        log(f"dry run: {changed} scenes would be updated (pass --commit to write)")


def main():
    load_env()
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    run_p = sub.add_parser("run")
    run_p.add_argument("--start", type=int)
    run_p.add_argument("--end", type=int)
    sub.add_parser("report")
    fix_p = sub.add_parser("apply")
    fix_p.add_argument("--only-mismatch", action="store_true",
                       help="also rewrite 'partial' scenes")
    fix_p.add_argument("--commit", action="store_true", help="write manifest.json")
    args = ap.parse_args()

    if args.cmd == "run" or args.cmd is None:
        run(args.start, args.end)
    elif args.cmd == "report":
        report_only()
    elif args.cmd == "apply":
        levels = ("mismatch", "partial") if args.only_mismatch else ("mismatch",)
        apply_fixes(levels, dry_run=not args.commit)


if __name__ == "__main__":
    main()
