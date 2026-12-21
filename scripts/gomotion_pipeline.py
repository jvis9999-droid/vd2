#!/usr/bin/env python3
"""GoMotion editorial, media, thumbnail-support, and sound-design helpers.

Runs inside the GitHub Actions cloud pipeline. No paid media or local rendering.
"""

import html
import json
import math
import os
import random
import re
import shutil
import struct
import subprocess
import time
import urllib.parse
import urllib.request
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Load .env (local API keys) without requiring python-dotenv.
def _load_env():
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v

_load_env()
PROJECT_ASSETS = ROOT / "project" / "assets"
MEDIA_DIR = ROOT / "remotion-template" / "public" / "media"
ASSETS = ROOT / "public" / "assets"
WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
BROWSER_HEADERS = {"User-Agent": USER_AGENT, "Accept": "application/json, text/plain, */*"}
WIKIMEDIA_NEGATIVE_KEYWORDS = (
    "comic", "strip", "papyrus", "painting", "museum", "spain", "quebec",
    "melbourne", "dubai", "palm jumeirah",
)
LOCAL_LANDMARK_TERMS = (
    "forest city", "johor singapore causeway", "johor-singapore causeway",
    "country garden", "tanjung kupang", "iskandar puteri",
)
MOVING_VIDEO_TERMS = (
    "urban", "construction", "skyline", "ocean", "city", "apartment",
    "reclamation", "crane", "coast", "mangrove", "fishing", "office",
)
FULLSCREEN_GRAPHICS = {
    "SilhouetteTerritoryMap", "ThesisStatementCard", "ActorNodeBoard",
    "TelemetryCurveAndGauge", "KineticQuoteCard", "InteractiveMapPin",
    "AnimatedBarChart", "LegalDocHighlight",
}
TRANSITIONS = ["snap", "snap", "dissolve", "snap", "snap", "wipe", "snap", "snap", "dissolve", "snap"]


def log(message):
    print(f"[gomotion] {message}", flush=True)


def _temp_download_path():
    """Return a temp file path that exists on both Linux and Windows."""
    import tempfile
    fd, path = tempfile.mkstemp(suffix="_dl", prefix="rb_")
    os.close(fd)
    return path


def request_bytes(url, headers=None, timeout=90, retries=3):
    merged = {"User-Agent": USER_AGENT, **(headers or {})}
    last_error = None
    dl_path = _temp_download_path()
    try:
        for attempt in range(retries):
            try:
                # Use curl with --max-time for robust downloads that don't hang
                # indefinitely on slow/stale CDN connections (e.g. Pixabay CDN).
                cmd = ["curl", "-fsSL", "--max-time", str(timeout), "-o", dl_path]
                for hkey, hval in merged.items():
                    cmd.extend(["-H", f"{hkey}: {hval}"])
                cmd.append(url)
                result = subprocess.run(cmd, capture_output=True, timeout=timeout + 5)
                if result.returncode != 0:
                    stderr = result.stderr.decode()[:200]
                    # HTTP 429 (curl exit 22) — fail fast so the caller can fall
                    # back to the next media source instead of waiting minutes.
                    if result.returncode == 22 and "429" in stderr:
                        raise RuntimeError(f"HTTP 429 rate-limited: {url[:80]}")
                    raise RuntimeError(f"curl failed (exit {result.returncode}): {stderr}")
                with open(dl_path, "rb") as f:
                    return f.read(), "application/octet-stream"
            except Exception as exc:
                last_error = exc
                if attempt < retries - 1:
                    time.sleep(1.0)
        raise RuntimeError(f"Download failed: {last_error}")
    finally:
        try:
            os.unlink(dl_path)
        except OSError:
            pass


def request_json(url, params=None, headers=None):
    full_url = f"{url}?{urllib.parse.urlencode(params or {})}" if params else url
    raw, _ = request_bytes(full_url, headers=headers, timeout=60)
    return json.loads(raw.decode("utf-8"))


def short_query(scene):
    value = (
        scene.get("media_query") or scene.get("search_query")
        or scene.get("bg_image_query") or scene.get("title")
        or scene.get("visual_subject") or "city skyline"
    )
    return " ".join(str(value).split()[:3]) or "city skyline"


def wikimedia_blocked(value):
    searchable = html.unescape(re.sub(r"<[^>]+>", " ", str(value))).lower()
    return any(keyword in searchable for keyword in WIKIMEDIA_NEGATIVE_KEYWORDS)


