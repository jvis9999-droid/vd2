import json, time
from pathlib import Path

m = json.loads(Path('drafts/manifest_chunk_1.json').read_text(encoding='utf-8'))
public = Path('remotion-template/public')
public.mkdir(exist_ok=True)


def safe(t):
    return re.sub(r'[^a-z0-9]+', '_', t.lower()).strip('_')


def solid_slate_placeholder(title, i):
    """Create a solid #0D0F12 slate PNG placeholder with scene label in Electric Yellow."""
    import re
    from pathlib import Path
    # Generate a minimal 1x1px transparent PNG and let Remotion render the slate
    # We write a tiny SVG data URI that Remotion can use as a solid-color placeholder
    label = (title or "scene")[:15].replace(" ", "_")
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720"><rect width="1280" height="720" fill="#0D0F12"/><text x="640" y="360" fill="#FACC15" font-family="sans-serif" font-size="24" text-anchor="middle" dominant-baseline="middle">#{label}</text></svg>'
    fn = f'{safe(title)[:30]}_slate_{i}.svg'
    (public / fn).write_bytes(svg.encode('utf-8'))
    return fn


for i, s in enumerate(m['scenes']):
    if s.get('media'):
        continue
    # Build search query from visual_subject or search_queries
    queries = s.get('search_queries') or []
    q = queries[0] if queries else ' '.join((s.get('visual_subject') or '').split()[:3])
    # Search Pexels, Pixabay, Wikimedia first (already done by fetch_media)
    # If still missing, use solid slate placeholder instead of pollinations.ai
    fn = solid_slate_placeholder(s.get('title', 'scene'), i)
    s['media'] = fn
    s['media_source'] = 'slate'
    s['media_is_video'] = False
    s['media_license'] = 'cc0'
    print('[SLATE]', s.get('title'), fn)
    time.sleep(1)

Path('drafts/manifest_chunk_1.json').write_text(json.dumps(m, indent=2), encoding='utf-8')
print('done - all missing assets replaced with solid #0D0F12 slate placeholders')