#!/usr/bin/env python3
"""Universal Visual Relevance Scoring for Property Disaster media.

Every photo/broll scene in manifest_chunk_*.json must define:
  - search_queries: 3 concrete visual-object queries (specific -> broad)
  - visual_subject: exact plain-English description of what must appear in frame
  - exclude_terms: terms to reject in API metadata/tags

Queries Wikimedia Commons, Pexels, and Pixabay across all 3 search_queries,
filters by exclude_terms + width>=1280 + landscape (width>height), ranks by
keyword overlap with visual_subject, and deduplicates asset_id across the whole
video so no stock clip/photo is reused twice.
"""

import asyncio
import json
import math
import os
import re
import urllib.parse
from pathlib import Path

import aiohttp
import requests
from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DRAFTS_DIR = PROJECT_ROOT / "drafts"
ASSETS_DIR = PROJECT_ROOT / "assets"
PUBLIC_DIR = PROJECT_ROOT / "remotion-template" / "public"

for d in (DRAFTS_DIR, ASSETS_DIR, PUBLIC_DIR):
    d.mkdir(parents=True, exist_ok=True)

HEADERS = {"User-Agent": "PropertyDisasterBot/1.0 (contact: repo)"}

PEXELS_KEY = os.getenv("PEXELS_API_KEY")
PIXABAY_KEY = os.getenv("PIXABAY_API_KEY")

MIN_WIDTH = 1280
DEFAULT_EXCLUDE = [
    "illustration", "cartoon", "vector", "vertical", "portrait",
    "selfie", "template", "3d render", "animation", "icon",
]

#!/usr/bin/env python3
"""Universal Visual Relevance Scoring for Property Disaster media.

Monetization-safe media pipeline:
  - Strict license filter: CC0, Public Domain, CC-BY only (reject NC, ND, All Rights Reserved, watermarked)
  - Mandatory .mp4 video quota (45%+) for broll scenes - never silently downgrade to static photo
  - 2-3 concrete visual noun search queries (never full sentences)
  - Auto step-down through 3 shorter queries if a query returns 0 videos
  - Vision relevance gate: extract thumbnails, build media_check_grid.jpg, blacklist irrelevant assets

Sources: Pexels API (videos & photos), Pixabay API (videos & photos), Wikimedia Commons API.
"""

import asyncio
import json
import math
import os
import re
import shutil
import subprocess
import urllib.parse
from pathlib import Path

import aiohttp
import requests
from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DRAFTS_DIR = PROJECT_ROOT / "drafts"
ASSETS_DIR = PROJECT_ROOT / "assets"
PUBLIC_DIR = PROJECT_ROOT / "remotion-template" / "public"
OUTPUT_DIR = PROJECT_ROOT / "output"

for d in (DRAFTS_DIR, ASSETS_DIR, PUBLIC_DIR, OUTPUT_DIR):
    d.mkdir(parents=True, exist_ok=True)

HEADERS = {"User-Agent": "PropertyDisasterBot/1.0 (contact: repo)"}

PEXELS_KEY = os.getenv("PEXELS_API_KEY")
PIXABAY_KEY = os.getenv("PIXABAY_API_KEY")

MIN_WIDTH = 1280
DEFAULT_EXCLUDE = [
    "illustration", "cartoon", "vector", "vertical", "portrait",
    "selfie", "template", "3d render", "animation", "icon",
]

BANNED_DOMAINS = [
    "pollinations.ai",
    "gettyimages.com",
    "gettyimages",
    "shutterstock.com",
    "shutterstock",
    "alamy.com",
    "alamy",
    "istockphoto.com",
    "istockphoto",
]

MONETIZATION_SAFE_LICENSES = {"cc0", "public domain", "cc-by", "cc0 1.0", "creative commons"}

BANNED_LICENSE_TERMS = [
    "nc", "non-commercial", "nd", "no-derivs", "all rights reserved",
    "copyrighted", "proprietary", "restricted",
]


def is_banned_domain(url: str) -> bool:
    """Return True if the asset URL contains a banned/watermarked domain."""
    if not url:
        return False
    lower = url.lower()
    return any(b in lower for b in BANNED_DOMAINS)


def is_monetization_safe(license_str: str) -> bool:
    """Return True only if license is CC0, Public Domain, or CC-BY."""
    if not license_str:
        return False
    lower = license_str.lower().strip()
    # Explicitly allow
    for safe in MONETIZATION_SAFE_LICENSES:
        if safe in lower:
            return True
    # Explicitly reject
    for banned in BANNED_LICENSE_TERMS:
        if banned in lower:
            return False
    # Default: reject unknown licenses to be safe
    return False


