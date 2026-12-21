import requests

identifiers = [
    'coastal-erosion-and-ecosystem-17-dec-1998',
    'the-unquiet-landscape',
]

for ident in identifiers:
    meta_url = f'https://archive.org/metadata/{ident}'
    try:
        r = requests.get(meta_url, timeout=30)
        print(f'\n=== {ident} ===')
        print(f'Status: {r.status_code}')
        if r.status_code == 200:
            data = r.json()
            files = data.get('files', [])
            for f in files:
                name = f.get('name', '')
                if name.lower().endswith(('.mp4', '.webm', '.ogg')):
                    print(f'  VIDEO: {name} ({f.get("size", "?")} bytes)')
                    print(f'    URL: https://archive.org/download/{ident}/{name}')
        else:
            print(r.text[:200])
    except Exception as e:
        print(f'Error for {ident}: {e}')