# ---------------------------------------------------------------------------
# Deterministic media scoring & query fallback (new)
# ---------------------------------------------------------------------------

OFFTOPIC_TERMS = (
    "space", "astronaut", "nasa", "mars", "moon", "galaxy", "rocket", "satellite",
    "unicorn", "dragon", "fantasy", "cartoon", "anime",
)
LOCATION_KEYWORDS = frozenset({
    "johor", "malaysia", "singapore", "forest city", "causeway", "strait",
    "tanjung kupang", "iskandar puteri",
})
SCENE_KEYWORDS = frozenset({
    "construction", "reclamation", "crane", "skyline", "city", "urban", "office",
    "apartment", "building", "coast", "coastal", "mangrove", "fishing", "ocean",
    "water", "harbor", "harbour", "port", "dock", "ship", "boat", "financial",
    "district", "street", "road", "bridge", "traffic", "residential", "house",
    "home", "school", "hospital", "mall", "shopping", "airport", "seaport",
})


def scene_keywords(scene):
    """Extract narration/location keywords from a scene for relevance scoring."""
    text_parts = [
        scene.get("sentence", ""),
        scene.get("title", ""),
        scene.get("media_query", ""),
        scene.get("location", ""),
        scene.get("region", ""),
        scene.get("label", ""),
        scene.get("detail", ""),
    ]
    text = " ".join(str(p) for p in text_parts).lower()
    return set(token for token in re.findall(r"[a-z0-9]+", text) if len(token) > 2)


def candidate_score(candidate, scene_keywords_set, want_video=False, previous_media=None):
    """
    Deterministically score a media candidate (higher = better).

    Factors:
      * Landscape orientation (width > height) strongly preferred for 16:9 scenes.
      * Resolution: higher width is better; penalize low-resolution clips.
      * Keyword overlap between scene narration/location and candidate title/tags.
      * Off-topic mismatch penalty (space/astronauts for coastal reclamation, etc.).
      * Duplicate penalty: exact same clip used in the previous scene.
    """
    score = 0.0
    title = str(candidate.get("title", "")).lower()
    metadata = str(candidate.get("metadata", "")).lower()
    text = f"{title} {metadata}"
    width = int(candidate.get("width", 0) or 0)
    height = int(candidate.get("height", 0) or 0)
    is_video = bool(candidate.get("is_video", False))

    # 1) Landscape preference for 16:9 scenes.
    if width > 0 and height > 0:
        if width > height:
            score += 25  # landscape bonus
            if width >= 1280:
                score += 15  # high-res landscape bonus
        elif width == height:
            score += 5  # square neutral
        else:
            score -= 30  # portrait penalty when landscape options exist
    else:
        score -= 10  # unknown dimensions

    # 2) Keyword overlap reward (scene narration/location vs candidate text).
    cand_tokens = set(token for token in re.findall(r"[a-z0-9]+", text) if len(token) > 2)
    overlap = len(scene_keywords_set & cand_tokens)
    score += overlap * 6

    # Location keyword match is especially valuable.
    loc_overlap = len(LOCATION_KEYWORDS & cand_tokens)
    score += loc_overlap * 8

    # Scene keyword match.
    scene_overlap = len(SCENE_KEYWORDS & cand_tokens)
    score += scene_overlap * 4

    # 3) Off-topic mismatch penalty / rejection.
    off_topic = any(term in text for term in OFFTOPIC_TERMS)
    if off_topic:
        score -= 60  # strong penalty for clearly off-topic content
    # Reject clearly unrelated landmarks/cities (space, unrelated major cities).
    unrelated_city = any(term in text for term in ("new york", "london", "tokyo", "dubai", "sydney",
                                                    "paris", "berlin", "mumbai", "delhi"))
    if unrelated_city and not any(term in text for term in LOCATION_KEYWORDS):
        score -= 40

    # 4) Duplicate avoidance: same clip as previous scene.
    if previous_media and candidate.get("asset_id") == previous_media:
        score -= 50

    # 5) Prefer video for video scenes.
    if want_video and is_video:
        score += 20

    return score


