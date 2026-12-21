import requests
import time

# Search Internet Archive for relevant video items
search_url = 'https://archive.org/advancedsearch.php'
params = {
    'q': '(coastal OR landslide OR cliff) AND mediatype:movies',
    'fl[]': 'identifier',
    'fl[]': 'title',
    'rows': 30,
    'output': 'json',
}

try:
    r = requests.get(search_url, params=params, timeout=30)
    print(f'Search status: {r.status_code}')
    if r.status_code == 200:
        data = r.json()
        docs = data.get('response', {}).get('docs', [])
        print(f'Found {len(docs)} items')
        
        video_urls = []
        for d in docs[:15]:
            ident = d.get('identifier', '')
            title = d.get('title', '')
            print(f'\nChecking: {ident} - {title}')
            
            # Get metadata to find video files
            try:
                meta_r = requests.get(f'https://archive.org/metadata/{ident}', timeout=15)
                if meta_r.status_code == 200:
                    meta = meta_r.json()
                    files = meta.get('files', [])
                    for f in files:
                        name = f.get('name', '')
                        if name.lower().endswith(('.mp4', '.webm', '.ogg')):
                            size = f.get('size', 0)
                            print(f'  VIDEO: {name} ({int(size)/1024/1024:.1f} MB)')
                            video_urls.append({
                                'ident': ident,
                                'title': title,
                                'filename': name,
                                'url': f'https://archive.org/download/{ident}/{name}',
                            })
                            break  # Just one video per item
            except Exception as e:
                print(f'  Error: {e}')
            time.sleep(1)
        
        print(f'\n=== Total videos found: {len(video_urls)} ===')
        for v in video_urls:
            print(f'  {v["filename"]}: {v["url"]}')
    else:
        print(r.text[:500])
except Exception as e:
    print(f'Error: {e}')
