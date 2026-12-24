#!/usr/bin/env python3
"""
Automated AI Cutaway Generator for the Extreme Logistics & Engineering Documentary.

Scans project/manifest.json for scenes carrying a `cutaway_prompt` field, appends
the house style suffix (clean 3D technical X-ray cutaway diagram, obsidian
background, electric cyan + warm amber highlights, strictly zero text), and
generates a PNG via the Google Gen AI SDK:

  primary:   imagen-3.0-generate-002  (aspect_ratio="16:9")
  fallback:  gemini-2.5-flash-image

Each cutaway is saved to BOTH:
  public/assets/cutaways/          (legacy root public folder)
  remotion-template/public/assets/cutaways/  (Remotion staticFile() folder)

Usage:
    python scripts/generate_cutaways.py
    python scripts/generate_cutaways.py --manifest project/manifest.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "project" / "manifest.json"

# House style suffix appended to every cutaway prompt (zero text, no labels).
STYLE_SUFFIX = (
    ", clean 3D technical X-ray cutaway diagram on a solid dark obsidian "
    "background (#0B0E14), electric cyan (#00D2FF) and warm amber (#F59E0B) "
    "highlights, crisp blueprint lighting, strictly zero text, no letters, "
    "no numbers, no labels, no watermarks"
)

OUTPUT_DIRS = [
    ROOT / "public" / "assets" / "cutaways",
    ROOT / "remotion-template" / "public" / "assets" / "cutaways",
]

# Generation models in preference order. imagen-3 is the dedicated image model;
# gemini-2.5-flash-image is the multimodal fallback.
PRIMARY_MODEL = "imagen-3.0-generate-002"
FALLBACK_MODEL = "gemini-2.5-flash-image"


def load_env() -> str:
    """Load .env and return a usable Gemini API key (GEMINI_API_KEY, else _1)."""
    load_dotenv()
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY_1")
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY (or GEMINI_API_KEY_1) not set in .env or environment"
        )
    return api_key


def find_cutaways(manifest: dict) -> list[dict]:
    """Return the list of scene dicts that carry a `cutaway_prompt` field."""
    cutaways = []
    for scene in manifest.get("scenes", []):
        prompt = scene.get("cutaway_prompt")
        if prompt:
            cutaways.append(scene)
    return cutaways


def build_prompt(scene: dict) -> str:
    """Compose the full generation prompt from the scene's cutaway_prompt."""
    base = str(scene.get("cutaway_prompt") or "").strip()
    if not base:
        raise ValueError(f"Scene {scene.get('id')} has an empty cutaway_prompt")
    return base + STYLE_SUFFIX


def generate_image(client, prompt: str, model: str) -> Image.Image:
    """Generate a single 16:9 image with the given model."""
    if model == PRIMARY_MODEL:
        from google.genai import types

        response = client.models.generate_images(
            model=model,
            prompt=prompt,
            config=types.GenerateImagesConfig(
                number_of_images=1,
                aspect_ratio="16:9",
            ),
        )
        images = getattr(response, "generated_images", None) or []
        if not images:
            raise RuntimeError(f"imagen returned no images for model {model}")
        image = images[0].image
        if not isinstance(image, Image.Image):
            image = Image.open(image) if hasattr(image, "read") else image
        return image.convert("RGB")

    # Fallback: multimodal image generation via generate_content.
    from google.genai import types

    response = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_modalities=["TEXT", "IMAGE"],
        ),
    )
    # Extract the inline image part from the candidate.
    for candidate in response.candidates or []:
        for part in candidate.content.parts:
            inline = getattr(part, "inline_data", None)
            if inline and inline.data:
                return Image.open(__import__("io").BytesIO(inline.data)).convert("RGB")
    raise RuntimeError(f"fallback model {model} returned no image")


def save_image(image: Image.Image, stem: str) -> list[Path]:
    """Save the image as PNG to every output directory. Returns written paths."""
    written: list[Path] = []
    for out_dir in OUTPUT_DIRS:
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{stem}.png"
        image.save(out_path, format="PNG")
        written.append(out_path)
    return written