def shorten_query_for_retry(query):
    """Produce cleaner/broader 2-3 word topic + location keyword queries."""
    words = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 2]
    stop = {"the", "and", "of", "in", "at", "to", "a", "an", "for", "with", "on", "by",
            "from", "that", "this", "has", "have", "been", "were", "was", "are"}
    nouns = [w for w in words if w not in stop]
    variants = []
    # Keep topic + location pairs (e.g. "coastal reclamation", "johor strait").
    for i in range(len(nouns) - 1):
        pair = f"{nouns[i]} {nouns[i+1]}"
        if pair not in variants:
            variants.append(pair)
    # Single strongest noun.
    if nouns:
        variants.append(nouns[0])
    # Broader 2-word combos.
    if len(nouns) >= 2:
        variants.append(f"{nouns[0]} {nouns[-1]}")
    return variants[:4]


def fetch_media_for_scene(scene, index, want_video, previous_media_id=None):
    """
    Fetch media for a single scene with deterministic scoring + query fallback.

    Order:
      1) Pexels / Pixabay (when keys configured) — primary source.
      2) Wikimedia Commons (zero-key, strict license whitelist) — one attempt only.
      3) Zero-key Wikimedia video fallback / Archive.org video fallback.
      4) Local project/assets/ — final fallback so the scene never goes blank.

    Retries with cleaner/broader topic + location keywords if no results or the
    top candidate is off-topic. Falls back to Wikimedia Commons or local
    project/assets/ so the scene never goes blank.
    """
    query = short_query(scene)
    scene_kw = scene_keywords(scene)
    landmark = local_landmark_query(query)

    all_candidates = []

    def try_wikimedia(q, is_video_search=False):
        if is_video_search:
            return wikimedia_video_asset(q, index)
        return wikimedia_asset(q, index, landmark=landmark)

    def try_providers(q, prefer_video):
        for provider in (pexels_asset, pixabay_asset):
            asset = provider(q, index, prefer_video)
            if asset:
                return asset
        return None

    # Query variants: original first, then shorter/broader topic + location combos.
    query_variants = [query] + shorten_query_for_retry(query)
    seen_queries = set()

    # 1) Providers (Pexels/Pixabay) — try all query variants (no rate-limit
    #    concerns). This is the primary media source.
    for q in query_variants:
        qkey = q.lower()
        if qkey in seen_queries:
            continue
        seen_queries.add(qkey)
        asset = try_providers(q, want_video)
        if asset:
            asset["_query"] = q
            all_candidates.append(asset)

    # 2) Wikimedia Commons — one attempt only with the original query, to avoid
    #    rate limiting.
    asset = try_wikimedia(query, is_video_search=want_video)
    if asset:
        asset["_query"] = query
        all_candidates.append(asset)

    # 3) Zero-key video fallbacks for video scenes (Wikimedia video, Archive.org).
    if want_video:
        asset = wikimedia_video_asset(query, index)
        if asset:
            asset["_query"] = query
            all_candidates.append(asset)
        if not any(c.get("is_video") for c in all_candidates):
            asset = archive_org_video_asset(query, index)
            if asset:
                asset["_query"] = query
                all_candidates.append(asset)

    # Score and rank candidates.
    best = None
    best_score = float("-inf")
    for cand in all_candidates:
        source = str(cand.get("media_source", ""))
        if "WATERMARKED" in source or is_watermarked_domain(cand.get("media", "")):
            continue
        score = candidate_score(cand, scene_kw, want_video=want_video,
                                previous_media=previous_media_id)
        if score > best_score:
            best_score = score
            best = cand

    if best:
        best.pop("_query", None)
        log(f"Scene {index}: selected media score={best_score:.1f} query='{best.get('_query','')}'")
        return best

    # No candidate scored: fall back to local archive, then generic photo.
    local = local_asset(scene, index, query)
    if local:
        log(f"Scene {index}: local archive fallback for '{query}'")
        return local

    # Last-resort generic photo from providers (prefer photo even for video
    # scenes so the scene never goes blank).
    for candidate in query_candidates(scene, query)[:2]:
        asset = try_providers(candidate, prefer_video=False)
        if asset:
            log(f"Scene {index}: generic photo fallback '{candidate}'")
            return asset

    return None


def local_landmark_query(query):
    normalized = query.lower().replace("–", "-")
    return any(term in normalized for term in LOCAL_LANDMARK_TERMS)


