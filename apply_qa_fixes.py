#!/usr/bin/env python3
"""
Apply Gemini QA fixes to manifest based on draft video analysis.
Maps BAD/MISSING frames back to scene IDs and updates media_query.
"""
import json, re
from pathlib import Path

# Load manifest
with open("project/manifest.json", "r", encoding="utf-8") as f:
    manifest = json.load(f)

scenes = manifest.get("scenes", [])
print(f"Loaded {len(scenes)} scenes")

# Parse the QA analysis text
analysis_path = Path("out/ep01-saturation-diving/draft_qa_analysis.txt")
with open(analysis_path, "r", encoding="utf-8") as f:
    analysis_text = f.read()

# Extract all BAD/MISSING frames with their replacement queries
fixes = []
current_batch = 0
frame_counter = 0

for line in analysis_text.split("\n"):
    if line.startswith("BATCH"):
        current_batch += 1
        frame_counter = 0
        continue
    
    match = re.match(r"FRAME (\d+):.*\| Rating: (BAD|MISSING) \| Replacement: (.+)", line)
    if match:
        frame_num = int(match.group(1))
        rating = match.group(2)
        replacement = match.group(3).strip()
        frame_counter = frame_num
        
        # Calculate approximate time position
        global_frame = (current_batch - 1) * 20 + frame_num
        time_sec = global_frame * 8  # 8 seconds per frame
        
        # Find matching scene(s) by startFrame
        matching_scenes = []
        for s in scenes:
            start_sec = s.get("startFrame", 0) / 30.0
            end_sec = start_sec + s.get("durationInFrames", 0) / 30.0
            if end_sec >= time_sec and start_sec <= time_sec + 8:
                matching_scenes.append(s)
        
        fixes.append({
            "batch": current_batch,
            "frame": global_frame,
            "time_sec": time_sec,
            "rating": rating,
            "replacement_query": replacement,
            "matching_scenes": [s.get("id") for s in matching_scenes],
        })

print(f"\nFound {len(fixes)} BAD/MISSING frames to fix")
print(f"{'='*80}")

# Apply fixes to manifest
fixed_count = 0
for fix in fixes:
    replacement = fix["replacement_query"]
    if replacement.lower() == "keep":
        continue
    
    for scene_id in fix["matching_scenes"]:
        for s in scenes:
            if s.get("id") == scene_id:
                old_query = s.get("media_query", "")
                s["media_query"] = replacement
                # Also update fallback queries
                s["fallback_queries"] = [
                    replacement,
                    f"{replacement} close up",
                    f"{replacement} wide shot",
                ]
                # Clear media_path to force re-fetch
                s["media_path"] = None
                fixed_count += 1
                print(f"  {scene_id}: '{old_query}' -> '{replacement}'")
                break

print(f"\n{'='*80}")
print(f"✅ Fixed {fixed_count} scene media_queries")
print(f"✅ Cleared media_path for re-fetch on next prepare")

# Save updated manifest
with open("project/manifest.json", "w", encoding="utf-8") as f:
    json.dump(manifest, f, indent=2, ensure_ascii=False)

print(f"✅ Manifest saved to project/manifest.json")