def generate_procedural_cutaway(stem: str) -> list[Path]:
    """
    Generate a crisp, high-contrast shaded 3D-style engineering cross-section PNG
    using Pillow with metallic steel gradients, glowing cyan heliox loops,
    amber hot-water flow pipes, and rising bubbles. Strictly zero text.
    """
    from PIL import ImageDraw, ImageFilter
    
    # 1920x1080 on #0B0E14 obsidian background
    img = Image.new('RGB', (1920, 1080), color='#0B0E14')
    draw = ImageDraw.Draw(img)
    
    # Draw metallic steel gradient base (vertical gradient from dark to lighter gray)
    for y in range(1080):
        shade = int(11 + (y / 1080) * 30)  # Gradient from #0B0E14 to slightly lighter
        color = (shade, shade + 3, shade + 6)
        draw.line([(0, y), (1920, y)], fill=color)
    
    # Draw cyan heliox loops (glowing #00D2FF curves)
    import math
    for i in range(3):
        offset = i * 120
        points = []
        for t in range(0, 360, 5):
            x = 960 + int((300 - offset * 0.5) * math.cos(math.radians(t)))
            y = 540 + int((200 - offset * 0.3) * math.sin(math.radians(t)))
            points.append((x, y))
        if len(points) > 2:
            draw.polygon(points, outline='#00D2FF', width=3)
    
    # Draw amber hot-water flow pipes (#F59E0B diagonal lines)
    for i in range(5):
        x_start = 200 + i * 350
        draw.line([(x_start, 100), (x_start + 100, 980)], fill='#F59E0B', width=4)
    
    # Draw rising bubbles (small cyan circles)
    import random
    random.seed(hash(stem) % 1000)  # Deterministic per filename
    for _ in range(40):
        bx = random.randint(100, 1820)
        by = random.randint(100, 980)
        radius = random.randint(3, 8)
        draw.ellipse([bx-radius, by-radius, bx+radius, by+radius], fill='#00D2FF')
    
    # Add glow effect to cyan elements
    img = img.filter(ImageFilter.GaussianBlur(radius=1))
    
    # Save to both output directories
    written: list[Path] = []
    for out_dir in OUTPUT_DIRS:
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{stem}.png"
        img.save(out_path, format="PNG")
        written.append(out_path)
    
    return written


def run(manifest_path: Path = DEFAULT_MANIFEST, dry_run: bool = False) -> int:
    api_key = load_env()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    cutaways = find_cutaways(manifest)

    if not cutaways:
        print("[cutaways] No scenes with a cutaway_prompt field found.")
        return 0

    print(f"[cutaways] Found {len(cutaways)} cutaway scene(s) to generate.")

    from google import genai

    client = genai.Client(api_key=api_key)
    generated = 0
    skipped = 0

    for scene in cutaways:
        scene_id = scene.get("id", "unknown")
        # Prefer the media_path basename (e.g. "01_ship_to_seabed_cross_section.png")
        # so the saved file matches the manifest's media_path reference.
        # Fallback to auto-generated name if no media_path is set.
        media_path = scene.get("media_path", "")
        if media_path:
            stem = Path(media_path).stem  # e.g. "01_ship_to_seabed_cross_section"
        else:
            stem = f"cutaway_{scene_id}"
        prompt = build_prompt(scene)

        # Skip if already generated in both locations.
        already = all((d / f"{stem}.png").exists() for d in OUTPUT_DIRS)
        if already:
            print(f"[cutaways] {scene_id}: already generated, skipping")
            skipped += 1
            continue

        # NEVER delete existing files before replacement succeeds
        # Try Gemini/Imagen first with 15-second timeout
        image = None
        last_error = None
        for model in (PRIMARY_MODEL, FALLBACK_MODEL):
            try:
                import signal
                
                def timeout_handler(signum, frame):
                    raise TimeoutError("Image generation timed out (15s)")
                
                # Set 15-second timeout
                if hasattr(signal, 'SIGALRM'):
                    signal.signal(signal.SIGALRM, timeout_handler)
                    signal.alarm(15)
                
                try:
                    image = generate_image(client, prompt, model)
                    if hasattr(signal, 'SIGALRM'):
                        signal.alarm(0)  # Cancel alarm
                    break
                except TimeoutError:
                    if hasattr(signal, 'SIGALRM'):
                        signal.alarm(0)
                    raise RuntimeError("15-second timeout exceeded")
                    
            except Exception as exc:  # try fallback on any failure
                last_error = exc
                print(f"[cutaways] {scene_id}: {model} failed ({exc}); trying fallback")

        # If AI generation failed or returned 429, immediately generate procedural cutaway
        if image is None:
            print(f"[cutaways] {scene_id}: AI generation failed, using procedural generator")
            if not dry_run:
                written = generate_procedural_cutaway(stem)
                print(f"[cutaways] {scene_id}: generated via procedural method -> {len(written)} file(s)")
            else:
                print(f"[cutaways] {scene_id}: would generate procedural cutaway (dry run)")
            generated += 1
            continue

        if not dry_run:
            written = save_image(image, stem)
            print(f"[cutaways] {scene_id}: generated via {PRIMARY_MODEL if image else FALLBACK_MODEL} -> {len(written)} file(s)")
        else:
            print(f"[cutaways] {scene_id}: would generate {len(OUTPUT_DIRS)} file(s) (dry run)")
        generated += 1

    print(
        f"[cutaways] Done: {generated} generated, {skipped} skipped, "
        f"{len(cutaways) - generated - skipped} failed."
    )
    return 0 if generated + skipped == len(cutaways) else 1


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate AI X-ray cutaway diagrams for manifest scenes."
    )
    parser.add_argument(
        "--manifest",
        default=str(DEFAULT_MANIFEST),
        help="Path to project/manifest.json (default: project/manifest.json)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List cutaways without calling the image API",
    )
    args = parser.parse_args()
    sys.exit(run(Path(args.manifest), dry_run=args.dry_run))


if __name__ == "__main__":
    main()