def query_candidates(scene, query):
    """Original concrete query plus three shorter, two-word video searches."""
    words = query.split()
    if any(term in query.lower() for term in ("construction", "reclamation", "crane")):
        fallbacks = ["construction site", "building cranes", "urban construction"]
    elif any(term in query.lower() for term in ("ocean", "coast", "mangrove", "fishing")):
        fallbacks = ["coastal water", "ocean shoreline", "fishing boats"]
    elif any(term in query.lower() for term in ("office", "financial", "currency")):
        fallbacks = ["business office", "financial district", "modern office"]
    else:
        fallbacks = ["urban skyline", "city aerial", "city buildings"]
    original = " ".join(words[:3])
    candidates = [original]
    if len(words) > 2:
        candidates.append(" ".join(words[:2]))
    candidates.extend(fallbacks)
    return list(dict.fromkeys(candidate for candidate in candidates if candidate))[:4]


def video_path(path):
    return str(path).lower().endswith((".mp4", ".webm", ".mov"))


def write_poster(video, destination):
    try:
        subprocess.run([
            "ffmpeg", "-y", "-ss", "0.5", "-i", str(video),
            "-frames:v", "1", "-q:v", "2", str(destination),
            "-hide_banner", "-loglevel", "error",
        ], check=True, capture_output=True)
        return destination if destination.exists() else None
    except Exception:
        return None


def transcode_video(source, destination):
    """Transcode any video to H.264 30fps MP4 for Remotion <OffthreadVideo>."""
    try:
        subprocess.run([
            "ffmpeg", "-y", "-i", str(source),
            "-c:v", "libx264", "-preset", "fast", "-crf", "28",
            "-r", "30", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "96k",
            "-movflags", "+faststart",
            str(destination),
            "-hide_banner", "-loglevel", "error",
        ], check=True, capture_output=True)
        return destination if destination.exists() else None
    except Exception:
        return None


def image_extension(content_type, url):
    mime = (content_type or "").lower()
    if "png" in mime:
        return ".png"
    if "webp" in mime:
        return ".webp"
    suffix = Path(urllib.parse.urlparse(url).path).suffix.lower()
    return suffix if suffix in (".jpg", ".jpeg", ".png", ".webp") else ".jpg"


def local_asset(scene, index, query):
    explicit = scene.get("media_file") or scene.get("local_media")
    candidates = []
    if explicit and PROJECT_ASSETS.exists():
        candidate = (PROJECT_ASSETS / str(explicit)).resolve()
        if PROJECT_ASSETS.resolve() in candidate.parents and candidate.is_file():
            candidates.append(candidate)
    if not candidates and PROJECT_ASSETS.exists():
        tokens = [scene.get("id", "").lower()] + [token for token in query.lower().split() if len(token) > 2]
        for path in sorted(PROJECT_ASSETS.iterdir()):
            if path.is_file() and path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".mp4", ".webm", ".mov"):
                if any(token and token in path.stem.lower() for token in tokens):
                    candidates.append(path)
                    break
    if not candidates:
        return None
    source = candidates[0]
    destination = MEDIA_DIR / f"scene_{index:02d}{source.suffix.lower()}"
    shutil.copyfile(source, destination)
    asset = {
        "media": f"media/{destination.name}",
        "media_type": "video" if video_path(destination) else "photo",
        "media_source": f"LOCAL ARCHIVE / {source.name}",
        "asset_id": f"local_{source.name}",
    }
    if video_path(destination):
        poster = write_poster(destination, MEDIA_DIR / f"scene_{index:02d}_poster.jpg")
        if poster:
            asset["poster"] = f"media/{poster.name}"
    return asset


# Strict license whitelist: Public domain, CC0, CC-BY-3.0, CC-BY-4.0 only.
# Reject CC-BY-SA, NC, ND, All Rights Reserved, and any unknown license.
STRICT_LICENSES = {"cc0", "public domain", "cc-by-3.0", "cc-by-4.0", "cc by 3.0", "cc by 4.0"}
WATERMARKED_DOMAINS = (
    "gettyimages", "gettyimages.com", "shutterstock", "shutterstock.com",
    "alamy", "alamy.com", "istockphoto", "istockphoto.com", "123rf",
    "dreamstime", "canstockphoto", "depositphotos", "pollinations.ai",
)


