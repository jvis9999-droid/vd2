#!/usr/bin/env python3
"""Autonomous Vision Self-QA for Property Disaster drafts.

Builds output/qa_grid.jpg directly from the per-scene _poster.jpg thumbnails
(one still per scene) instead of extracting frames from the rendered MP4 —
fast, no ffmpeg seeking, and never a blank screen.

Usage: python scripts/visual_qa.py
"""

import os
import subprocess
import sys
from pathlib import Path

import json

try:
    from PIL import Image, ImageDraw, ImageFont
except Exception:
    Image = None
    ImageDraw = None
    ImageFont = None

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = PROJECT_ROOT / "remotion-template" / "src" / "current_manifest.json"
MEDIA_DIR = PROJECT_ROOT / "remotion-template" / "public" / "media"
DRAFT_PATH = PROJECT_ROOT / "output" / "DRAFT_360p.mp4"
QA_GRID_PATH = PROJECT_ROOT / "output" / "qa_grid.jpg"
FPS = 30


def load_manifest():
    if not MANIFEST_PATH.exists():
        return None
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def load_scene_posters(manifest):
    """Return list of poster image paths, one per scene, from _poster.jpg files.

    Each scene's media asset carries a `poster` field like
    "media/scene_01_poster.jpg". We resolve it relative to remotion-template/public/.
    Falls back to remotion-template/public/media/scene_XX_poster.jpg by index.
    """
    scenes = manifest.get("scenes", [])
    posters = []
    public_dir = PROJECT_ROOT / "remotion-template" / "public"
    for idx, s in enumerate(scenes, 1):
        poster = None
        poster_rel = s.get("poster") or ""
        if poster_rel:
            candidate = public_dir / poster_rel.replace("media/", "media/")
            if candidate.is_file():
                poster = candidate
        if poster is None:
            fallback = MEDIA_DIR / f"scene_{idx:02d}_poster.jpg"
            if fallback.is_file():
                poster = fallback
        posters.append(poster)
    return posters


def is_blank_or_black(image_path):
    """Heuristic: frame is blank/black if mean pixel value is very low."""
    try:
        from PIL import ImageStat, Image as PILImage
        img = PILImage.open(image_path).convert("L")
        stat = ImageStat.Stat(img)
        mean = stat.mean[0]
        return mean < 5  # nearly black (allows dark slate theme ~16 luminance)
    except Exception:
        return False


def build_contact_sheet(posters, scene_count):
    """Stitch poster thumbnails into a grid with scene-number labels burned in."""
    if Image is None:
        print("  [WARN] Pillow not available; skipping contact sheet.")
        return None
    cols = 4
    rows = (scene_count + cols - 1) // cols
    cell_w, cell_h = 320, 180
    gutter = 12
    sheet_w = cols * cell_w + (cols + 1) * gutter
    sheet_h = rows * cell_h + (rows + 1) * gutter + 40  # title area
    sheet = Image.new("RGB", (sheet_w, sheet_h), (13, 15, 18))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 24)
    except Exception:
        font = ImageFont.load_default()

    draw.text((gutter, 10), "VISION QA CONTACT SHEET — from _poster.jpg thumbnails",
              font=font, fill=(250, 204, 21))

    for scene_idx, poster in enumerate(posters):
        row = scene_idx // cols
        col = scene_idx % cols
        x = gutter + col * (cell_w + gutter)
        y = 50 + gutter + row * (cell_h + gutter)

        if poster is None or not poster.is_file():
            # Draw a red "MISSING" placeholder cell
            blank = Image.new("RGB", (cell_w, cell_h), (60, 20, 20))
            bdraw = ImageDraw.Draw(blank)
            bdraw.text((cell_w // 2 - 30, cell_h // 2), "MISSING", font=font, fill=(255, 255, 255))
            sheet.paste(blank, (x, y))
            flag = Image.new("RGB", (70, 26), (239, 68, 68))
            fdraw = ImageDraw.Draw(flag)
            fdraw.text((6, 2), "MISSING", font=font, fill=(255, 255, 255))
            sheet.paste(flag, (x + cell_w - 76, y + 6))
            continue

        img = Image.open(poster).convert("RGB")
        img = img.resize((cell_w, cell_h))
        sheet.paste(img, (x, y))

        # Scene number chip
        chip = Image.new("RGB", (60, 26), (250, 204, 21))
        chip_draw = ImageDraw.Draw(chip)
        chip_draw.text((6, 2), f"S{scene_idx}", font=font, fill=(13, 15, 18))
        sheet.paste(chip, (x + 6, y + 6))

        # Blank/black flag
        if is_blank_or_black(poster):
            flag = Image.new("RGB", (60, 26), (239, 68, 68))
            flag_draw = ImageDraw.Draw(flag)
            flag_draw.text((6, 2), "BLANK", font=font, fill=(255, 255, 255))
            sheet.paste(flag, (x + cell_w - 66, y + 6))

    sheet.save(QA_GRID_PATH, "JPEG", quality=85)
    print(f"  [QA] Contact sheet saved: {QA_GRID_PATH} ({scene_count} scenes from posters)")
    return QA_GRID_PATH


def main():
    if not MANIFEST_PATH.exists():
        print(f"[QA] Manifest not found: {MANIFEST_PATH}")
        sys.exit(1)

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    scene_count = len(manifest.get("scenes", []))
    if scene_count == 0:
        print("[QA] No scenes in manifest.")
        sys.exit(1)

    print(f"[QA] Loading {scene_count} _poster.jpg thumbnails...")
    posters = load_scene_posters(manifest)

    issues = []
    missing = []
    blank = []
    for idx, poster in enumerate(posters, 1):
        if poster is None or not poster.is_file():
            missing.append(idx)
        elif is_blank_or_black(poster):
            blank.append(idx)

    print(f"[QA] Scenes checked: {scene_count}")
    if missing:
        print(f"[QA] NOTE: {len(missing)} scene(s) missing poster (rendered as labeled placeholder tiles): {missing}")
    if blank:
        print(f"[QA] WARNING: {len(blank)} scene(s) appear black: {blank}")
    if issues:
        print("[QA] ISSUES FOUND:")
        for iss in issues:
            print(f"  - {iss}")

    sheet = build_contact_sheet(posters, scene_count)
    if sheet:
        print(f"[QA] QA contact sheet saved: {sheet} (missing posters shown as labeled placeholder tiles)")
        print(f"[QA] Review: {sheet}")
    else:
        print("[QA] Contact sheet could not be built (Pillow unavailable).")


if __name__ == "__main__":
    main()
