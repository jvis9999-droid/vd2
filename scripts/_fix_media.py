import json, requests, re, os
from pathlib import Path
from dotenv import load_dotenv
load_dotenv()

m = json.loads(Path('drafts/manifest_chunk_1.json').read_text(encoding='utf-8'))
public = Path('remotion-template/public')
public.mkdir(exist_ok=True)
HEADERS = {"User-Agent": "PropertyDisasterBot/1.0 (contact: repo)"}
PIXABAY_KEY = os.environ.get('PIXABAY_API_KEY')


def safe(t):
    return re.sub(r'[^a-z0-9]+', '_', t.lower()).strip('_')


def download(url, dest):
    try:
        r = requests.get(url, headers=HEADERS, timeout=60)
        if r.status_code == 200 and len(r.content) > 5000:
            dest.write_bytes(r.content)
            return True
    except Exception as e:
        print(f"  dl err: {e}")
    return False


def pixabay(q):
    if not PIXABAY_KEY:
        return []
    r = requests.get("https://pixabay.com/api/", params={"key": PIXABAY_KEY, "q": q,
        "image_type": "all", "orientation": "horizontal", "min_width": 1280,
        "per_page": 8, "safesearch": "true"}, timeout=30)
    try:
        d = r.json()
    except Exception:
        return []
    out = []
    for it in d.get("hits", []):
        w, h = it.get("imageWidth", 0), it.get("imageHeight", 0)
        if w >= 1280 and w > h:
            out.append((it.get("largeImageURL") or it.get("webformatURL") or "", w, h))
    return out


def wm(q):
    r = requests.get("https://commons.wikimedia.org/w/api.php", params={"action": "query",
        "format": "json", "generator": "search", "gsrsearch": f"filetype:bitmap {q}",
        "gsrnamespace": 6, "gsrlimit": 12, "prop": "imageinfo", "iiprop": "url|size"},
        headers=HEADERS, timeout=30)
    try:
        d = r.json()
    except Exception:
        return []
    out = []
    for pg in (d.get("query", {}).get("pages") or {}).values():
        ii = pg.get("imageinfo") or []
        if not ii:
            continue
        info = ii[0]
        w, h = info.get("width", 0), info.get("height", 0)
        if w >= 1280 and w > h:
            out.append((info.get("url", ""), w, h, pg.get("title", "")))
    return out


def fetch(scene, idx, queries):
    for q in queries:
        cands = pixabay(q) or wm(q)
        for c in cands:
            fn = f"{safe(scene.get('title','scene'))[:30]}_fix{idx}.jpg"
            if download(c[0], public / fn):
                scene['media'] = fn
                scene['media_source'] = 'pixabay' if len(c) == 3 else 'wikimedia'
                scene['media_license'] = 'cc0' if len(c) == 3 else 'cc-by'
                print(f"  [OK] scene{idx} '{scene.get('title')}' <- {fn} ({c[1]}x{c[2]}) q='{q}'")
                return True
    print(f"  [SKIP] scene{idx} '{scene.get('title')}' no media")
    return False


# Scene 0: US map
print("== Scene 0 US map ==")
fetch(m['scenes'][0], 0, ["usa map", "united states map", "america map", "US map states"])

# Scene 5: water tables / drought
print("== Scene 5 water tables ==")
fetch(m['scenes'][5], 5, ["drought", "cracked earth", "dry ground", "dry soil", "drought field"])

Path('drafts/manifest_chunk_1.json').write_text(json.dumps(m, indent=2), encoding='utf-8')
print("saved")
