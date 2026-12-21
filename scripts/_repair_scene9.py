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


def pixabay(q):
    if not PIXABAY_KEY:
        return []
    r = requests.get("https://pixabay.com/api/", params={"key": PIXABAY_KEY, "q": q,
        "image_type": "photo", "orientation": "horizontal", "min_width": 1280,
        "per_page": 15, "safesearch": "true"}, timeout=30)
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


scene = m['scenes'][9]
idx = 9
found = False
for q in ["cracked residential wall foundation", "foreclosed abandoned house", "distressed property house", "damaged house foundation crack", "run down house exterior"]:
    for url, w, h, tags in pixabay(q):
        fn = f"{safe(scene.get('title','scene'))[:30]}_rep{idx}.jpg"
        if download(url, public / fn):
            scene['media'] = fn
            scene['media_source'] = 'pixabay'
            scene['media_license'] = 'cc0'
            print(f"  [OK] scene{idx} '{scene.get('title')}' <- {fn} ({w}x{h}) q='{q}'")
            found = True
            break
    if found:
        break
if not found:
    print(f"  [SKIP] scene{idx} no replacement")

Path('drafts/manifest_chunk_1.json').write_text(json.dumps(m, indent=2), encoding='utf-8')
print("saved")
