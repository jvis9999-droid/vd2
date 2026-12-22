import json
m = json.load(open('D:/vd2/project/manifest.json'))
for s in m['scenes']:
    if 'media_path' in s or 'cutaway_prompt' in s:
        mp = s.get('media_path', 'NONE')
        cp = 'YES' if s.get('cutaway_prompt') else 'no'
        print(f"{s['id']}: media_path={mp}, cutaway_prompt={cp}")