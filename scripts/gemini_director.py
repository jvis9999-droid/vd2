#!/usr/bin/env python3
"""Gemini Visual Director & Vision QA Bridge for Property Disaster factory.

Uses the free gemini-2.5-flash model via REST API (no google-genai dependency required).
GEMINI_API_KEY is loaded from .env or environment variables.

Modes:
  --mode plan        Read Whisper timestamps + script, generate current_manifest.json
                     (14-16 scenes/min, 45% .mp4 B-roll / 35% Ken Burns / 20% graphics).
  --mode verify_media Upload output/media_check_grid.jpg to Gemini Vision;
                     verify each thumbnail vs spoken narration; output replacement queries.
  --mode verify_draft Upload output/qa_grid.jpg to Gemini Vision;
                     verify rendered draft frames vs narration; output CSS/prop fixes.

Env:
  GEMINI_API_KEY  (from .env or shell environment)
"""

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DRAFTS_DIR = PROJECT_ROOT / "drafts"
ASSETS_DIR = PROJECT_ROOT / "assets"
PUBLIC_DIR = PROJECT_ROOT / "remotion-template" / "public"
OUTPUT_DIR = PROJECT_ROOT / "output"
CURRENT_MANIFEST = PROJECT_ROOT / "remotion-template" / "src" / "current_manifest.json"

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"

THEME_PRIMARY = "#FACC15"
THEME_SECONDARY = "#FF2E93"  # Yellow+Pink mix
THEME_BG = "#0D0F12"

FPS = 30

INFOGRAPHIC_TEMPLATES = [
    "StatCounter", "HighlightBox", "ThesisBanner", "PinboardCompare",
    "OutlineMap", "DossierChecklist", "SimpleLineChart", "RadialGauge", "NodeFlow",
]
BROLL_TEMPLATES = ["AnnotatedBrollFrame"]


def gemini_call(prompt_text: str, image_paths: list[Path] | None = None,
                response_mime_type: str = "application/json", max_retries: int = 3) -> str:
    """Call gemini-2.5-flash via REST API. Returns raw text."""
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY not set in .env or environment")

    parts = [{"text": prompt_text}]
    if image_paths:
        for p in image_paths:
            if not p.exists():
                continue
            import base64
            data = base64.b64encode(p.read_bytes()).decode("utf-8")
            mime = "image/jpeg" if p.suffix.lower() in (".jpg", ".jpeg") else "image/png"
            parts.append({
                "inlineData": {"mimeType": mime, "data": data}
            })

    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "responseMimeType": response_mime_type,
            "temperature": 0.4,
            "topP": 0.9,
            "topK": 40,
        },
    }

    last_err = None
    for attempt in range(max_retries):
        try:
            resp = requests.post(GEMINI_URL, json=payload, timeout=120)
            if resp.status_code == 200:
                data = resp.json()
                candidates = data.get("candidates", [])
                if candidates:
                    return candidates[0]["content"]["parts"][0].get("text", "")
                raise RuntimeError(f"No candidates in Gemini response: {data}")
            else:
                last_err = f"HTTP {resp.status_code}: {resp.text[:500]}"
        except Exception as e:
            last_err = str(e)
        time.sleep(2 ** attempt)

    raise RuntimeError(f"Gemini API failed after {max_retries} retries: {last_err}")


