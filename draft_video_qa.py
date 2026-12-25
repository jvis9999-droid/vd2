#!/usr/bin/env python3
"""
Draft Video QA: Extract frames from DRAFT_360p.mp4, send to Gemini
with narration context, and generate scene-by-scene replacement recommendations.
"""
import os, sys, json, base64, subprocess, math
from pathlib import Path
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY_1")
if not GEMINI_API_KEY:
    print("ERROR: GEMINI_API_KEY not set"); sys.exit(1)

client = genai.Client(api_key=GEMINI_API_KEY)

# Load manifest
with open("project/manifest.json", "r", encoding="utf-8") as f:
    manifest = json.load(f)

scenes = manifest.get("scenes", [])
print(f"Loaded {len(scenes)} scenes from manifest")

# Load frames
frames_dir = Path("out/ep01-saturation-diving/frames")
frames = sorted(frames_dir.glob("draft_*.jpg"))
print(f"Loaded {len(frames)} extracted frames")

# Build scene-narration lookup (every 8s = every ~2-3 scenes)
# Each frame covers ~8 seconds of video
FRAME_INTERVAL = 8  # seconds between frames

# Build narration timeline
narration_timeline = []
for s in scenes:
    narration_timeline.append({
        "id": s.get("id", ""),
        "narration": s.get("narration", "")[:200],
        "media_query": s.get("media_query", ""),
        "media_path": s.get("media_path", ""),
        "template": s.get("template", ""),
        "startFrame": s.get("startFrame", 0),
        "durationInFrames": s.get("durationInFrames", 0),
    })

# Send frames in batches of 20 with narration context
BATCH_SIZE = 20
all_results = []

for batch_start in range(0, len(frames), BATCH_SIZE):
    batch_frames = frames[batch_start:batch_start + BATCH_SIZE]
    batch_num = batch_start // BATCH_SIZE + 1
    total_batches = math.ceil(len(frames) / BATCH_SIZE)
    
    print(f"\n{'='*60}")
    print(f"Processing batch {batch_num}/{total_batches} (frames {batch_start+1}-{batch_start+len(batch_frames)})")
    print(f"{'='*60}")
    
    # Build prompt with narration context
    time_start = batch_start * FRAME_INTERVAL
    time_end = (batch_start + len(batch_frames)) * FRAME_INTERVAL
    
    # Find scenes that overlap with this time range
    relevant_scenes = []
    for i, ns in enumerate(narration_timeline):
        start_sec = ns["startFrame"] / 30.0
        end_sec = start_sec + ns["durationInFrames"] / 30.0
        if end_sec >= time_start and start_sec <= time_end:
            relevant_scenes.append(f"  Scene {ns['id']}: \"{ns['narration'][:100]}\" (query: {ns['media_query']})")
    
    scene_context = "\n".join(relevant_scenes[:15])
    
    prompt = f"""You are auditing a 360p draft video for a saturation diving documentary.

VIDEO TIME RANGE: {time_start}s - {time_end}s

SCENES IN THIS RANGE (from manifest):
{scene_context}

For EACH frame provided, analyze:
1. What is shown in the frame? (describe the visual content)
2. Does it match the narration topic (saturation diving, offshore, industrial)?
3. Is it a valid B-roll scene or a blank/placeholder/infographic?
4. Rate match quality: GOOD / WEAK / BAD / MISSING

Then provide specific replacement recommendations for BAD/MISSING frames:
- Suggest a concrete media_query (2-3 visual nouns, camera-literal)
- The query must be filmable footage (not abstract concepts)

Format your response as:
FRAME N: [description] | Rating: [GOOD/WEAK/BAD/MISSING] | Replacement: [query or "keep"]"""

    # Load frame images
    image_parts = []
    for fp in batch_frames:
        with open(fp, "rb") as f:
            img_bytes = f.read()
            image_parts.append(types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"))
    
    contents = [types.Content(role="user", parts=[types.Part.from_text(text=prompt)] + image_parts)]
    
    # Try models with fallback
    models_to_try = ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-2.5-flash"]
    analysis = None
    
    for model_name in models_to_try:
        try:
            response = client.models.generate_content(model=model_name, contents=contents)
            analysis = response.text
            print(f"  Success with {model_name}")
            break
        except Exception as e:
            print(f"  {model_name} failed: {e}")
            continue
    
    if analysis:
        all_results.append({
            "batch": batch_num,
            "time_range": f"{time_start}-{time_end}s",
            "frames": [f.name for f in batch_frames],
            "analysis": analysis
        })
        print(f"  Analysis saved ({len(analysis)} chars)")
    else:
        print(f"  ERROR: All models failed for batch {batch_num}")

# Save full results
output_path = Path("out/ep01-saturation-diving/draft_qa_analysis.json")
with open(output_path, "w", encoding="utf-8") as f:
    json.dump(all_results, f, indent=2, ensure_ascii=False)

# Also save readable text version
txt_path = Path("out/ep01-saturation-diving/draft_qa_analysis.txt")
with open(txt_path, "w", encoding="utf-8") as f:
    for result in all_results:
        f.write(f"\n{'='*80}\n")
        f.write(f"BATCH {result['batch']} | TIME: {result['time_range']}\n")
        f.write(f"{'='*80}\n")
        f.write(result["analysis"])
        f.write("\n")

print(f"\n{'='*80}")
print(f"DONE! Analysis saved to:")
print(f"  - {output_path}")
print(f"  - {txt_path}")
print(f"{'='*80}")
