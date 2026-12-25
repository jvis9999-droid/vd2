#!/usr/bin/env python3
"""Check for missing media files in the manifest."""
import json
from pathlib import Path

manifest_path = Path("project/manifest.json")
if not manifest_path.exists():
    print("ERROR: manifest.json not found")
    exit(1)

with open(manifest_path, 'r', encoding='utf-8') as f:
    manifest = json.load(f)

scenes = manifest.get('scenes', [])
print(f"Total scenes: {len(scenes)}")

missing = []
for idx, scene in enumerate(scenes, 1):
    if scene.get('media_type') == 'graphic':
        continue
    
    media_rel = scene.get('media', '')
    if not media_rel:
        missing.append({
            'idx': idx,
            'id': scene.get('id', f'scene-{idx}'),
            'query': scene.get('media_query', 'no query'),
            'hasMedia': False
        })
        continue
    
    # Check if file exists
    media_path = Path('remotion-template/public') / media_rel.replace('\\', '/')
    if not media_path.is_file() or media_path.stat().st_size < 1000:
        missing.append({
            'idx': idx,
            'id': scene.get('id', f'scene-{idx}'),
            'query': scene.get('media_query', 'no query'),
            'hasMedia': True,
            'filePath': str(media_path)
        })

print(f"\nMissing/invalid media: {len(missing)} scenes")
for m in missing[:25]:
    has_media = "hasMedia" if m.get('hasMedia') else "noMedia"
    print(f"  Scene {m['idx']} ({m['id']}): {m['query']} [{has_media}]")

if len(missing) > 25:
    print(f"  ... and {len(missing) - 25} more")

# Check cutaway scenes
cutaways = [s for s in scenes if s.get('component') in ('XRayFlowCutaway', 'MultiStageCycleDiagram')]
print(f"\nCutaway scenes: {len(cutaways)}")
for i, s in enumerate(cutaways, 1):
    print(f"  {i}. {s['id']}: {s['component']} - {s.get('sentence', '')[:60]}")
