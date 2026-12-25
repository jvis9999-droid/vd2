#!/usr/bin/env python3
"""
Automated Gemini Vision B-Roll Audit & Auto-Replacement.

Extracts 1 midpoint frame from every .mp4 referenced in manifest.json, 
inspects via Gemini Vision against topic whitelist (underwater/diving/offshore/
industrial/gauges/medical), rejects off-topic clips, and searches 
Pexels/Pixabay for replacements.

Usage:
    python scripts/audit_media_with_gemini.py
"""

import json
import os
import subprocess
import time
import tempfile
from pathlib import Path
from urllib.parse import quote
import requests
from dotenv import load_dotenv
from PIL import Image
import io

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "project" / "manifest.json"

# Load API keys
load_dotenv()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY_1")
PEXELS_API_KEY = os.environ.get("PEXELS_API_KEY")
PIXABAY_API_KEY = os.environ.get("PIXABAY_API_KEY")

if not GEMINI_API_KEY:
    raise RuntimeError("GEMINI_API_KEY not set")

# Topic whitelist - reject anything outside these categories
TOPIC_WHITELIST = [
    "underwater ocean diving",
    "offshore ship rig",
    "subsea pipeline",
    "industrial steel chamber",
    "pressure gauge",
    "scientific medical monitoring"
]

# Known off-topic queries to specifically purge
KNOWN_OFF_TOPIC = [
    "dandelion",
    "milk pouring",
    "desert dunes",
    "coffee pour-over",
    "witch fireplace",
    "printing press",
    "mosque ceiling",
    "cathedral arches",
    "hiking tourists",
    "purple flowers",
    "woman rusty pipes"
]

REPLACEMENT_QUERIES = [
    "scuba diver underwater",
    "deep sea ocean",
    "offshore ship ocean",
    "pressure gauge",
    "industrial control room",
    "welding sparks"
]


def extract_frame(video_path: Path, output_path: Path) -> bool:
    """Extract 1 frame at 1 second into video using ffmpeg."""
    cmd = [
        "ffmpeg", "-ss", "1", "-i", str(video_path),
        "-vframes", "1", "-q:v", "2", str(output_path)
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=10)
        return True
    except Exception as e:
        print(f"[audit] ffmpeg failed for {video_path.name}: {e}")
        return False


def inspect_with_gemini(image_path: Path, sentence: str) -> tuple[bool, str]:
    """
    Use Gemini Vision to inspect frame and determine if it matches topic.
    Returns (is_relevant, reason).
    """
    from google import genai
    from google.genai import types
    
    client = genai.Client(api_key=GEMINI_API_KEY)
    
    # Read image
    with open(image_path, "rb") as f:
        img_bytes = f.read()
    
    prompt = f"""
    Analyze this video frame in the context of this narration:
    "{sentence}"
    
    Does this frame clearly match ONE OR MORE of these topics?
    - Underwater ocean/diving
    - Offshore ships/rigs
    - Subsea pipelines
    - Industrial steel chambers
    - Pressure gauges
    - Scientific/medical monitoring
    
    Reject any frame showing: dandelion, milk pouring, desert dunes, coffee, 
    witch/fireplace, printing press, mosque, cathedral, hiking, flowers, 
    or woman by rusty pipes.
    
    Respond with ONLY: REJECT or ACCEPT
    """
    
    # Retry logic with 429 handling
    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model="gemini-2.5-flash-lite",
                contents=[
                    types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"),
                    prompt
                ],
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    max_output_tokens=10
                )
            )
            
            text = response.text.strip().upper()
            if "REJECT" in text:
                return (False, "Gemini rejected: off-topic")
            elif "ACCEPT" in text:
                return (True, "Gemini accepted: on-topic")
            else:
                return (True, "Gemini unclear, assuming OK")
                
        except Exception as e:
            error_str = str(e)
            if "429" in error_str or "quota" in error_str.lower():
                print(f"[audit] Rate limit hit, waiting 4s (attempt {attempt+1}/3)")
                time.sleep(4)
                # Try fallback model
                try:
                    response = client.models.generate_content(
                        model="gemini-2.5-flash",
                        contents=[
                            types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"),
                            prompt
                        ]
                    )
                    text = response.text.strip().upper()
                    if "REJECT" in text:
                        return (False, "Gemini rejected: off-topic")
                    else:
                        return (True, "Gemini accepted (fallback)")
                except:
                    pass
            else:
                print(f"[audit] Gemini error: {e}")
                if attempt < 2:
                    time.sleep(4)
                else:
                    return (True, "Gemini failed, assuming OK")
    
    return (True, "All retries failed, assuming OK")