def license_allowed(value):
    """Strict whitelist: only Public domain, CC0, CC-BY-3.0, CC-BY-4.0."""
    license_name = (value or "").lower().strip()
    if not license_name:
        return False
    # Reject anything with NC/ND/All Rights Reserved/copyrighted/proprietary.
    for term in ("nc", "non-commercial", "nd", "no-derivs", "all rights reserved",
                 "copyrighted", "proprietary", "restricted"):
        if term in license_name:
            return False
    return any(safe in license_name for safe in STRICT_LICENSES)


def is_watermarked_domain(url):
    """Reject watermarked stock-image domains."""
    if not url:
        return True
    lower = str(url).lower()
    return any(domain in lower for domain in WATERMARKED_DOMAINS)


def wikimedia_asset(query, index, landmark=False):
    try:
        results = request_json(WIKIMEDIA_API, {
            "action": "query", "list": "search", "srsearch": query,
            "srnamespace": 6, "srlimit": 8, "format": "json",
        }).get("query", {}).get("search", [])
        landmark_terms = ("johor", "malaysia", "forest city", "causeway", "singapore")
        titles = [
            result["title"] for result in results
            if result.get("title")
            and not wikimedia_blocked(json.dumps(result, ensure_ascii=False))
            and (not landmark or sum(term in result["title"].lower() for term in landmark_terms) >= 2)
        ]
        if not titles:
            return None
        pages = request_json(WIKIMEDIA_API, {
            "action": "query", "titles": "|".join(titles), "prop": "imageinfo",
            "iiprop": "url|size|extmetadata", "iiurlwidth": 1600, "format": "json",
        }).get("query", {}).get("pages", {}).values()
        candidates = []
        for page in pages:
            for info in page.get("imageinfo", []):
                metadata = info.get("extmetadata", {})
                relevance_text = json.dumps(
                    {"title": page.get("title", ""), "metadata": metadata}, ensure_ascii=False,
                )
                if wikimedia_blocked(relevance_text):
                    continue
                license_name = metadata.get("LicenseShortName", {}).get("value", "")
                if not license_allowed(license_name):
                    continue
                if info.get("width", 0) >= 960 and info.get("height", 0) > 0 and info["width"] >= info["height"]:
                    candidates.append((info, page.get("title", "COMMONS"), license_name))
        if not candidates:
            return None
        info, title, license_name = max(candidates, key=lambda item: item[0].get("width", 0))
        url = info.get("thumburl") or info.get("url")
        raw, content_type = request_bytes(url)
        if len(raw) < 4096:
            return None
        extension = image_extension(content_type, url)
        destination = MEDIA_DIR / f"scene_{index:02d}{extension}"
        destination.write_bytes(raw)
        clean_title = title.removeprefix("File:")[:86]
        return {
            "media": f"media/{destination.name}", "media_type": "photo",
            "media_source": f"WIKIMEDIA COMMONS / {license_name.upper()} / {clean_title}",
            "asset_id": f"wikimedia_{clean_title}",
        }
    except Exception as exc:
        log(f"Wikimedia '{query}' unavailable: {exc}")
        return None


def pexels_asset(query, index, want_video):
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return None
    try:
        headers = {"Authorization": key}
        if want_video:
            data = request_json("https://api.pexels.com/videos/search", {
                "query": query, "per_page": 8, "orientation": "landscape", "size": "medium",
            }, headers)
            videos = data.get("videos", [])
            files = [file for video in videos for file in video.get("video_files", []) if file.get("link")]
            if not files:
                return None
            chosen = max(files, key=lambda file: file.get("width", 0))
            url = chosen["link"]
            raw, _ = request_bytes(url, timeout=180)
            destination = MEDIA_DIR / f"scene_{index:02d}.mp4"
            destination.write_bytes(raw)
            poster = write_poster(destination, MEDIA_DIR / f"scene_{index:02d}_poster.jpg")
            asset = {"media": f"media/{destination.name}", "media_type": "video", "media_source": "PEXELS VIDEO",
                     "asset_id": f"pexels_video_{chosen.get('id','')}"}
            if poster:
                asset["poster"] = f"media/{poster.name}"
            return asset
        data = request_json("https://api.pexels.com/v1/search", {
            "query": query, "per_page": 8, "orientation": "landscape", "size": "large",
        }, headers)
        photos = data.get("photos", [])
        if not photos:
            return None
        photo = photos[0]
        url = photo.get("src", {}).get("large2x") or photo.get("src", {}).get("original")
        raw, content_type = request_bytes(url)
        destination = MEDIA_DIR / f"scene_{index:02d}{image_extension(content_type, url)}"
        destination.write_bytes(raw)
        return {"media": f"media/{destination.name}", "media_type": "photo",
                "media_source": f"PEXELS / {photo.get('photographer', 'CONTRIBUTOR')}",
                "asset_id": f"pexels_{photo.get('id','')}"}
    except Exception as exc:
        log(f"Pexels '{query}' unavailable: {exc}")
        return None


