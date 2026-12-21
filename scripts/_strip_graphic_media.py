import json
from pathlib import Path

m = json.loads(Path('drafts/manifest_chunk_1.json').read_text(encoding='utf-8'))
GRAPHIC_COMPONENTS = {"OutlineMap", "HighlightBox", "RadialGauge", "SimpleLineChart",
                      "DossierChecklist", "ThesisBanner", "PinboardCompare", "NodeFlow"}

removed = []
for i, s in enumerate(m['scenes']):
    if s.get('component') in GRAPHIC_COMPONENTS and s.get('media'):
        s['media'] = None
        s.pop('media_source', None)
        s.pop('media_license', None)
        s.pop('media_is_video', None)
        removed.append((i, s.get('component'), s.get('title')))
        print(f"  [REMOVED] scene{i} {s.get('component')} '{s.get('title')}'")

Path('drafts/manifest_chunk_1.json').write_text(json.dumps(m, indent=2), encoding='utf-8')
print(f"Removed media from {len(removed)} graphic scenes")
