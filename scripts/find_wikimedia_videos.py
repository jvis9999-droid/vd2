import requests

# Search Wikimedia Commons for video files
url = 'https://commons.wikimedia.org/w/api.php'
params = {
    'action': 'query',
    'format': 'json',
    'list': 'search',
    'srsearch': 'coastal cliff ocean landslide',
    'srlimit': 20,
    'srnamespace': 6,
}
headers = {'User-Agent': 'PropertyDisasterBot/1.0'}
try:
    r = requests.get(url, params=params, headers=headers, timeout=30)
    print(f'Status: {r.status_code}')
    if r.status_code == 200:
        data = r.json()
        results = data.get('query', {}).get('search', [])
        for r in results:
            title = r.get('title', '?')
            snippet = r.get('snippet', '')
            print(f'  {title}')
            print(f'    {snippet[:100]}')
    else:
        print(r.text[:500])
except Exception as e:
    print(f'Error: {e}')
