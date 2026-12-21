import requests

# Search Wikimedia Commons specifically for video files
url = 'https://commons.wikimedia.org/w/api.php'
headers = {'User-Agent': 'PropertyDisasterBot/1.0'}

# Try searching with filetype:video
params = {
    'action': 'query',
    'format': 'json',
    'list': 'search',
    'srsearch': 'filetype:video landslide OR cliff OR coastal OR ocean',
    'srlimit': 50,
    'srnamespace': 6,
}
try:
    r = requests.get(url, params=params, headers=headers, timeout=30)
    print(f'Status: {r.status_code}')
    if r.status_code == 200:
        data = r.json()
        results = data.get('query', {}).get('search', [])
        print(f'Found {len(results)} results')
        for r in results[:20]:
            print(f'  {r.get("title", "?")}')
    else:
        print(r.text[:500])
except Exception as e:
    print(f'Error: {e}')
