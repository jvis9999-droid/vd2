import json, requests, re, os
from pathlib import Path
from dotenv import load_dotenv
load_dotenv()

m = json.loads(Path('drafts/manifest_chunk_1.json').read_text(encoding='utf-8'))
public = Path('remotion-template/public')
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


def wm(q):
    r = requests.get("https://commons.wikimedia.org/w/api.php", params={"action": "query",
        "format": "json", "generator": "search", "gsrsearch": f"filetype:bitmap {q}",
        "gsrnamespace": 6, "gsrlimit": 15, "prop": "imageinfo", "iiprop": "url|size|extmetadata"},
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


def pixabay(q):
    if not PIXABAY_KEY:
        return []
    r = requests.get("https://pixabay.com/api/", params={"key": PIXABAY_KEY, "q": q,
        "image_type": "all", "orientation": "horizontal", "min_width": 1280,
        "per_page": 12, "safesearch": "true"}, timeout=30)
    try:
        d = r.json()
    except Exception:
        return []
    out = []
    for it in d.get("hits", []):
        w, h = it.get("imageWidth", 0), it.get("imageHeight", 0)
        if w >= 1280 and w > h:
            out.append((it.get("largeImageURL") or it.get("webformatURL") or "", w, h, it.get("tags", "")))
    return out


def replace(scene, idx, queries):
    # Try Wikimedia first (more photographic), then pixabay
    for q in queries:
        for url, w, h, title in wm(q):
            fn = f"{safe(scene.get('title','scene'))[:30]}_rep{idx}.jpg"
            if download(url, public / fn):
                scene['media'] = fn
                scene['media_source'] = 'wikimedia'
                scene['media_license'] = 'cc-by'
                print(f"  [OK-WM] scene{idx} '{scene.get('title')}' <- {fn} ({w}x{h}) q='{q}'")
                return True
    for q in queries:
        for url, w, h, tags in pixabay(q):
            fn = f"{safe(scene.get('title','scene'))[:30]}_rep{idx}.jpg"
            if download(url, public / fn):
                scene['media'] = fn
                scene['media_source'] = 'pixabay'
                scene['media_license'] = 'cc0'
                print(f"  [OK-PX] scene{idx} '{scene.get('title')}' <- {fn} ({w}x{h}) q='{q}'")
                return True
    print(f"  [SKIP] scene{idx} '{scene.get('title')}' no replacement")
    return False


print("== Scene 8 insurance ==")
replace(m['scenes'][8], 8, ["denied insurance claim document property damage",
                            "insurance claim form document", "property insurance policy paper"])

print("== Scene 9 for sale sign ==")
replace(m['scenes'][9], 9, ["house for sale sign residential property foreclosure",
                            "for sale sign front yard", "real estate sold sign house"])

Path('drafts/manifest_chunk_1.json').write_text(json.dumps(m, indent=2), encoding='utf-8')
print("saved")
