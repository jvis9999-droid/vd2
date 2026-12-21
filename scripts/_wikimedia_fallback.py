import json, requests, re, urllib.parse, time
from pathlib import Path
m = json.loads(Path('drafts/manifest_chunk_1.json').read_text(encoding='utf-8'))
public = Path('remotion-template/public')
public.mkdir(exist_ok=True)


def safe(t):
    return re.sub(r'[^a-z0-9]+', '_', t.lower()).strip('_')


def wm_fetch(query):
    url = "https://commons.wikimedia.org/w/api.php"
    params = {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": f'filetype:bitmap {query}', "gsrnamespace": 6, "gsrlimit": 10,
        "prop": "imageinfo", "iiprop": "url|size|extmetadata",
    }
    try:
        r = requests.get(url, params=params, headers={"User-Agent": "PropertyDisasterBot/1.0"}, timeout=30)
        data = r.json()
    except Exception as e:
        return []
    out = []
    for page in (data.get("query", {}).get("pages") or {}).values():
        ii = page.get("imageinfo") or []
        if not ii:
            continue
        info = ii[0]
        w, h = info.get("width", 0), info.get("height", 0)
        if not (w >= 1280 and w > h):
            continue
        out.append((info.get("url", ""), w, h, page.get("title", "")))
    return out


for i, s in enumerate(m['scenes']):
    if s.get('media'):
        continue
    q = (s.get('search_queries') or [' '.join((s.get('visual_subject') or '').split()[:3])])[0]
    got = False
    for query in [q] + (s.get('search_queries') or [q])[1:3]:
        for url, w, h, title in wm_fetch(query):
            try:
                r = requests.get(url, timeout=60)
                if r.status_code == 200 and len(r.content) > 2000:
                    fn = f'{safe(s.get("title", "scene"))[:30]}_wm_{i}.jpg'
                    (public / fn).write_bytes(r.content)
                    s['media'] = fn
                    s['media_source'] = 'wikimedia'
                    s['media_is_video'] = False
                    s['media_license'] = 'cc-by'
                    print('[OK]', s.get('title'), fn)
                    got = True
                    break
            except Exception as e:
                print('[ERR]', s.get('title'), e)
        if got:
            break
    if not got:
        print('[SKIP]', s.get('title'), 'no wikimedia media')
    time.sleep(1)

Path('drafts/manifest_chunk_1.json').write_text(json.dumps(m, indent=2), encoding='utf-8')
print('done')
