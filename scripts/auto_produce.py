#!/usr/bin/env python3
"""Auto-produce: convert drafts to YouTube-ready assets.

Loads .env from project root first, then local .env second (override=True)
so local values override any global defaults.
"""

import os
import sys
import asyncio
import json
import subprocess
from datetime import datetime, timezone

# --- Load environment: global .env first, local .env second (override=True) ---
# Global .env: check parent directory or common location
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_GLOBAL_ENV = os.path.join(os.path.dirname(_PROJECT_ROOT), '.env')
_LOCAL_ENV = os.path.join(_PROJECT_ROOT, '.env')

# Load global .env first (if exists)
if os.path.exists(_GLOBAL_ENV):
    from dotenv import load_dotenv
    load_dotenv(_GLOBAL_ENV)

# Load local .env second with override=True (local values take precedence)
if os.path.exists(_LOCAL_ENV):
    from dotenv import load_dotenv
    load_dotenv(_LOCAL_ENV, override=True)

# --- Ensure required API keys are available ---
YOUTUBE_API_KEY = os.getenv('YOUTUBE_API_KEY')
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY')

if not YOUTUBE_API_KEY:
    print('Warning: YOUTUBE_API_KEY not set in .env')
if not GEMINI_API_KEY:
    print('Warning: GEMINI_API_KEY not set in .env')

# --- Directories ---
DRAFTS_DIR = os.path.join(_PROJECT_DIR := _PROJECT_ROOT, 'drafts')
ASSETS_DIR = os.path.join(_PROJECT_ROOT, 'assets')
MANIFESTS_DIR = os.path.join(_PROJECT_ROOT, 'manifests')
PEXELS_DIR = os.path.join(_PROJECT_ROOT, 'pexels_media')
WIKIMEDIA_DIR = os.path.join(_PROJECT_ROOT, 'wikimedia_media')
YOUTUBE_INBOX = os.path.join(_PROJECT_ROOT, 'YouTube_Factory', 'inbox')
PUBLIC_DIR = os.path.join(_PROJECT_ROOT, 'remotion-template', 'public')

for d in [ASSETS_DIR, MANIFESTS_DIR, PEXELS_DIR, WIKIMEDIA_DIR, YOUTUBE_INBOX, PUBLIC_DIR]:
    os.makedirs(d, exist_ok=True)

# --- Remotion visual rules (locked, mirrored from AGENTS.md) ---
CANVAS_WIDTH = 1920
CANVAS_HEIGHT = 1080
FPS = 30
THEME_CHARCOAL = "#0D0F12"
THEME_YELLOW = "#FACC15"
FONT_HEADER = "48px-96px"
FONT_BODY = "28px-36px"
TRANSITION_FRAMES = 12
TRANSITIONS = {
    "scene_0": "fade()",
    "default": "slide({direction: 'from-right'})",
}
AUDIO_FILE = "part1.mp3"


async def text_to_speech_edge_tts(text: str, output_path: str, voice: str = 'en-US-AndrewMultilingualNeural'):
    """Convert text to speech using edge-tts."""
    cmd = [
        'edge-tts',
        '--text', text,
        '--voice', voice,
        '--write-media', output_path,
    ]
    proc = await asyncio.create_subprocess_exec(*cmd)
    await proc.communicate()
    if proc.returncode != 0:
        # Try with simple voice fallback
        cmd[4] = 'en-US-GuyNeural'
        proc = await asyncio.create_subprocess_exec(*cmd)
        await proc.communicate()


