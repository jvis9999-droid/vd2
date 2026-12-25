import json
m = json.load(open('project/manifest.json'))
cum = 0
for s in m['scenes']:
    sf = cum
    cum += s.get('durationInFrames', 0)
    if sf <= 1642 < cum:
        print(f"FRAME 1642 is in: {s['id']}")
        print(f"  component: {s.get('component')}")
        print(f"  template: {s.get('template')}")
        print(f"  frames: {sf}-{cum}")
        print(f"  left: {s.get('left')}")
        print(f"  right: {s.get('right')}")
        print(f"  media_query: {s.get('media_query')}")
        break
