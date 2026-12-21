import requests

# Try Internet Archive with simpler search
url = 'https://archive.org/advancedsearch.php'
params = {
    'q': 'coastal erosion',
    'fl[]': 'identifier',
    'fl[]': 'title',
    'rows': 10,
    'output': 'json',
}
try:
    r = requests.get(url, params=params, timeout=30)
    print(f'Status: {r.status_code}')
    print(f'URL: {r.url}')
    if r.status_code == 200:
        data = r.json()
        docs = data.get('response', {}).get('docs', [])
        for d in docs:
            ident = d.get('identifier', '?')
            title = d.get('title', '?')
            print(f'  {ident}: {title}')
    else:
        print(r.text[:500])
except Exception as e:
    print(f'Error: {e}')
