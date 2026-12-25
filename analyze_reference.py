#!/usr/bin/env python3
"""Analyze reference video for style replication."""
import os
import sys
import subprocess
import json
import base64
from pathlib import Path

# Load API key
from dotenv import load_dotenv
load_dotenv(Path(__file__).parent / ".env")

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY_1")
if not GEMINI_API_KEY:
    print("ERROR: GEMINI_API_KEY not found")
    sys.exit(1)

# Find the reference video
ref_dir = Path("reference")
videos = [f for f in ref_dir.iterdir() if f.suffix == ".mp4" and f.stat().st_size > 1000000]
if not videos:
    print("ERROR: No reference video found")
    sys.exit(1)

video_path = videos[0]
print(f"Analyzing: {video_path.name}")

# Extract 8 frames
frames = []
for i in range(8):
    ts = i * 30  # Every 30 seconds
    frame_path = f"ref_frame_{i}.jpg"
    subprocess.run([
        "ffmpeg", "-ss", str(ts), "-i", str(video_path),
        "-vframes", "1", "-q:v", "3", frame_path
    ], capture_output=True)
    if os.path.exists(frame_path):
        frames.append(frame_path)
        print(f"  Extracted frame {i} at {ts}s")

if not frames:
    print("ERROR: No frames extracted")
    sys.exit(1)

# Send frames to Gemini
import urllib.request

prompt = """Analyze this documentary video for style replication. For each frame, describe in extreme detail:

1. COLOR GRADING: Exact color palette (hex if possible), contrast level, saturation, mood
2. TYPOGRAPHY: Font style, weight, size, color, animation style for any text
3. INFOGRAPHICS: Charts, counters, maps, diagrams - layout, colors, animation style
4. B-ROLL SELECTION: What kind of footage (aerial, close-up, slow-motion, etc.), angles, motion
5. TRANSITIONS: Cut style, dissolves, wipes visible between scenes
6. TEXT OVERLAYS: Lower thirds, full-screen titles, stats popups - positioning, style
7. PACING: How many seconds per scene, rhythm of cuts
8. CAMERA MOTION: Ken Burns zoom, pan direction, speed

OVERALL VISUAL IDENTITY: Dark/light backgrounds, accent colors, HUD elements, grid overlays, recurring visual motifs.

Be exhaustive - I need to replicate this exact style in another video."""

# Use google-genai client
from google import genai
from google.genai import types

client = genai.Client(api_key=GEMINI_API_KEY)

# Load frames as images
image_parts = []
for frame_path in frames:
    with open(frame_path, "rb") as f:
        img_bytes = f.read()
        image_parts.append(types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"))

# Build contents
contents = [types.Content(role="user", parts=[types.Part.from_text(text=prompt)] + image_parts)]

print(f"\nSending {len(frames)} frames to Gemini for analysis...")

try:
    # Try primary model, then fallback
    models_to_try = ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-2.5-flash"]
    analysis = None
    
    for model_name in models_to_try:
        try:
            print(f"  Trying {model_name}...")
            response = client.models.generate_content(
                model=model_name,
                contents=contents
            )
            analysis = response.text
            print(f"  Success with {model_name}")
            break
        except Exception as e:
            print(f"  {model_name} failed: {e}")
            continue
    
    if analysis:
        print("\n" + "="*80)
        print("GEMINI STYLE ANALYSIS:")
        print("="*80)
        print(analysis)
        print("="*80)
        
        # Save to file
        with open("reference_style_analysis.txt", "w", encoding="utf-8") as f:
            f.write(analysis)
        print("\nAnalysis saved to: reference_style_analysis.txt")
    else:
        print("ERROR: All models failed")
        sys.exit(1)
        
except Exception as e:
    print(f"ERROR: {e}")
    sys.exit(1)

# Cleanup
for frame_path in frames:
    if os.path.exists(frame_path):
        os.remove(frame_path)

print("\nDone!")
