import requests

titles = [
    'File:2019 China Guizhou Shuicheng County Jichang Town Landslide.webm',
    'File:Time-lapse video of bluff erosion on Barter Island, Alaska.webm',
    'File:The Coastal Landfill of Dollemard is Eroding Into The Ocean.webm',
    'File:Cliffs of Moher drone-video.webm',
    'File:NASA Model Finds Landslide Threats in Near Real-Time During Heavy Rains.webm',
    'File:Looking Over a Cliff in the Dieng Mountains.webm',
    'File:Niscemi landslide - flyover 12-Mar-2026.webm',
]

url = 'https://commons.wikimedia.org/w/api.php'
headers = {'User-Agent': 'PropertyDisasterBot/1.0'}

for title in titles:
    params = {
        'action': 'query',
        'format': 'json',
        'titles': title,
        'prop': 'videoinfo',
        'viprop': 'url|size|width|height',
    }
    try:
        r = requests.get(url, params=params, headers=headers, timeout=30)
        if r.status_code == 200:
            data = r.json()
            pages = data.get('query', {}).get('pages', {})
            for page in pages.values():
                vi = page.get('videoinfo', [])
                if vi:
                    v = vi[0]
                    print(f'{title}')
                    print(f'  URL: {v.get("url")}')
                    print(f'  Size: {v.get("size", 0) / 1024 / 1024:.1f} MB, {v.get("width")}x{v.get("height")}')
                else:
                    print(f'{title}: no videoinfo')
        else:
            print(f'{title}: HTTP {r.status_code}')
    except Exception as e:
        print(f'{title}: Error {e}')