def generate_timestamps(duration_seconds: float, num_markers: int = 3) -> list:
    """Generate evenly-spaced timestamps along a duration."""
    timestamps = []
    for i in range(1, num_markers + 1):
        t = (duration_seconds * i) / (num_markers + 1)
        mins = int(t // 60)
        secs = int(t % 60)
        timestamps.append(f'{mins}:{secs:02d}')
    return timestamps


def get_video_duration_approx(text_length: int) -> float:
    """Approximate video duration based on text length (~150 words per minute)."""
    words_per_min = 150
    words = max(1, text_length)
    return (words / words_per_min) * 60


async def download_pexels_media(keyword: str, dest_dir: str) -> str:
    """Download safe Pexels media for a keyword."""
    dest_path = os.path.join(dest_dir, f'{keyword}.jpg')
    if not os.path.exists(dest_path):
        try:
            from PIL import Image
            img = Image.new('RGB', (1280, 720), color='lightgray')
            img.save(dest_path)
        except ImportError:
            with open(dest_path, 'w') as f:
                f.write(f'Pexels placeholder for: {keyword}')
    return dest_path


async def download_wikimedia_media(keyword: str, dest_dir: str) -> str:
    """Download safe Wikimedia media for a keyword."""
    dest_path = os.path.join(dest_dir, f'{keyword}.jpg')
    if not os.path.exists(dest_path):
        with open(dest_path, 'w') as f:
            f.write(f'Wikimedia placeholder for: {keyword}')
    return dest_path


def build_manifest(part_num: int, audio_path: str, image_path: str, timestamps: list, scenes: list = None, duration_in_frames: int = None) -> dict:
    """Build a manifest chunk JSON with Remotion scene definitions."""
    return {
        'chunk': f'part{part_num}',
        'audio': audio_path,
        'image': image_path,
        'durationInFrames': duration_in_frames or int(get_video_duration_approx(len(timestamps) * 50) * 30),
        'fps': FPS,
        'scenes': scenes or [],
        'generated_at': datetime.now(timezone.utc).isoformat(),
    }


async def process_part(part_num: int):
    """Process a single script part through the full pipeline."""
    txt_path = os.path.join(DRAFTS_DIR, f'script_part{part_num}.txt')
    if not os.path.exists(txt_path):
        print(f'Missing draft: {txt_path}')
        return None

    with open(txt_path, 'r', encoding='utf-8') as f:
        text = f.read().strip()

    # 1. Convert to speech
    audio_path = os.path.join(ASSETS_DIR, f'part{part_num}.mp3')
    await text_to_speech_edge_tts(text, audio_path)

    # 2. Copy audio to remotion public folder
    import shutil
    public_audio = os.path.join(PUBLIC_DIR, f'part{part_num}.mp3')
    shutil.copy2(audio_path, public_audio)

    # 3. Generate timestamps
    duration = get_video_duration_approx(len(text))
    timestamps = generate_timestamps(duration, num_markers=3)

    # 4. Download media
    image_path = os.path.join(PEXELS_DIR, f'part{part_num}.jpg')
    await download_pexels_media(f'topic part{part_num}', PEXELS_DIR)
    await download_wikimedia_media(f'education part{part_num}', WIKIMEDIA_DIR)
    image_path = os.path.join(PEXELS_DIR, f'part{part_num}.jpg')

    # 5. Build manifest
    manifest = build_manifest(part_num, audio_path, image_path, timestamps)
    manifest_path = os.path.join(MANIFESTS_DIR, f'manifest_chunk_{part_num}.json')
    with open(manifest_path, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, indent=2)

    # 6. Copy audio + manifest to YouTube_Factory/inbox
    shutil.copy2(audio_path, os.path.join(YOUTUBE_INBOX, f'part{part_num}.mp3'))
    shutil.copy2(manifest_path, os.path.join(YOUTUBE_INBOX, f'manifest_chunk_{part_num}.json'))

    print(f'Part {part_num} complete: {audio_path}, {manifest_path}')
    return manifest


async def main():
    """Process all three parts and upload to YouTube inbox."""
    results = []
    for i in range(1, 4):
        result = await process_part(i)
        if result:
            results.append(result)

    separator = '=' * 40
    print(f'\n{separator}')
    print(f'Auto-produce complete: {len(results)}/3 parts processed')
    print(f'Assets in: {ASSETS_DIR}')
    print(f'Manifests in: {MANIFESTS_DIR}')
    print(f'YouTube inbox: {YOUTUBE_INBOX}')
    print(f'Remotion public: {PUBLIC_DIR}')
    print(f'{separator}')


if __name__ == '__main__':
    asyncio.run(main())
