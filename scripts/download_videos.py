import requests
import os
import time

PUBLIC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'remotion-template', 'public'))
os.makedirs(PUBLIC_DIR, exist_ok=True)

HEADERS = {'User-Agent': 'Mozilla/5.0 (compatible; PropertyDisasterBot/1.0)'}

videos = [
    {
        'filename': 'coastal_bluff_erosion.webm',
        'url': 'https://upload.wikimedia.org/wikipedia/commons/5/5f/Time-lapse_video_of_bluff_erosion_on_Barter_Island%2C_Alaska.webm',
    },
    {
        'filename': 'coastal_landfill_erosion.webm',
        'url': 'https://upload.wikimedia.org/wikipedia/commons/4/48/The_Coastal_Landfill_of_Dollemard_is_Eroding_Into_The_Ocean.webm',
    },
    {
        'filename': 'cliffs_of_moher.webm',
        'url': 'https://upload.wikimedia.org/wikipedia/commons/6/62/Cliffs_of_Moher_drone-video.webm',
    },
]

for v in videos:
    dest = os.path.join(PUBLIC_DIR, v['filename'])
    if os.path.exists(dest) and os.path.getsize(dest) > 1000:
        print(f'  Already exists: {v["filename"]}')
        continue
    print(f'Downloading {v["filename"]}...')
    try:
        resp = requests.get(v['url'], headers=HEADERS, timeout=120, stream=True)
        if resp.status_code == 200:
            total = 0
            with open(dest, 'wb') as f:
                for chunk in resp.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
                        total += len(chunk)
            print(f'  Saved: {dest} ({total:,} bytes)')
        else:
            print(f'  HTTP {resp.status_code}')
    except Exception as e:
        print(f'  Error: {e}')
    time.sleep(2)

print('\n=== Public folder videos ===')
for f in sorted(os.listdir(PUBLIC_DIR)):
    fpath = os.path.join(PUBLIC_DIR, f)
    size = os.path.getsize(fpath)
    if f.lower().endswith(('.webm', '.mp4', '.ogg')):
        print(f'  {f} ({size:,} bytes)')