def pixabay_asset(query, index, want_video):
    key = os.environ.get("PIXABAY_API_KEY", "")
    if not key:
        return None
    # Strip accidental quotes / whitespace so a copied .env value is usable.
    key = key.strip().strip('"').strip("'")
    if not key:
        return None
    try:
        if want_video:
            data = request_json("https://pixabay.com/api/videos/", {
                "key": key, "q": query, "per_page": 8, "safesearch": "true",
            })
            hits = data.get("hits", [])
            if not hits:
                return None
            videos = hits[0].get("videos", {})
            chosen = videos.get("large") or videos.get("medium") or videos.get("small")
            if not chosen or not chosen.get("url"):
                return None
            raw, _ = request_bytes(chosen["url"], timeout=180)
            destination = MEDIA_DIR / f"scene_{index:02d}.mp4"
            destination.write_bytes(raw)
            poster = write_poster(destination, MEDIA_DIR / f"scene_{index:02d}_poster.jpg")
            asset = {"media": f"media/{destination.name}", "media_type": "video", "media_source": "PIXABAY VIDEO",
                     "asset_id": f"pixabay_video_{chosen.get('id','')}"}
            if poster:
                asset["poster"] = f"media/{poster.name}"
            return asset
        data = request_json("https://pixabay.com/api/", {
            "key": key, "q": query, "per_page": 8, "image_type": "photo",
            "orientation": "horizontal", "safesearch": "true",
        })
        hits = data.get("hits", [])
        if not hits:
            return None
        hit = hits[0]
        url = hit.get("largeImageURL") or hit.get("webformatURL")
        raw, content_type = request_bytes(url)
        destination = MEDIA_DIR / f"scene_{index:02d}{image_extension(content_type, url)}"
        destination.write_bytes(raw)
        return {"media": f"media/{destination.name}", "media_type": "photo",
                "media_source": f"PIXABAY / {hit.get('user', 'CONTRIBUTOR')}",
                "asset_id": f"pixabay_{hit.get('id','')}"}
    except Exception as exc:
        log(f"Pixabay '{query}' unavailable: {exc}")
        return None


def wikimedia_video_asset(query, index):
    """Zero-key Wikimedia Commons video search (filetype:video) for .webm/.mp4 clips."""
    try:
        results = request_json(WIKIMEDIA_API, {
            "action": "query", "list": "search", "srsearch": f"{query} filetype:video",
            "srnamespace": 6, "srlimit": 8, "format": "json",
        }).get("query", {}).get("search", [])
        titles = [
            result["title"] for result in results
            if result.get("title") and not wikimedia_blocked(json.dumps(result, ensure_ascii=False))
        ]
        if not titles:
            return None
        pages = request_json(WIKIMEDIA_API, {
            "action": "query", "titles": "|".join(titles), "prop": "imageinfo",
            "iiprop": "url|size|extmetadata", "iiurlwidth": 1600, "format": "json",
        }).get("query", {}).get("pages", {}).values()
        candidates = []
        for page in pages:
            for info in page.get("imageinfo", []):
                url = (info.get("thumburl") or info.get("url") or "").lower()
                if not url.endswith((".webm", ".mp4", ".ogg", ".ogv")):
                    continue
                metadata = info.get("extmetadata", {})
                license_name = metadata.get("LicenseShortName", {}).get("value", "")
                if not license_allowed(license_name):
                    continue
                if info.get("width", 0) >= 640 and info.get("height", 0) > 0:
                    candidates.append((info, page.get("title", "COMMONS"), license_name))
        if not candidates:
            return None
        info, title, license_name = max(candidates, key=lambda item: item[0].get("width", 0))
        url = info.get("thumburl") or info.get("url")
        raw, _ = request_bytes(url, timeout=180)
        if len(raw) < 4096:
            return None
        ext = ".webm" if url.lower().endswith(".webm") else ".mp4"
        destination = MEDIA_DIR / f"scene_{index:02d}{ext}"
        destination.write_bytes(raw)
        clean_title = title.removeprefix("File:")[:86]
        return {
            "media": f"media/{destination.name}", "media_type": "video",
            "media_source": f"WIKIMEDIA COMMONS VIDEO / {license_name.upper()} / {clean_title}",
            "asset_id": f"wikimedia_video_{clean_title}",
        }
    except Exception as exc:
        log(f"Wikimedia video '{query}' unavailable: {exc}")
        return None


