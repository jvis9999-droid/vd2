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
        "per_page": 10, "safesearch": "true"}, timeout=30)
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
            out.append((info.get("url", ""), w, h))
    return out


def replace(scene, idx, queries):
    for q in queries:
        cands = pixabay(q) + wm(q)
        for c in cands:
            fn = f"{safe(scene.get('title','scene'))[:30]}_rep{idx}.jpg"
            if download(c[0], public / fn):
                scene['media'] = fn
                scene['media_source'] = 'pixabay' if len(c) == 3 else 'wikimedia'
                scene['media_license'] = 'cc0' if len(c) == 3 else 'cc-by'
                print(f"  [OK] scene{idx} '{scene.get('title')}' <- {fn} ({c[1]}x{c[2]}) q='{q}'")
                return True
    print(f"  [SKIP] scene{idx} '{scene.get('title')}' no replacement")
    return False


jobs = {
    1: ["large commercial warehouse building exterior", "warehouse building", "industrial warehouse exterior"],
    7: ["electrical power grid transmission towers", "power lines substation", "electric grid tower"],
    9: ["real estate for sale sign", "house for sale sign", "real estate sign front yard"],
}
for idx, queries in jobs.items():
    print(f"== Scene {idx} replacement ==")
    replace(m['scenes'][idx], idx, queries)

Path('drafts/manifest_chunk_1.json').write_text(json.dumps(m, indent=2), encoding='utf-8')
print("saved")