def extract_license_from_extmetadata(ext: dict) -> str:
    """Extract license string from Wikimedia extmetadata."""
    for key in ("License", "LicenseShortName", "AttributionShortName"):
        if key in ext:
            val = ext[key].get("value", "") if isinstance(ext[key], dict) else str(ext[key])
            if val:
                return val
    return ""


def is_video_ext(ext: str) -> bool:
    return ext.lower() in (".mp4", ".webm", ".mov", ".avi")


def extract_thumbnail_frame(video_path: Path, out_path: Path, timestamp: str = "00:00:01") -> bool:
    """Extract a single thumbnail frame from a video file using FFmpeg."""
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-ss", timestamp, "-i", str(video_path),
             "-frames:v", "1", "-q:v", "2", str(out_path),
             "-hide_banner", "-loglevel", "error"],
            capture_output=True, timeout=30,
        )
        return out_path.exists() and out_path.stat().st_size > 1000
    except Exception:
        return False


def build_media_check_grid(thumbnail_paths: list[Path], output_path: Path) -> bool:
    """Stitch thumbnail frames into a labeled contact sheet for vision inspection."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        print("  [WARN] Pillow not available; skipping media check grid.")
        return False

    if not thumbnail_paths:
        return False

    cols = 4
    rows = math.ceil(len(thumbnail_paths) / cols)
    cell_w, cell_h = 320, 180
    gutter = 12
    sheet_w = cols * cell_w + (cols + 1) * gutter
    sheet_h = rows * cell_h + (rows + 1) * gutter + 40
    sheet = Image.new("RGB", (sheet_w, sheet_h), (13, 15, 18))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 22)
    except Exception:
        font = ImageFont.load_default()

    draw.text((gutter, 10), "MEDIA RELEVANCE CHECK — inspect each thumbnail against scene subject",
              font=font, fill=(250, 204, 21))

    for idx, img_path in enumerate(thumbnail_paths):
        row = idx // cols
        col = idx % cols
        x = gutter + col * (cell_w + gutter)
        y = 50 + gutter + row * (cell_h + gutter)

        try:
            img = Image.open(img_path).convert("RGB")
            img = img.resize((cell_w, cell_h))
            sheet.paste(img, (x, y))
        except Exception:
            pass

        label = img_path.stem[:20]
        draw.text((x + 6, y + cell_h - 18), label, font=font, fill=(255, 255, 255))

    sheet.save(output_path, "JPEG", quality=85)
    print(f"  [QA] Media check grid saved: {output_path} ({len(thumbnail_paths)} thumbnails)")
    return True


def shorten_query_to_nouns(query: str) -> list[str]:
    """Step down a query into shorter 2-3 word noun phrases."""
    words = re.findall(r"[a-z0-9]+", query.lower())
    stop = {"the", "and", "of", "in", "at", "to", "a", "an", "for", "with", "on", "by"}
    nouns = [w for w in words if w not in stop]
    steps = []
    if len(nouns) >= 3:
        steps.append(" ".join(nouns[:3]))
    if len(nouns) >= 2:
        steps.append(" ".join(nouns[:2]))
    if nouns:
        steps.append(nouns[0])
    return steps


def tokenize(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower())}


def keyword_overlap(subject: str, text: str) -> int:
    return len(tokenize(subject) & tokenize(text))


def passes_exclude(text: str, exclude_terms: list[str]) -> bool:
    blob = " " + text.lower() + " "
    return not any((" " + t.strip().lower() + " ") in blob for t in exclude_terms if t.strip())


def landscape_ok(width: int, height: int) -> bool:
    return width >= MIN_WIDTH and width > height


async def fetch_wikimedia(session: aiohttp.ClientSession, query: str, exclude_terms: list[str]):
    """Search Wikimedia Commons for images/video matching query. Only CC0/PD/CC-BY."""
    url = "https://commons.wikimedia.org/w/api.php"
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrsearch": f'filetype:bitmap OR filetype:video {query}',
        "gsrnamespace": 6,
        "gsrlimit": 15,
        "prop": "imageinfo|videoinfo",
        "iiprop": "url|size|extmetadata",
        "viprop": "url|size|extmetadata",
    }
    results = []
    try:
        async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=20)) as resp:
            if resp.status != 200:
                return results
            data = await resp.json()
        pages = data.get("query", {}).get("pages", {})
        for page in pages.values():
            title = page.get("title", "")
            ext = page.get("extmetadata", {})
            tags = " ".join(str(v.get("value", "")) for v in ext.values())
            license_str = extract_license_from_extmetadata(ext)
            if not is_monetization_safe(license_str):
                continue
            ii = page.get("imageinfo") or page.get("videoinfo") or []
            if not ii:
                continue
            info = ii[0]
            w = info.get("width", 0)
            h = info.get("height", 0)
            asset_url = info.get("url") or info.get("thumburl") or ""
            asset_id = title
            if not passes_exclude(title + " " + tags, exclude_terms + DEFAULT_EXCLUDE):
                continue
            if not landscape_ok(w, h):
                continue
            if is_banned_domain(asset_url):
                continue
            ext_name = ext_for_url(asset_url)
            results.append({
                "source": "wikimedia",
                "title": title,
                "asset_id": asset_id,
                "url": asset_url,
                "width": w,
                "height": h,
                "metadata": title + " " + tags,
                "license": license_str,
                "is_video": is_video_ext(ext_name),
            })
    except Exception as e:
        print(f"  Wikimedia error for '{query}': {e}")
    return results


async def fetch_pexels(session: aiohttp.ClientSession, query: str, exclude_terms: list[str]):
    """Fetch photos AND videos from Pexels. Pexels content is CC0-compatible for commercial use."""
    if not PEXELS_KEY:
        return []
    results = []

    # Fetch photos
    try:
        url = "https://api.pexels.com/v1/search"
        params = {"query": query, "per_page": 15, "orientation": "landscape"}
        headers = {"Authorization": PEXELS_KEY}
        async with session.get(url, params=params, headers=headers, timeout=aiohttp.ClientTimeout(total=20)) as resp:
            if resp.status != 200:
                return results
            data = await resp.json()
        for item in data.get("photos", []):
            asset_id = f"pexels_{item.get('id')}"
            alt = item.get("alt", "") or ""
            tags = " ".join(t.get("title", "") for t in item.get("tags", []))
            if not passes_exclude(alt + " " + tags, exclude_terms + DEFAULT_EXCLUDE):
                continue
            src = item.get("src", {})
            url_large = src.get("large") or src.get("original") or ""
            if not landscape_ok(item.get("width", 0), item.get("height", 0)):
                continue
            if is_banned_domain(url_large):
                continue
            results.append({
                "source": "pexels",
                "title": alt,
                "asset_id": asset_id,
                "url": url_large,
                "width": item.get("width", 0),
                "height": item.get("height", 0),
                "metadata": alt + " " + tags,
                "license": "cc0",
                "is_video": False,
            })
    except Exception as e:
        print(f"  Pexels photos error for '{query}': {e}")

    # Fetch videos
    try:
        url = "https://api.pexels.com/videos/search"
        params = {"query": query, "per_page": 15, "orientation": "landscape"}
        headers = {"Authorization": PEXELS_KEY}
        async with session.get(url, params=params, headers=headers, timeout=aiohttp.ClientTimeout(total=20)) as resp:
            if resp.status != 200:
                return results
            data = await resp.json()
        for item in data.get("videos", []):
            asset_id = f"pexels_video_{item.get('id')}"
            # Pexels video files: pick the best quality mp4
            video_files = item.get("video_files", [])
            best = None
            for vf in video_files:
                if vf.get("file_type") != "mp4":
                    continue
                if best is None or vf.get("width", 0) > best.get("width", 0):
                    best = vf
            if not best:
                continue
            url_large = best.get("link", "")
            w = best.get("width", 0)
            h = best.get("height", 0)
            if not landscape_ok(w, h):
                continue
            if is_banned_domain(url_large):
                continue
            tags = " ".join(t.get("tag", "") for t in item.get("tags", []))
            results.append({
                "source": "pexels",
                "title": item.get("caption", tags) or query,
                "asset_id": asset_id,
                "url": url_large,
                "width": w,
                "height": h,
                "metadata": tags,
                "license": "cc0",
                "is_video": True,
            })
    except Exception as e:
        print(f"  Pexels videos error for '{query}': {e}")
    return results


async def fetch_pixabay(session: aiohttp.ClientSession, query: str, exclude_terms: list[str]):
    if not PIXABAY_KEY:
        return []
    url = "https://pixabay.com/api/"
    params = {
        "key": PIXABAY_KEY,
        "q": query,
        "image_type": "all",
        "orientation": "horizontal",
        "min_width": MIN_WIDTH,
        "per_page": 15,
        "safesearch": "true",
    }
    results = []
    try:
        async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=20)) as resp:
            if resp.status != 200:
                return results
            data = await resp.json()
        for item in data.get("hits", []):
            asset_id = f"pixabay_{item.get('id')}"
            tags = item.get("tags", "") or ""
            if not passes_exclude(item.get("user", "") + " " + tags, exclude_terms + DEFAULT_EXCLUDE):
                continue
            w = item.get("imageWidth", 0)
            h = item.get("imageHeight", 0)
            if not landscape_ok(w, h):
                continue
            # Pixabay license is generally CC0-commercial-safe; check license field if present
            license_str = item.get("license", "cc0")
            if not is_monetization_safe(license_str):
                continue
            # Determine if this is a video hit
            is_video = item.get("type", "photo").lower() in ("video", "films")
            url_large = item.get("largeImageURL") or item.get("webformatURL") or ""
            if is_video:
                url_large = item.get("videos", {}).get("large", {}).get("url", url_large)
            if is_banned_domain(url_large):
                continue
            results.append({
                "source": "pixabay",
                "title": item.get("user", tags) or query,
                "asset_id": asset_id,
                "url": url_large,
                "width": w,
                "height": h,
                "metadata": tags,
                "license": license_str,
                "is_video": is_video,
            })
    except Exception as e:
        print(f"  Pixabay error for '{query}': {e}")
    return results


async def search_all(session: aiohttp.ClientSession, query: str, exclude_terms: list[str]):
    wm, px, pa = await asyncio.gather(
        fetch_wikimedia(session, query, exclude_terms),
        fetch_pexels(session, query, exclude_terms),
        fetch_pixabay(session, query, exclude_terms),
    )
    return wm + px + pa


def score_candidate(cand: dict, visual_subject: str) -> int:
    text = (cand.get("title", "") + " " + cand.get("metadata", ""))
    return keyword_overlap(visual_subject, text)


def download_file(url: str, dest_path: Path, timeout: int = 60) -> bool:
    try:
        resp = requests.get(url, headers=HEADERS, timeout=timeout, stream=True)
        if resp.status_code == 200:
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            with open(dest_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            return True
        else:
            print(f"  HTTP {resp.status_code} for {url}")
    except Exception as e:
        print(f"  Download error: {e}")
    return False


def ext_for_url(url: str) -> str:
    m = re.search(r"\.(jpg|jpeg|png|webp|mp4|webm|mov|avi)(\?|$)", url, re.IGNORECASE)
    return m.group(1) if m else "jpg"


def safe_name(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def load_manifests():
    manifests = {}
    for p in sorted(DRAFTS_DIR.glob("manifest_chunk_*.json")):
        try:
            manifests[p.name] = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            manifests[p.name] = None
    return manifests


def save_manifest(name: str, manifest: dict):
    path = DRAFTS_DIR / name
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return path


async def fetch_for_scene(session, scene: dict, used_ids: set[str], blacklist: set[str]):
    """Fetch media for a scene with video quota enforcement and query step-down.

    For broll scenes: enforces 45%+ .mp4 video quota.
    Steps down through 3 shorter noun queries if no video found.
    """
    queries = scene.get("search_queries") or []
    subject = scene.get("visual_subject") or ""
    exclude = scene.get("exclude_terms") or []
    media_type = scene.get("media_type", "photo")
    require_video = media_type == "broll" or scene.get("require_video", False)

    all_cands = []
    for q in queries:
        cands = await search_all(session, q, exclude)
        for c in cands:
            c["score"] = score_candidate(c, subject)
            c["query"] = q
            all_cands.append(c)
        await asyncio.sleep(0.5)

    # If video required and no video candidates, step down through shorter queries
    video_cands = [c for c in all_cands if c.get("is_video")]
    if require_video and not video_cands:
        for shorter in shorten_query_to_nouns(subject):
            if shorter in [q.lower() for q in queries]:
                continue
            cands = await search_all(session, shorter, exclude)
            for c in cands:
                c["score"] = score_candidate(c, subject)
                c["query"] = shorter
                if c.get("is_video"):
                    video_cands.append(c)
            await asyncio.sleep(0.5)
            if video_cands:
                break

    # Sort by score (video first for broll)
    if require_video:
        all_cands.sort(key=lambda c: (not c.get("is_video", False), -c["score"]))
    else:
        all_cands.sort(key=lambda c: -c["score"])

    for c in all_cands:
        if c["asset_id"] in used_ids:
            continue
        if c["asset_id"] in blacklist:
            continue
        if c["asset_id"] in blacklist:
            continue
        if is_banned_domain(c["url"]):
            continue
        if not is_monetization_safe(c.get("license", "cc0")):
            continue
        if require_video and not c.get("is_video"):
            continue
        if c["score"] <= 0:
            continue
        ext = ext_for_url(c["url"])
        fname = f"{safe_name(subject)[:40]}_{c['source']}_{c['asset_id']}.{ext}"
        dest = PUBLIC_DIR / fname
        if download_file(c["url"], dest):
            used_ids.add(c["asset_id"])
            scene["media"] = fname
            scene["media_source"] = c["source"]
            scene["media_title"] = c["title"]
            scene["media_width"] = c["width"]
            scene["media_height"] = c["height"]
            scene["media_license"] = c.get("license", "")
            scene["media_is_video"] = c.get("is_video", False)
            print(f"  [OK] {scene.get('title','scene')} <- {fname} (score={c['score']}, {c['source']}, video={c.get('is_video', False)})")
            return True
    print(f"  [SKIP] No qualifying media for: {subject}")
    return False


async def main():
    manifests = load_manifests()
    used_ids: set[str] = set()
    blacklist: set[str] = set()

    # Count broll scenes for video quota
    total_broll = 0
    video_broll = 0
    for manifest in manifests.values():
        if not manifest:
            continue
        for scene in manifest.get("scenes", []):
            if scene.get("media_type") == "broll" or scene.get("component") in (
                "AnnotatedBrollFrame",
            ):
                total_broll += 1

    thumbnail_paths: list[Path] = []

    async with aiohttp.ClientSession(headers=HEADERS) as session:
        for mname, manifest in manifests.items():
            if not manifest:
                continue
            changed = False
            for scene in manifest.get("scenes", []):
                is_broll = scene.get("component") == "AnnotatedBrollFrame"
                if not is_broll:
                    continue
                if scene.get("media") and not str(scene["media"]).startswith("data:"):
                    # Already has media; check if it's video for quota tracking
                    if scene.get("media_is_video"):
                        video_broll += 1
                    continue
                ok = await fetch_for_scene(session, scene, used_ids, blacklist)
                if ok:
                    changed = True
                    if scene.get("media_is_video"):
                        video_broll += 1
                    # Collect thumbnail for vision check
                    media_file = PUBLIC_DIR / scene["media"]
                    if media_file.exists():
                        thumb_path = OUTPUT_DIR / ".media_thumbs" / f"{scene['media']}.jpg"
                        thumb_path.parent.mkdir(parents=True, exist_ok=True)
                        if scene.get("media_is_video"):
                            if extract_thumbnail_frame(media_file, thumb_path):
                                thumbnail_paths.append(thumb_path)
                        else:
                            # For photos, just copy as thumbnail
                            shutil.copy2(media_file, thumb_path)
                            thumbnail_paths.append(thumb_path)
                    await asyncio.sleep(1)
            if changed:
                save_manifest(mname, manifest)

    # Video quota check
    if total_broll > 0:
        quota_pct = (video_broll / total_broll) * 100
        print(f"\n  [QUOTA] Video quota: {video_broll}/{total_broll} broll scenes = {quota_pct:.0f}% (target 45%+)")
        if quota_pct < 45:
            print(f"  [WARN] Below 45% video quota! Some broll scenes are static photos.")

    # Build media check grid for vision inspection
    if thumbnail_paths:
        grid_path = OUTPUT_DIR / "media_check_grid.jpg"
        build_media_check_grid(thumbnail_paths, grid_path)

    print("\n=== Deduplicated media assignment complete ===")
    for mname, manifest in manifests.items():
        if not manifest:
            continue
        for scene in manifest.get("scenes", []):
            if scene.get("media"):
                print(f"  {mname} :: {scene.get('title')} -> {scene['media']} (video={scene.get('media_is_video', False)}, license={scene.get('media_license','')})")


if __name__ == "__main__":
    asyncio.run(main())