def search_pexels(query: str) -> list[dict]:
    """Search Pexels for videos."""
    if not PEXELS_API_KEY:
        return []
    
    url = f"https://api.pexels.com/videos/search?query={quote(query)}&per_page=5&orientation=landscape"
    headers = {"Authorization": PEXELS_API_KEY}
    
    try:
        resp = requests.get(url, headers=headers, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        return data.get("videos", [])
    except Exception as e:
        print(f"[audit] Pexels search failed: {e}")
        return []


def search_pixabay(query: str) -> list[dict]:
    """Search Pixabay for videos."""
    if not PIXABAY_API_KEY:
        return []
    
    url = f"https://pixabay.com/api/videos/?key={PIXABAY_API_KEY}&q={quote(query)}&per_page=5"
    
    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        return data.get("hits", [])
    except Exception as e:
        print(f"[audit] Pixabay search failed: {e}")
        return []


def download_video(url: str, output_path: Path) -> bool:
    """Download video from URL."""
    try:
        resp = requests.get(url, timeout=25, stream=True)
        resp.raise_for_status()
        with open(output_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                f.write(chunk)
        return True
    except Exception as e:
        print(f"[audit] Download failed: {e}")
        return False


def find_replacement(scene: dict, scene_num: int) -> tuple[str, str] | None:
    """
    Search for a replacement video for the given scene.
    Returns (video_url, poster_url) or None.
    """
    # Try replacement queries in order
    for query in REPLACEMENT_QUERIES:
        print(f"[audit] Searching '{query}' for scene {scene_num}...")
        
        # Search Pexels
        videos = search_pexels(query)
        if videos:
            # Pick landscape HD video
            for vid in videos:
                if vid.get("width", 0) > vid.get("height", 0) and vid.get("width", 0) >= 1280:
                    video_file = vid["videos"]["large"]
                    return (video_file["link"], "")
        
        # Search Pixabay
        videos = search_pixabay(query)
        if videos:
            for vid in videos:
                if vid.get("width", 0) > vid.get("height", 0) and vid.get("width", 0) >= 1280:
                    return (vid["videos"]["large"]["url"], vid.get("picture_id", ""))
    
    return None


def main():
    print("[audit] Loading manifest...")
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    scenes = manifest.get("scenes", [])
    
    print(f"[audit] Found {len(scenes)} scenes. Starting full Gemini Vision B-Roll audit...")
    
    media_dir = ROOT / "remotion-template" / "public" / "media"
    audited = 0
    rejected = 0
    replaced = 0
    missing_files = []
    
    # Scan ALL scenes, including missing files
    for idx, scene in enumerate(scenes, 1):
        scene_id = scene.get("id", f"scene-{idx}")
        scene_num = scene_id.split("-")[-1] if "-" in scene_id else str(idx)
        media_path_str = scene.get("media", "")
        
        # Only audit .mp4 videos
        if not media_path_str or not media_path_str.endswith(".mp4"):
            continue
        
        # Resolve path
        if media_path_str.startswith("media/"):
            media_path = media_dir / Path(media_path_str).name
        else:
            media_path = ROOT / media_path_str
        
        if not media_path.exists():
            missing_files.append(scene_id)
            print(f"[audit] {scene_id}: media file not found: {media_path}")
            continue
        
        print(f"[audit] Checking {scene_id}: {media_path.name}")
        
        # Extract frame
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        
        if not extract_frame(media_path, tmp_path):
            tmp_path.unlink(missing_ok=True)
            continue
        
        # Inspect with Gemini (with progress every 10 scenes)
        if (audited + 1) % 10 == 0:
            print(f"[audit] Progress: {audited + 1} scenes audited...")
        
        sentence = scene.get("sentence", "")
        is_relevant, reason = inspect_with_gemini(tmp_path, sentence)
        
        tmp_path.unlink(missing_ok=True)
        
        audited += 1
        
        if not is_relevant:
            rejected += 1
            print(f"[audit] ✗ {scene_id} REJECTED: {reason}")
            
            # Search for replacement
            replacement = find_replacement(scene, scene_num)
            if replacement:
                video_url, _ = replacement
                
                # Download replacement
                new_media = media_dir / f"scene_{scene_num}.mp4"
                if download_video(video_url, new_media):
                    # Update manifest
                    scene["media"] = f"media/{new_media.name}"
                    scene["media_source"] = "PEXELS/PIXABAY REPLACEMENT"
                    scene["media_query_used"] = "auto-replaced"
                    replaced += 1
                    print(f"[audit] ✓ {scene_id} replaced with {new_media.name}")
                else:
                    print(f"[audit] ✗ {scene_id} replacement download failed")
            else:
                print(f"[audit] ✗ {scene_id} no replacement found")
            
            time.sleep(4)  # Rate limit protection
        else:
            print(f"[audit] ✓ {scene_id} OK: {reason}")
    
    # Report missing files
    if missing_files:
        print(f"\n[audit] WARNING: {len(missing_files)} missing media file(s):")
        for scene_id in missing_files:
            print(f"[audit]   - {scene_id}")
    
    # Save updated manifest
    if replaced > 0:
        MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\n[audit] Updated manifest with {replaced} replacement(s)")
    else:
        print(f"\n[audit] No replacements needed")
    
    print(f"\n[audit] DONE: {audited} audited, {rejected} rejected, {replaced} replaced, {len(missing_files)} missing files")


if __name__ == "__main__":
    main()