import asyncio
import aiohttp
import requests
import os
import urllib.parse

PUBLIC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'remotion-template', 'public'))
os.makedirs(PUBLIC_DIR, exist_ok=True)

KEYWORDS = [
    "coastal landslide cliff",
    "cliffside mansion ocean",
    "coastal erosion california",
    "landslide hillside",
    "ocean cliff property",
]

async def fetch_wikimedia(keyword):
    url = "https://commons.wikimedia.org/w/api.php"
    params = {
        "action": "query",
        "format": "json",
        "list": "search",
        "srsearch": keyword,
        "srlimit": 5,
    }
    async with aiohttp.ClientSession() as session:
        async with session.get(url, params=params) as resp:
            data = await resp.json()
            results = data.get("query", {}).get("search", [])
            for r in results:
                title = r["title"]
                if not title.startswith("File:"):
                    continue
                # Get image info
                info_params = {
                    "action": "query",
                    "format": "json",
                    "titles": title,
                    "prop": "imageinfo",
                    "iiprop": "url|size",
                }
                async with session.get(url, params=info_params) as resp2:
                    info = await resp2.json()
                    pages = info.get("query", {}).get("pages", {})
                    for page in pages.values():
                        ii = page.get("imageinfo", [])
                        if ii:
                            img = ii[0]
                            if img.get("width", 0) * img.get("height", 0) > 20 * 1024:
                                return {"source": "wikimedia", "url": img["url"], "title": title}
    return None

async def fetch_all():
    results = []
    for kw in KEYWORDS:
        r = await fetch_wikimedia(kw)
        if r:
            results.append((kw, r))
    return results

def download_slate_placeholder(keyword, filename):
    """Write a solid #0D0F12 SVG placeholder with Electric Yellow scene label instead of AI image."""
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720">'
           '<rect width="1280" height="720" fill="#0D0F12"/>'
           '<text x="640" y="360" fill="#FACC15" font-family="Oswald, sans-serif" '
           'font-size="32" text-anchor="middle" dominant-baseline="middle">'
           f'{keyword}</text></svg>')
    path = os.path.join(PUBLIC_DIR, filename)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(svg)
    return path

if __name__ == "__main__":
    # Generate Pollinations illustrations for each scene (Wikimedia blocked)
    scenes = [
        ("coastal_landslide_cliff.jpg", "coastal landslide cliff california ocean, dramatic cliffside collapsing into pacific ocean, dark forensic style, yellow highlight accents, no text"),
        ("cliffside_mansion.jpg", "luxury multi-million dollar cliffside mansion california coast, on edge of eroding cliff, dark cinematic, yellow accent lighting, no text"),
        ("coastal_erosion.jpg", "coastal erosion buckling cracked street california, homes sliding, dark forensic illustration, yellow highlights, no text"),
        ("landslide_hillside.jpg", "slow motion landslide hillside earth mass moving into ocean, conveyor belt earth, dark forensic style, yellow accents, no text"),
        ("ocean_cliff_property.jpg", "ocean cliff property real estate california, luxury estate on cliff edge, dramatic sky, dark cinematic, yellow highlights, no text"),
    ]
    for filename, prompt in scenes:
        path = download_pollinations(prompt, filename)
        if path:
            print(f"Generated: {path}")
        else:
            print(f"Failed: {filename}")
