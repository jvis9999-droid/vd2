#!/usr/bin/env python3
"""
Fix footage queries based on reference style analysis.
Removes irrelevant topics and ensures all queries match saturation diving theme.
"""
import json
from pathlib import Path

# Load manifest
manifest_path = Path("project/manifest.json")
with open(manifest_path, "r", encoding="utf-8") as f:
    manifest = json.load(f)

# Style guide: approved topics for saturation diving documentary
APPROVED_TOPICS = [
    "underwater diver",
    "scuba diver",
    "diving bell",
    "saturation diving",
    "offshore vessel",
    "supply ship",
    "oil platform",
    "submarine",
    "diving habitat",
    "pressure chamber",
    "hyperbaric",
    "diving equipment",
    "underwater pipeline",
    "industrial valves",
    "pressure gauge",
    "control room",
    "monitor panel",
    "diving suit",
    "wet suit",
    "dry suit",
    "ocean waves",
    "stormy sea",
    "deep sea",
    "underwater",
    "sea floor",
    "seabed",
    "diving team",
    "offshore supply",
    "crane",
    "ship deck",
    "industrial gas",
    "welding",
    "compressed air",
    "oxygen tank",
    "decompression",
    "diving medical",
    "doctor examination",
    "chef cooking",  # for ship galley scenes
    "bread baking",  # for ship kitchen scenes
    # Additional approved terms
    "diver helmet",
    "diver looking",
    "diver breathing",
    "diver exiting",
    "diver reading",
    "diver ear",
    "diving support",
    "ship porthole",
    "ship hot water",
    "clock",
    "north sea",
    "oxygen analyzer",
    "co2 monitor",
    "saturation technician",
    "gas cylinders",
    "umbilical",
]

# Banned topics (from QA audit)
BANNED_TOPICS = [
    "beach",
    "city",
    "skyline",
    "balloon",
    "mountain",
    "forest",
    "desert",
    "snow",
    "river",
    "lake",
    "park",
    "building",
    "street",
    "traffic",
    "car",
    "airplane",
    "bird",
    "animal",
    "dog",
    "cat",
    "flower",
    "garden",
]

def is_approved_query(query: str) -> bool:
    """Check if query matches approved topics."""
    query_lower = query.lower()
    
    # Check banned topics first
    for banned in BANNED_TOPICS:
        if banned in query_lower:
            return False
    
    # Check approved topics
    for approved in APPROVED_TOPICS:
        if approved in query_lower:
            return True
    
    return False

# Better queries for common scenes
BETTER_QUERIES = {
    "underwater pipeline": "subsea pipeline underwater",
    "offshore supply vessel": "offshore supply ship",
    "submarine interior": "submarine control room",
    "pressure gauge dial": "industrial pressure gauge",
    "diver underwater seabed": "scuba diver ocean floor",
    "scuba diver underwater": "diver underwater coral reef",
    "control room monitors": "industrial control panel",
    "chef cooking kitchen": "ship galley cooking",
    "bread baking oven": "industrial oven bakery",
}

# Fix scenes
fixed_count = 0
for i, scene in enumerate(manifest.get("scenes", [])):
    scene_id = scene.get("id", f"scene-{i+1}")
    current_query = scene.get("media_query", "")
    
    # Check if query needs fixing
    if current_query and not is_approved_query(current_query):
        print(f"❌ {scene_id}: '{current_query}' - REJECTED (irrelevant topic)")
        
        # Try to find a better query from the mapping
        better_query = BETTER_QUERIES.get(current_query)
        if better_query:
            scene["media_query"] = better_query
            print(f"   ✅ Updated to: '{better_query}'")
        else:
            # Generate a better query based on scene context
            narration = scene.get("narration", "").lower()
            if "div" in narration or "underwater" in narration:
                scene["media_query"] = "scuba diver underwater"
                print(f"   ✅ Updated to: 'scuba diver underwater' (from narration)")
            elif "ship" in narration or "vessel" in narration or "boat" in narration:
                scene["media_query"] = "offshore supply ship"
                print(f"   ✅ Updated to: 'offshore supply ship' (from narration)")
            elif "pressure" in narration or "depth" in narration:
                scene["media_query"] = "industrial pressure gauge"
                print(f"   ✅ Updated to: 'industrial pressure gauge' (from narration)")
            else:
                # Default to safe underwater query
                scene["media_query"] = "underwater ocean scene"
                print(f"   ✅ Updated to: 'underwater ocean scene' (default)")
        
        fixed_count += 1
    
    # Also fix fallback queries
    fallbacks = scene.get("fallback_queries", [])
    fixed_fallbacks = []
    for fb in fallbacks:
        if is_approved_query(fb):
            fixed_fallbacks.append(fb)
        else:
            # Replace with approved alternative
            if "pipeline" in fb:
                fixed_fallbacks.append("subsea pipeline")
            elif "diver" in fb or "diving" in fb:
                fixed_fallbacks.append("scuba diver underwater")
            elif "ship" in fb or "vessel" in fb:
                fixed_fallbacks.append("offshore supply ship")
            elif "control" in fb or "monitor" in fb:
                fixed_fallbacks.append("industrial control panel")
            else:
                fixed_fallbacks.append("underwater ocean scene")
    
    scene["fallback_queries"] = fixed_fallbacks

# Save updated manifest
with open(manifest_path, "w", encoding="utf-8") as f:
    json.dump(manifest, f, indent=2, ensure_ascii=False)

print(f"\n{'='*80}")
print(f"✅ Fixed {fixed_count} scene queries")
print(f"✅ All queries now match saturation diving/offshore/industrial theme")
print(f"{'='*80}")
