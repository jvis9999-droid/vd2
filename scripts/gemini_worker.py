#!/usr/bin/env python3
"""
Gemini Worker — orchestrator-side vision, image-gen, and text generation.

Any active chat model (Qwen, Kimi, GLM, Nemotron) acts as the code/shell
orchestrator and MUST invoke this script for ALL:
  - video analysis (analyze-video)
  - B-roll / QA image audits (audit-image)
  - script/manifest planning & text generation (generate-text)
  - cutaway / illustration image generation (generate-image)

Never read .mp4/.jpg/.png into chat context directly.

Models & retry strategy:
  - analyze-video, audit-image, generate-text:
      gemini-3.5-flash-lite (primary) -> gemini-3.8-flash (fallback)
      4s retry backoff on 429
  - generate-image:
      gemini-3.1-flash-lite-image (15s timeout)
      Falls back to procedural Pillow rendering on failure.

Env:
  GEMINI_API_KEY or GEMINI_API_KEY_1 from .env

Usage:
  python scripts/gemini_worker.py analyze-video --video out/DRAFT_360p.mp4 --prompt "..."
  python scripts/gemini_worker.py audit-image --image out/qa_grid.jpg --sentence "..."
  python scripts/gemini_worker.py generate-text --prompt "..." [--json]
  python scripts/gemini_worker.py generate-image --prompt "..." --output assets/cutaways/01_foo.png
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
PRIMARY_MODEL = "gemini-3.5-flash-lite"
FALLBACK_MODEL = "gemini-3.8-flash"
IMAGE_MODEL = "gemini-3.1-flash-lite-image"
RETRY_WAIT = 4  # seconds between 429 retries
IMAGE_TIMEOUT = 15  # seconds for image generation
MAX_RETRIES = 4

# House style suffix for cutaway prompts
CUTAWAY_STYLE_SUFFIX = (
    ", clean 3D technical X-ray cutaway diagram on a solid dark obsidian "
    "background (#0B0E14), electric cyan (#00D2FF) and warm amber (#F59E0B) "
    "highlights, crisp blueprint lighting, metallic steel shading, "
    "strictly zero text, no letters, no numbers, no labels, no watermarks"
)

ROOT = Path(__file__).resolve().parents[1]


def get_api_key() -> str:
    """Load API key from .env or environment."""
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY_1")
    if not key:
        raise RuntimeError("GEMINI_API_KEY (or GEMINI_API_KEY_1) not set in .env")
    return key


def get_client():
    """Create and return a google-genai client."""
    from google import genai
    return genai.Client(api_key=get_api_key())


# ---------------------------------------------------------------------------
# Text / Vision generation with 429 retry + fallback
# ---------------------------------------------------------------------------

def _call_model(client, model: str, contents, config=None) -> str:
    """Single call to a Gemini model. Returns text or raises."""
    from google.genai import types
    kwargs = {"model": model, "contents": contents}
    if config:
        kwargs["config"] = config
    response = client.models.generate_content(**kwargs)
    return response.text or ""


def generate_with_retry(client, prompt: str, contents=None,
                        json_mode: bool = False, max_tokens: int = 8192) -> str:
    """
    Call primary model; on 429 retry with 4s backoff; on exhaustion try fallback.
    Returns the model's text response.
    """
    from google.genai import types

    if contents is None:
        contents = prompt

    config = types.GenerateContentConfig(
        temperature=0.3,
        max_output_tokens=max_tokens,
    )
    if json_mode:
        config.response_mime_type = "application/json"

    models = [PRIMARY_MODEL, FALLBACK_MODEL]
    last_error = None

    for model_idx, model in enumerate(models):
        for attempt in range(MAX_RETRIES):
            try:
                text = _call_model(client, model, contents, config)
                return text
            except Exception as exc:
                err_str = str(exc)
                last_error = exc
                if "429" in err_str or "RESOURCE_EXHAUSTED" in err_str or "quota" in err_str.lower():
                    wait = RETRY_WAIT * (attempt + 1)
                    print(f"[gemini_worker] 429 on {model} (attempt {attempt+1}/{MAX_RETRIES}), waiting {wait}s...")
                    time.sleep(wait)
                else:
                    # Non-retryable error, try fallback model
                    print(f"[gemini_worker] Error on {model}: {err_str[:200]}")
                    break

    # All retries exhausted, raise
    raise RuntimeError(f"All Gemini models failed after retries: {last_error}")


# ---------------------------------------------------------------------------
# analyze-video mode
# ---------------------------------------------------------------------------

def analyze_video(args) -> int:
    """Send a video (or extracted frames) to Gemini for analysis."""
    client = get_client()
    video_path = Path(args.video)
    if not video_path.exists():
        print(f"[gemini_worker] ERROR: video not found: {video_path}")
        return 1

    # For 360p drafts, extract a grid or sample frames via ffmpeg
    import subprocess
    import tempfile

    tmp_frames = []
    try:
        # Extract up to 6 evenly spaced frames from the video
        duration_result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(video_path)],
            capture_output=True, text=True, timeout=10
        )
        duration = float(duration_result.stdout.strip() or "30")
        n_frames = min(6, max(3, int(duration / 10)))

        for i in range(n_frames):
            ts = (duration / n_frames) * (i + 0.5)
            tmp = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False, dir=str(video_path.parent))
            tmp.close()
            subprocess.run(
                ["ffmpeg", "-ss", str(ts), "-i", str(video_path),
                 "-vframes", "1", "-q:v", "3", tmp.name],
                capture_output=True, timeout=15
            )
            if Path(tmp.name).stat().st_size > 0:
                tmp_frames.append(Path(tmp.name))
    except Exception as e:
        print(f"[gemini_worker] Frame extraction warning: {e}")

    if not tmp_frames:
        print("[gemini_worker] ERROR: Could not extract frames from video")
        return 1

    # Build multimodal contents
    from google.genai import types
    parts = [{"text": args.prompt}]
    for frame in tmp_frames:
        img_bytes = frame.read_bytes()
        parts.append(types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"))

    contents = parts
    text = generate_with_retry(client, args.prompt, contents=contents, json_mode=args.json)
    print(text)

    # Cleanup temp frames
    for f in tmp_frames:
        f.unlink(missing_ok=True)

    return 0


# ---------------------------------------------------------------------------
# audit-image mode
# ---------------------------------------------------------------------------

def audit_image(args) -> int:
    """Send an image + narration context to Gemini for visual audit."""
    client = get_client()
    image_path = Path(args.image)
    if not image_path.exists():
        print(f"[gemini_worker] ERROR: image not found: {image_path}")
        return 1

    prompt = args.prompt or (
        "Audit this frame against the narration below. "
        "Does the visual match the topic? Flag: wrong subject, watermarks, "
        "AI-fantasy, abstract filler on concrete beats, blank frames. "
        "Respond with ACCEPT or REJECT and a short reason."
    )
    if args.sentence:
        prompt += f'\nNarration: "{args.sentence}"'

    from google.genai import types
    img_bytes = image_path.read_bytes()
    mime = "image/png" if image_path.suffix.lower() == ".png" else "image/jpeg"

    contents = [
        types.Part.from_bytes(data=img_bytes, mime_type=mime),
        prompt,
    ]

    text = generate_with_retry(client, prompt, contents=contents, json_mode=args.json)
    print(text)
    return 0


# ---------------------------------------------------------------------------
# generate-text mode
# ---------------------------------------------------------------------------

def generate_text(args) -> int:
    """Generate text (script, manifest plan, etc.) via Gemini."""
    client = get_client()
    text = generate_with_retry(client, args.prompt, json_mode=args.json)
    print(text)
    return 0


# ---------------------------------------------------------------------------
# generate-image mode
# ---------------------------------------------------------------------------

def generate_image(args) -> int:
    """Generate an image via gemini-3.1-flash-lite-image (15s timeout)."""
    client = get_client()
    prompt = args.prompt
    if args.cutaway:
        prompt += CUTAWAY_STYLE_SUFFIX

    output_path = Path(args.output) if args.output else ROOT / "assets" / "generated.png"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    image = None
    try:
        from google.genai import types
        import concurrent.futures

        def _gen():
            response = client.models.generate_content(
                model=IMAGE_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_modalities=["TEXT", "IMAGE"],
                ),
            )
            for candidate in response.candidates or []:
                for part in candidate.content.parts:
                    inline = getattr(part, "inline_data", None)
                    if inline and inline.data:
                        return Image.open(io.BytesIO(inline.data))
            return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(_gen)
            image = future.result(timeout=IMAGE_TIMEOUT)

    except Exception as exc:
        print(f"[gemini_worker] Image generation failed: {exc}")

    if image is None:
        # Fallback to procedural Pillow rendering
        print(f"[gemini_worker] Falling back to procedural Pillow cutaway...")
        _procedural_cutaway(output_path, args.stem or output_path.stem)
        print(f"[gemini_worker] Wrote procedural cutaway: {output_path}")
        return 0

    image.convert("RGB").save(output_path, format="PNG")
    print(f"[gemini_worker] Wrote AI-generated image: {output_path}")
    return 0


def _procedural_cutaway(output_path: Path, stem: str) -> None:
    """Generate a solid high-contrast shaded 3D-style engineering cross-section."""
    from PIL import Image, ImageDraw, ImageFilter
    import math
    import random

    img = Image.new('RGB', (1920, 1080), color='#0B0E14')
    draw = ImageDraw.Draw(img)

    # Metallic steel gradient (vertical)
    for y in range(1080):
        shade = int(11 + (y / 1080) * 35)
        color = (shade, shade + 3, shade + 6)
        draw.line([(0, y), (1920, y)], fill=color)

    # Cyan heliox loops (glowing curves)
    for i in range(4):
        offset = i * 90
        points = []
        for t in range(0, 360, 4):
            x = 960 + int((350 - offset * 0.4) * math.cos(math.radians(t)))
            y = 540 + int((250 - offset * 0.3) * math.sin(math.radians(t)))
            points.append((x, y))
        if len(points) > 2:
            draw.line(points + [points[0]], fill='#00D2FF', width=3)

    # Amber hot-water flow lines (diagonal pipes)
    for i in range(7):
        x_start = 150 + i * 270
        for y_off in range(0, 4):
            y1 = 50 + y_off * 260
            draw.line([(x_start, y1), (x_start + 80, y1 + 240)], fill='#F59E0B', width=4)

    # Steel cylinder/pipe cross-sections
    random.seed(hash(stem) % 2000)
    for _ in range(12):
        cx = random.randint(200, 1720)
        cy = random.randint(150, 930)
        r = random.randint(25, 60)
        # Shaded circle (metallic gradient effect)
        for dr in range(r, 0, -1):
            shade = max(20, 80 - dr)
            color = (shade, shade + 5, shade + 10)
            draw.ellipse([cx - dr, cy - dr, cx + dr, cy + dr], fill=color)
        # Highlight edge
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline='#334455', width=2)

    # Rising cyan bubbles (gas)
    for _ in range(50):
        bx = random.randint(100, 1820)
        by = random.randint(100, 980)
        radius = random.randint(3, 10)
        alpha = random.randint(100, 200)
        draw.ellipse([bx - radius, by - radius, bx + radius, by + radius],
                     fill=(0, 210, 255, alpha))

    # Apply subtle glow
    img = img.filter(ImageFilter.GaussianBlur(radius=1.2))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format='PNG')


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Gemini Worker for orchestrator-side vision, image-gen, and text."
    )
    sub = parser.add_subparsers(dest="mode", required=True)

    # analyze-video
    p_vid = sub.add_parser("analyze-video", help="Analyze video frames via Gemini Vision")
    p_vid.add_argument("--video", required=True, help="Path to .mp4 video")
    p_vid.add_argument("--prompt", required=True, help="Analysis prompt")
    p_vid.add_argument("--json", action="store_true", help="Request JSON response")

    # audit-image
    p_img = sub.add_parser("audit-image", help="Audit a single image against narration")
    p_img.add_argument("--image", required=True, help="Path to image file")
    p_img.add_argument("--sentence", default="", help="Narration sentence for context")
    p_img.add_argument("--prompt", default="", help="Custom audit prompt")
    p_img.add_argument("--json", action="store_true", help="Request JSON response")

    # generate-text
    p_txt = sub.add_parser("generate-text", help="Generate text via Gemini")
    p_txt.add_argument("--prompt", required=True, help="Text generation prompt")
    p_txt.add_argument("--json", action="store_true", help="Request JSON response")

    # generate-image
    p_gen = sub.add_parser("generate-image", help="Generate image via Gemini (15s timeout)")
    p_gen.add_argument("--prompt", required=True, help="Image generation prompt")
    p_gen.add_argument("--output", default="", help="Output PNG path")
    p_gen.add_argument("--cutaway", action="store_true", help="Apply cutaway house style suffix")
    p_gen.add_argument("--stem", default="", help="Filename stem for procedural fallback")

    args = parser.parse_args()

    if args.mode == "analyze-video":
        sys.exit(analyze_video(args))
    elif args.mode == "audit-image":
        sys.exit(audit_image(args))
    elif args.mode == "generate-text":
        sys.exit(generate_text(args))
    elif args.mode == "generate-image":
        sys.exit(generate_image(args))


if __name__ == "__main__":
    main()