def archive_org_video_asset(query, index):
    """Zero-key Archive.org .mp4 fallback for generic video scenes."""
    try:
        params = {
            "q": f"{query} AND (mediatype:movies) AND (format:MPEG4)",
            "fl[]": ["identifier", "title"],
            "rows": "5", "output": "json",
        }
        data = request_json("https://archive.org/advancedsearch.php", params)
        docs = data.get("response", {}).get("docs", [])
        if not docs:
            return None
        ident = docs[0].get("identifier") if isinstance(docs[0], dict) else docs[0]
        if not ident:
            return None
        meta = request_json(f"https://archive.org/metadata/{ident}")
        files = meta.get("files", [])
        mp4 = None
        for f in files:
            name = f.get("name", "")
            if name.lower().endswith(".mp4") and f.get("format") == "MPEG4":
                mp4 = f
                break
        if not mp4:
            return None
        url = mp4.get("url") or mp4.get("src")
        if not url:
            return None
        if not url.startswith("http"):
            url = f"https://archive.org/download/{ident}/{url}"
        raw, _ = request_bytes(url, timeout=180)
        if len(raw) < 4096:
            return None
        destination = MEDIA_DIR / f"scene_{index:02d}.mp4"
        destination.write_bytes(raw)
        title = meta.get("metadata", {}).get("title", ident)
        return {
            "media": f"media/{destination.name}", "media_type": "video",
            "media_source": f"ARCHIVE.ORG / {title}",
            "asset_id": f"archiveorg_{ident}",
        }
    except Exception as exc:
        log(f"Archive.org '{query}' unavailable: {exc}")
        return None


def fetch_gomotion_media(scenes):
    """Fetch relevant licensed media with deterministic scoring + query fallback.

    Never substitutes wireframe placeholders. Enforces strict license whitelist
    (Public domain / CC0 / CC-BY-3.0 / CC-BY-4.0), rejects NC/watermarked
    stock domains, scores candidates deterministically (landscape preference,
    keyword overlap, off-topic rejection, duplicate avoidance), and retries
    with cleaner/broader topic + location keywords before falling back to
    Wikimedia Commons or local project/assets/.
    """
    if not scenes:
        raise RuntimeError("No scenes supplied to GoMotion media fetch")
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    previous_media_id = None  # asset identifier of the previous scene (avoid repeats)
    for index, scene in enumerate(scenes, 1):
        if scene.get("component") in FULLSCREEN_GRAPHICS or scene.get("media_type") == "graphic":
            scene["media"] = ""
            scene["media_type"] = "graphic"
            scene["media_source"] = "ORIGINAL VECTOR / STUDIO"
            continue

        requested_video = scene.get("media_kind") == "video" or scene.get("media_type") in ("video", "broll")
        prefer_video = requested_video or any(term in short_query(scene).lower() for term in MOVING_VIDEO_TERMS)

        asset = fetch_media_for_scene(scene, index, want_video=prefer_video,
                                      previous_media_id=previous_media_id)

        if not asset:
            raise RuntimeError(
                f"No licensed relevant media for scene {scene.get('id', index)} "
                f"('{short_query(scene)}'); procedural fallbacks are disabled"
            )
        scene.update(asset)
        scene["media_query"] = short_query(scene)
        if asset.get("media_type") == "video":
            scene["media_kind"] = "video"
        previous_media_id = asset.get("asset_id") or asset.get("media")  # track to avoid exact clip repeats
        log(f"Scene {index}: {asset['media_type']} / {scene['media_query']} / {asset['media_source']}")
        time.sleep(0.35)

    # Transcode downloaded WebM/Ogg/MOV to H.264 30fps MP4 for Remotion.
    for index, scene in enumerate(scenes, 1):
        media = scene.get("media", "")
        if not media or scene.get("media_type") != "video":
            continue
        src = MEDIA_DIR / media.replace("media/", "")
        if not src.exists():
            continue
        if src.suffix.lower() in (".webm", ".ogg", ".mov"):
            mp4 = src.with_suffix(".mp4")
            if not transcode_video(src, mp4):
                raise RuntimeError(f"Could not transcode {src.name} to H.264 MP4")
            scene["media"] = f"media/{mp4.name}"
            scene["media_source"] = scene.get("media_source", "") + " (H.264 30fps)"
            try:
                src.unlink()
            except OSError:
                pass
            log(f"Transcoded {src.name} -> {mp4.name}")