def extract_json(text: str) -> dict:
    """Extract JSON object from Gemini text response (handles code fences)."""
    text = text.strip()
    # Remove markdown code fences
    text = re.sub(r"^```json\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"^```\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"\s*```$", "", text, flags=re.MULTILINE)
    return json.loads(text)


def load_whisper_timestamps() -> dict:
    """Load Whisper word-level timestamps from drafts/whisper_timestamps.json."""
    candidates = [
        DRAFTS_DIR / "whisper_timestamps.json",
        DRAFTS_DIR / "whisper.json",
        DRAFTS_DIR / "word_timestamps.json",
    ]
    for c in candidates:
        if c.exists():
            return json.loads(c.read_text(encoding="utf-8"))
    # Fallback: try any json in drafts with word-level data
    for c in sorted(DRAFTS_DIR.glob("*.json")):
        try:
            data = json.loads(c.read_text(encoding="utf-8"))
            if isinstance(data, dict) and ("words" in data or "segments" in data):
                return data
        except Exception:
            continue
    raise FileNotFoundError(
        "No whisper_timestamps.json found in drafts/. Run sync_manifest.py first."
    )


def load_script_text() -> str:
    """Load the full narration text from drafts/script_part1.txt (+ part2, part3)."""
    parts = []
    for i in range(1, 4):
        p = DRAFTS_DIR / f"script_part{i}.txt"
        if p.exists():
            parts.append(p.read_text(encoding="utf-8").strip())
    if parts:
        return " ".join(parts)
    raise FileNotFoundError("No drafts/script_part1.txt found.")


def estimate_scene_durations(words_with_ts: list[dict], total_seconds: float,
                             scene_count: int) -> list[dict]:
    """Distribute scenes across audio with pacing: hook 2-3s, body 3-4.5s, deep 4.5-6.5s."""
    scenes = []
    remaining = total_seconds
    idx = 0
    n_words = len(words_with_ts)

    while remaining > 0.5 and idx < n_words:
        # Determine pacing tier by position in audio
        pct_done = (total_seconds - remaining) / total_seconds if total_seconds > 0 else 0
        if pct_done < 0.25:
            target_dur = 2.5  # hook
        elif pct_done < 0.70:
            target_dur = 3.75  # body
        else:
            target_dur = 5.5  # deep dive

        dur = min(target_dur, remaining)
        start_word = words_with_ts[idx]["start"] if idx < n_words else 0
        end_idx = min(idx + max(1, int(dur * 2)), n_words - 1)
        end_word = words_with_ts[end_idx]["end"] if end_idx < n_words else total_seconds

        scenes.append({
            "start_sec": round(start_word, 3),
            "end_sec": round(end_word, 3),
            "duration_sec": round(end_word - start_word, 3),
            "word_index": idx,
        })
        remaining -= dur
        idx = end_idx + 1

    return scenes


def build_plan_prompt(script_text: str, whisper_data: dict, theme: str) -> str:
    words = whisper_data.get("words", [])
    if not words:
        segments = whisper_data.get("segments", [])
        words = []
        for seg in segments:
            words.extend(seg.get("words", []))

    total_seconds = max((w.get("end", 0) for w in words), default=60)
    scene_plan = estimate_scene_durations(words, total_seconds, scene_count=15)

    # Build word list snippet for Gemini context
    word_snippet = " | ".join(
        f"{w.get('word','')}@{w.get('start',0):.1f}s" for w in words[:80]
    )

    return f"""
You are a Visual Director for a forensic-property-disaster YouTube video.
Theme: {theme} (primary #{THEME_PRIMARY} Electric Yellow, secondary #{THEME_SECONDARY} Hot Neon Pink, bg #{THEME_BG}).
Script narration: {script_text[:2000]}

Whisper word timestamps (first 80 words): {word_snippet}

Total audio duration: ~{total_seconds:.0f}s.

TASK: Generate a current_manifest.json with exactly 15 scenes (~1 scene per ~3.2s).
Pacing: hook 0:00-0:30 cuts every 2.0-3.0s; body 0:30-1:00 every 3.0-4.5s; deep 1:00+ every 4.5-6.5s.
Snap each scene's start_sec/duration_sec to the exact spoken trigger words in the whisper data above.

Scene mix (REQUIRED):
- 45% AnnotatedBrollFrame (real .mp4/.webm B-roll from Pexels/Pixabay/Wikimedia, CC0/PD/CC-BY only)
- 35% Ken Burns photo (still images, same clean sources)
- 20% motion graphics infographic (StatCounter, HighlightBox, ThesisBanner, PinboardCompare, OutlineMap, DossierChecklist, SimpleLineChart, RadialGauge, NodeFlow)

For EACH scene output:
- component: one of the template names above
- title: short uppercase headline (<= 4 words)
- subtitle/detail: narration-aligned caption
- start_sec, duration_sec: frame-accurate to whisper trigger words
- media: "" (to be filled by fetch_media.py) OR a clean filename hint
- search_queries: 2-3 concrete visual nouns ONLY (e.g. "coastal cliff waves", "cracked concrete foundation", "seawall erosion") - NO full sentences, NO AI-fantasy terms
- visual_subject: exact plain-English description of what must appear in frame
- accentColor: "#{THEME_PRIMARY}" or "#{THEME_SECONDARY}"
- media_type: "broll" for video scenes, "photo" for Ken Burns, "graphic" for infographics
- exclude_terms: ["illustration","cartoon","vector","watermark","ai","3d render","portrait"]

Output ONLY valid JSON matching current_manifest.json schema:
{{
  "chunk": "part1",
  "audio": "D:/property disaster/assets/part1.mp3",
  "theme": "{theme}",
  "fps": 30,
  "durationInFrames": {int(total_seconds * 30)},
  "scenes": [ {{ ...15 scenes... }} ],
  "generated_at": "ISO timestamp"
}}
"""


def build_verify_prompt(context: str, image_paths: list[Path]) -> str:
    return f"""
You are a Vision QA inspector for a forensic property-disaster YouTube video.
Context from previous pipeline: {context}

TASK: Inspect each frame in the uploaded contact sheet image(s).
For every scene frame, verify against its spoken narration:
(a) Is the visual relevant to the scene's visual_subject/narration?
(b) Is there real .mp4 motion (not a static photo passed off as video)?
(c) Are there zero watermarks, AI-fantasy images, Getty/Shutterstock/Alamy branding?
(d) Is there zero clipped/overflowing text on left/right edges?
(e) Are fonts readable (>=36px labels, >=56px stats)?

Output ONLY valid JSON:
{{
  "passed": true/false,
  "failing_scenes": [
    {{"scene_idx": 0, "issue": "watermark visible", "fix": "replacement_query: coastal cliff waves"}},
    {{"scene_idx": 2, "issue": "text clipped on right edge", "fix": "css: reduce headline fontSize to 52px"}}
  ],
  "replacement_queries": ["coastal cliff waves", "cracked foundation", "seawall erosion"],
  "css_fixes": ["StatCounter fontSize 64px -> 52px", "ThesisBanner width 82% padding 0 8%"]
}}
"""


def mode_plan(theme: str = "yellow_pink"):
    whisper = load_whisper_timestamps()
    script = load_script_text()
    prompt = build_plan_prompt(script, whisper, theme)
    text = gemini_call(prompt, response_mime_type="application/json")
    manifest = extract_json(text)
    CURRENT_MANIFEST.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[PLAN] Wrote {CURRENT_MANIFEST} with {len(manifest.get('scenes',[]))} scenes")
    return manifest


def mode_verify_media(grid_path: Path = OUTPUT_DIR / "media_check_grid.jpg"):
    if not grid_path.exists():
        raise FileNotFoundError(f"{grid_path} not found. Run fetch_media.py first.")
    context = "Verify media thumbnails against scene visual_subjects. Check for watermarks, AI-fantasy, wrong setting."
    text = gemini_call(build_verify_prompt(context, [grid_path]), image_paths=[grid_path])
    result = extract_json(text)
    print(json.dumps(result, indent=2))
    return result


def mode_verify_draft(grid_path: Path = OUTPUT_DIR / "qa_grid.jpg"):
    if not grid_path.exists():
        raise FileNotFoundError(f"{grid_path} not found. Run visual_qa.py first.")
    context = "Verify rendered draft frames against spoken narration. Check text clipping, watermarks, relevance."
    text = gemini_call(build_verify_prompt(context, [grid_path]), image_paths=[grid_path])
    result = extract_json(text)
    print(json.dumps(result, indent=2))
    return result


def main():
    parser = argparse.ArgumentParser(description="Gemini Visual Director for Property Disaster")
    parser.add_argument("--mode", required=True, choices=["plan", "verify_media", "verify_draft"])
    parser.add_argument("--theme", default="yellow_pink", help="yellow or yellow_pink")
    parser.add_argument("--grid", default=None, help="Path to contact sheet image")
    args = parser.parse_args()

    if not GEMINI_API_KEY:
        print("ERROR: GEMINI_API_KEY not set in .env or environment")
        sys.exit(1)

    if args.mode == "plan":
        mode_plan(args.theme)
    elif args.mode == "verify_media":
        path = Path(args.grid) if args.grid else OUTPUT_DIR / "media_check_grid.jpg"
        mode_verify_media(path)
    elif args.mode == "verify_draft":
        path = Path(args.grid) if args.grid else OUTPUT_DIR / "qa_grid.jpg"
        mode_verify_draft(path)


if __name__ == "__main__":
    main()