def apply_editorial_rules(manifest, scenes):
    """Apply metadata only; never inject maps, placeholders, or recycled narration."""
    expanded = list(scenes)
    for index, scene in enumerate(expanded):
        scene.setdefault("transition", TRANSITIONS[index % len(TRANSITIONS)])
        scene.setdefault("bottom_caption", False)
    return expanded

def report_editorial_metrics(scenes):
    total = max(1, len(scenes))
    graphics = sum(scene.get("component") in FULLSCREEN_GRAPHICS or scene.get("media_type") == "graphic" for scene in scenes)
    map_frames = sum(scene.get("durationInFrames", 0) for scene in scenes if scene.get("component") == "SilhouetteTerritoryMap")
    total_frames = max(1, sum(scene.get("durationInFrames", 0) for scene in scenes))
    log(f"Media mix: {100 * (total - graphics) / total:.1f}% real-media scenes / {100 * graphics / total:.1f}% graphics (target 75/25)")
    log(f"Map time: {100 * map_frames / total_frames:.1f}% (target ~15%); cut cadence is narration-synced with a 4–6s target")


def write_sfx_track(scenes, duration, destination, fps=30):
    sample_rate = 24000
    samples = bytearray(int(math.ceil(duration * sample_rate)) * 2)
    randomizer = random.Random(42)
    for scene in scenes[1:]:
        start = scene.get("startFrame", 0) / fps
        length = int(sample_rate * 0.24)
        offset = int(start * sample_rate)
        for index in range(length):
            position = (offset + index) * 2
            if position + 1 >= len(samples):
                break
            progress = index / length
            envelope = (1 - progress) ** 2
            noise = randomizer.uniform(-1, 1) * 0.55
            tick = math.sin(2 * math.pi * (1200 + 900 * progress) * index / sample_rate) * 0.35
            struct.pack_into("<h", samples, position, int(15000 * envelope * (noise + tick)))
    with wave.open(str(destination), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(sample_rate)
        output.writeframes(samples)


def mix_soundtrack(narration, scenes, total_frames, fps=30):
    duration = max(0.5, total_frames / fps)
    ambient = ASSETS / "dark_ambient.wav"
    sfx = ASSETS / "transition_sfx.wav"
    mixed = ASSETS / "full_mix.mp3"
    try:
        subprocess.run([
            "ffmpeg", "-y", "-f", "lavfi", "-i", f"sine=frequency=55:sample_rate=24000:duration={duration}",
            "-f", "lavfi", "-i", f"sine=frequency=82.41:sample_rate=24000:duration={duration}",
            "-f", "lavfi", "-i", f"anoisesrc=color=pink:amplitude=0.12:sample_rate=24000:duration={duration}",
            "-filter_complex", "[0:a]volume=0.35[a];[1:a]volume=0.16[b];[2:a]lowpass=f=180,volume=0.25[n];[a][b][n]amix=inputs=3:normalize=0",
            "-t", str(duration), str(ambient), "-hide_banner", "-loglevel", "error",
        ], check=True, capture_output=True)
        write_sfx_track(scenes, duration, sfx, fps)
        subprocess.run([
            "ffmpeg", "-y", "-i", str(narration), "-i", str(ambient), "-i", str(sfx),
            "-filter_complex", "[0:a]volume=1[n];[1:a]volume=-24dB[bed];[2:a]volume=-18dB[sfx];[n][bed][sfx]amix=inputs=3:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95",
            "-c:a", "libmp3lame", "-q:a", "4", str(mixed), "-hide_banner", "-loglevel", "error",
        ], check=True, capture_output=True)
        log("Mixed narration + -24 dB dark ambient + -18 dB transition whoosh/tick")
        return mixed
    except Exception as exc:
        log(f"Sound-design mix failed ({exc}); using narration only")
        return narration
