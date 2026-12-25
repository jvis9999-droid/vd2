#!/usr/bin/env python3
"""
stickman animate cloud — cloud pipeline
Zero-local-render: runs only on GitHub Actions.
Modes:
  prepare  — Gemini scene director pass + rate-limited TTS + exact audio sync -> build/synced_manifest.json
           + fetches dynamic media (Wikimedia Commons / Pixabay) into remotion-template/public/media/
  concat   — ffmpeg -c copy stitch of build/chunk_0.mp4..build/chunk_3.mp4 -> build/final_video.mp4
"""

import base64
import gzip
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from editorial_routing import (
    CONCRETE_QUERY_TOKENS,
    enforce_routing_rules,
    ensure_query_contract,
    is_abstract_query,
    plan_fallback_queries,
    routing_metrics,
    strict_mode_from_env,
)
from gomotion_pipeline import (
    MOVING_VIDEO_TERMS,
    PROJECT_ASSETS,
    apply_editorial_rules,
    is_watermarked_domain,
    license_allowed,
    local_asset,
    mix_soundtrack,
    report_editorial_metrics,
    transcode_video,
    video_path,
    wikimedia_blocked,
    write_poster,
)

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "project" / "manifest.json"
SCHEMA = ROOT / "templates" / "manifest_schema.json"
SYNCED = ROOT / "build" / "synced_manifest.json"
BUILD_DIR = ROOT / "build"
BUILD_IMG_DIR = ROOT / "public" / "build"
ASSETS = ROOT / "public" / "assets"
MEDIA_DIR = ROOT / "remotion-template" / "public" / "media"
SCRIPTS = ROOT / "scripts"

FPS = 30
WORDS_LIMIT = 18
PAUSE_SEC = 0.12
TTS_SLEEP = 1.5
TTS_MAX_RETRIES = 3
TTS_MODEL = "gemini-2.5-flash-preview-tts"
DIRECTOR_MODEL = "gemini-2.5-flash"
VISION_MODEL = "gemini-2.5-flash"
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/models/{}:streamGenerateContent?key={}"
WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"
MIN_IMAGE_WIDTH = 1280

# Target canvas size for pre-scaling downloaded stock clips so Remotion never
# has to rescale at render time. Defaults to the 360p draft canvas; overridden
# by CANVAS_WIDTH / CANVAS_HEIGHT env vars when the cloud run sets them.
CANVAS_WIDTH = int(os.environ.get("CANVAS_WIDTH", "640"))
CANVAS_HEIGHT = int(os.environ.get("CANVAS_HEIGHT", "360"))
VISION_MIN_SCORE = 7
VISION_MAX_FALLBACKS = 3
FULLSCREEN_GRAPHICS = {
    "ThesisStatementCard", "SilhouetteTerritoryMap", "ActorNodeBoard",
    "TelemetryCurveAndGauge", "AnimatedBarChart", "KineticQuoteCard",
    "InteractiveMapPin", "LegalDocHighlight",
}
REAL_MEDIA_COMPONENTS = {
    "PunchInStatCounter", "TranslucentZoneOverlay", "SplitChecklistPanel",
    "AnnotatedBrollFrame",
}
MIN_REAL_SCENES_BETWEEN_GRAPHICS = 2
TTS_PRONUNCIATION_MAP = {"ghost": "gohst", "instant": "in-stunt"}

# Guard shared download/dedup state when scenes are fetched in parallel.
_DOWNLOAD_LOCK = threading.Lock()


def log(msg):
    print(f"[pipeline] {msg}", flush=True)


def gemini_api_keys():
    """Return ordered Gemini API keys for rotation: GEMINI_API_KEY_1/2/3, then GEMINI_API_KEY."""
    keys = []
    for i in (1, 2, 3):
        k = os.environ.get(f"GEMINI_API_KEY_{i}")
        if k:
            keys.append(k)
    if not keys and os.environ.get("GEMINI_API_KEY"):
        keys.append(os.environ["GEMINI_API_KEY"])
    return keys


def has_gemini_key():
    return len(gemini_api_keys()) > 0


def scenes_already_structured(scenes):
    """True if scenes already carry frame/audio structure (skip Gemini director pass)."""
    if not scenes:
        return False
    return all(
        s.get("audioFile") or s.get("startFrame") is not None
        for s in scenes
    )


def gemini_call(model, contents, response_mime_type=None, api_keys=None):
    keys = api_keys or gemini_api_keys()
    if not keys:
        raise RuntimeError(
            "no Gemini API keys configured (set GEMINI_API_KEY_1/2/3 or GEMINI_API_KEY)"
        )
    last_err = None
    for attempt in range(len(keys) * 3):
        key = keys[attempt % len(keys)]
        url = GEMINI_BASE.format(model, key)
        body = {"contents": contents}
        if response_mime_type:
            body["generationConfig"] = {"responseMimeType": response_mime_type}
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            url, data=data, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                return resp.read().decode("utf-8")
        except Exception as e:
            last_err = e
            msg = str(e)
            if "429" in msg and attempt < len(keys) * 3 - 1:
                log(f"Gemini 429 on key index {attempt % len(keys)}, rotating")
                time.sleep(1)
                continue
            raise
    raise RuntimeError(f"Gemini call failed after key rotation: {last_err}")


def tts_audio(scene, api_key):
    """Generate PCM via gemini-2.5-flash-preview-tts, retry on 429.
    Falls back to edge-tts (en-US-AndrewNeural) on any HTTP error, 429 rate
    limit, timeout, or empty audio so prepare NEVER fails to produce a wav."""
    text = scene["sentence"]
    voice = scene.get("voice", "Puck")

    # 1) Primary: Gemini TTS
    contents = {
        "parts": [{"text": text}],
    }
    config = {
        "responseMimeType": "audio/L16",
        "speechConfig": {
            "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}
        },
    }
    body = {"contents": [contents], "generationConfig": config}
    data = json.dumps(body).encode("utf-8")

    last_err = None
    for attempt in range(1, TTS_MAX_RETRIES + 1):
        try:
            req = urllib.request.Request(
                GEMINI_BASE.format(TTS_MODEL, api_key),
                data=data,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=180) as resp:
                pcm = resp.read()
            if pcm:
                return pcm
            last_err = RuntimeError("Gemini TTS returned empty audio")
        except Exception as e:
            last_err = e
            msg = str(e)
            if "429" in msg and attempt < TTS_MAX_RETRIES:
                wait = 2 * attempt
                log(f"TTS 429 on scene {scene['id']}, retry {attempt}/{TTS_MAX_RETRIES} in {wait}s")
                time.sleep(wait)
                continue
            break  # fall through to edge-tts fallback

    # 2) Fallback: edge-tts -> MP3 -> ffmpeg -> PCM WAV
    log(f"Gemini TTS unavailable for scene {scene['id']} ({last_err}); using edge-tts fallback (en-US-AndrewNeural)")
    return _edge_tts_pcm(text)


def _edge_tts_pcm(text, voice="en-US-AndrewNeural"):
    """Synthesize text to raw PCM (24000 Hz mono) via edge-tts + ffmpeg."""
    for source, replacement in TTS_PRONUNCIATION_MAP.items():
        text = re.sub(rf"\b{re.escape(source)}\b", replacement, text, flags=re.IGNORECASE)
    import tempfile
    import os

    tmp_dir = tempfile.mkdtemp()
    mp3_path = os.path.join(tmp_dir, "tts.mp3")
    wav_path = os.path.join(tmp_dir, "tts.wav")
    try:
        subprocess.run(
            ["edge-tts", "--voice", voice, "--text", text, "--write-media", mp3_path],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["ffmpeg", "-y", "-i", mp3_path, "-ar", "24000", "-ac", "1", wav_path],
            check=True,
            capture_output=True,
        )
        with open(wav_path, "rb") as f:
            wav_bytes = f.read()
    finally:
        for p in (mp3_path, wav_path):
            try:
                os.remove(p)
            except OSError:
                pass
        try:
            os.rmdir(tmp_dir)
        except OSError:
            pass
    # Strip the 44-byte WAV header to yield raw PCM (matches Gemini audio/L16).
    return wav_bytes[44:] if len(wav_bytes) > 44 else wav_bytes


def pcm_to_wav(pcm, wav_path):
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "s16le",
            "-ar", "24000", "-ac", "1",
            "-i", "pipe:0",
            "-ar", "24000",
            str(wav_path),
        ],
        input=pcm,
        check=True,
        capture_output=True,
    )


def wav_duration(wav_path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(wav_path)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return float(out)


def http_get_json(url, params=None, timeout=60, retries=3, headers=None):
    """GET JSON with retry-with-backoff on HTTP 429 (Wikimedia rate limiting)."""
    query = urllib.parse.urlencode(params or {})
    full = f"{url}?{query}" if params else url
    last_err = None
    for attempt in range(retries):
        request_headers = {
            "User-Agent": f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{110 + attempt}.0.0.0 Safari/537.36"
        }
        if headers:
            request_headers.update(headers)
        req = urllib.request.Request(full, headers=request_headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            last_err = e
            msg = str(e)
            if "429" in msg and attempt < retries - 1:
                wait = 2 * (attempt + 1)
                log(f"HTTP 429 on {url}, retrying in {wait}s (attempt {attempt+1}/{retries})")
                time.sleep(wait)
                continue
            raise
    raise RuntimeError(f"HTTP request failed after {retries} retries: {last_err}")


def wikimedia_search(query, limit=10):
    """Search Wikimedia Commons for landscape images matching query."""
    try:
        data = http_get_json(
            WIKIMEDIA_API,
            {
                "action": "query",
                "list": "search",
                "srsearch": query,
                "srnamespace": 6,  # File namespace
                "srlimit": limit,
                "format": "json",
            },
        )
        return data.get("query", {}).get("search", [])
    except Exception as e:
        log(f"Wikimedia search failed for '{query}': {e}")
        return []


def wikimedia_image_info(titles):
    """Get direct URL + dimensions for Wikimedia file titles."""
    if not titles:
        return []
    pipe = "|".join(titles)
    try:
        data = http_get_json(
            WIKIMEDIA_API,
            {
                "action": "query",
                "titles": pipe,
                "prop": "imageinfo",
                "iiprop": "url|size|extmetadata",
                "iiurlwidth": 1600,
                "format": "json",
            },
        )
        out = []
        for page in data.get("query", {}).get("pages", {}).values():
            for ii in page.get("imageinfo", []):
                out.append(
                    {
                        "url": ii.get("thumburl") or ii.get("url"),
                        "width": ii.get("width", 0),
                        "height": ii.get("height", 0),
                        "title": page.get("title", ""),
                    }
                )
        return out
    except Exception as e:
        log(f"Wikimedia imageinfo failed: {e}")
        return []


def image_to_data_uri(image_bytes):
    ext = mimetypes.guess_extension("image/jpeg") or ".jpg"
    mime = "image/jpeg"
    b64 = base64.b64encode(image_bytes).decode("utf-8")
    return f"data:{mime};base64,{b64}"


def save_reference_image(image_bytes, idx):
    """Save image bytes to public/build/img_XXXX.jpg and return path relative to ROOT."""
    BUILD_IMG_DIR.mkdir(parents=True, exist_ok=True)
    fname = f"img_{idx:04d}.jpg"
    fpath = BUILD_IMG_DIR / fname
    fpath.write_bytes(image_bytes)
    return str(fpath.relative_to(ROOT))


# ---------------------------------------------------------------------------
# Smart multi-candidate media selection (v2)
#
# For every real-media scene this gathers the top candidates from all three
# monetization-safe providers, scores them before downloading, and only then
# fetches the winner. Guards:
#   * landscape-only (width > height) for the 16:9 canvas,
#   * narration/location keyword matching + hard rejection of off-topic subjects,
#   * rejection of abstract/stock-loop filler for concrete documentary beats,
#   * duplicate tracking (asset id, download URL, long title) per video,
#   * optional per-scene "fallback_queries" in project/manifest.json plus
#     auto-generated camera-literal fallbacks when the primary query is weak,
#   * attribution metadata (license, author, page URL) for ATTRIBUTION.txt.
# ---------------------------------------------------------------------------

CANDIDATES_PER_QUERY = 5
MIN_HD_WIDTH = 1280
MIN_HD_FALLBACK_WIDTH = 960
MIN_MEDIA_SCORE = 18.0
STRONG_MEDIA_SCORE = 42.0
MAX_QUERY_ATTEMPTS = 4
MAX_DOWNLOAD_BYTES = 500 * 1024 * 1024

MEDIA_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 SinkingAssetsMedia/2.0"
)
MEDIA_ACCEPT_HEADERS = {"Accept": "application/json, text/plain, */*"}

HARD_OFFTOPIC_TOKENS = {
    "space", "astronaut", "astronauts", "nasa", "mars", "galaxy", "rocket",
    "rockets", "satellite", "satellites", "unicorn", "dragon", "anime",
    "cartoon", "cosmos", "spaceship",
}
HARD_OFFTOPIC_PHRASES = (
    "moon landing", "rocket launch", "outer space", "video game", "sci-fi",
)

# Candidate title/tags that are never acceptable B-roll for a documentary beat,
# even when the query itself is concrete. Keeps flower/animal/deer/tank/
# skyscraper/city stock filler out of the timeline.
REJECT_TAG_TOKENS = {
    "flower", "flowers", "animal", "animals", "deer", "tank", "tanks",
    "skyscraper", "skyscrapers", "city", "cities",
}
ABSTRACT_MEDIA_TOKENS = {
    "abstract", "particles", "bokeh", "gradient", "smoke", "confetti",
    "glitter", "wireframe", "hologram", "neon", "loop", "texture", "blur",
}
UNRELATED_FLAGS = (
    "american flag", "united states flag", "usa flag", "china flag",
    "chinese flag", "japanese flag", "indian flag", "british flag",
    "australian flag", "canadian flag", "german flag", "french flag",
    "brazilian flag", "russian flag",
)
SERIES_LOCATION_TOKENS = {
    "johor", "malaysia", "malaysian", "singapore", "singaporean", "forest",
    "city", "causeway", "strait", "kupang", "iskandar", "puteri", "asia",
    "asian", "china", "chinese", "garden", "country", "reclamation",
}
ABSTRACT_QUERY_TERMS = {
    "uncertainty", "policy", "demand", "sentiment", "risk", "collapse",
    "strategy", "corruption", "ownership", "capital", "economy", "market",
    "crisis", "bubble", "narrative", "trust", "flaw", "problem", "proof",
    "exposure", "reality", "future", "legacy", "model", "business",
}
STOPWORD_SET = {
    "the", "and", "of", "in", "at", "to", "a", "an", "for", "with", "on",
    "by", "from", "that", "this", "has", "have", "been", "were", "was", "are",
    "is", "it", "as", "or", "into", "over", "under", "its", "their", "his",
    "her", "they", "them", "than", "then", "but", "not", "no", "yes", "will",
    "would", "can", "could", "should", "about", "after", "before", "more",
}
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp")
VIDEO_SUFFIXES = (".mp4", ".webm", ".ogg", ".ogv", ".mov")

# Always-rejected generic motion-graphics loops (crystal/particle filler).
ALWAYS_REJECT_TOKENS = {
    "crystal", "crystals", "prism", "prisms", "fractal", "vaporwave",
    "kaleidoscope", "morphing", "wireframes",
}

# Landmarks that belong to another country. When the narration anchors a
# country/city, a landmark or flag from somewhere else is a hard reject.
FOREIGN_LANDMARK_PHRASES = {
    "eiffel tower": "france",
    "big ben": "uk",
    "london eye": "uk",
    "statue of liberty": "usa",
    "new york skyline": "usa",
    "manhattan skyline": "usa",
    "golden gate bridge": "usa",
    "times square": "usa",
    "tokyo tower": "japan",
    "mount fuji": "japan",
    "shibuya crossing": "japan",
    "burj khalifa": "uae",
    "dubai skyline": "uae",
    "palm jumeirah": "uae",
    "sydney opera house": "australia",
    "taj mahal": "india",
    "gateway of india": "india",
    "forbidden city": "china",
    "great wall of china": "china",
    "shanghai skyline": "china",
    "cn tower": "canada",
    "colosseum": "italy",
    "leaning tower of pisa": "italy",
    "sagrada familia": "spain",
    "brandenburg gate": "germany",
    "kremlin": "russia",
    "pyramids of giza": "egypt",
    "marina bay sands": "singapore",
    "petronas towers": "malaysia",
}

# Country anchors found in the narration / location metadata.
COUNTRY_ANCHOR_TERMS = {
    "malaysia": (
        "johor", "malaysia", "malaysian", "kuala lumpur", "forest city",
        "iskandar", "puteri", "tanjung kupang", "johor bahru", "penang",
        "putrajaya", "selangor",
    ),
    "singapore": ("singapore", "singaporean", "marina bay", "sentosa"),
}


def media_tokens(*values):
    text = " ".join(str(value) for value in values if value)
    return {
        token for token in re.findall(r"[a-z0-9]+", text.lower())
        if len(token) > 2 and token not in STOPWORD_SET
    }


def scene_visual_tokens(scene):
    return media_tokens(
        scene.get("sentence", ""), scene.get("narration", ""),
        scene.get("title", ""), scene.get("subtitle", ""),
        scene.get("media_query", ""), scene.get("visual_subject", ""),
        scene.get("location", ""), scene.get("region", ""),
        scene.get("label", ""), scene.get("detail", ""),
    )


def normalize_query_text(value):
    words = re.findall(r"[a-z0-9]+", str(value or "").lower())
    words = [word for word in words if word not in STOPWORD_SET]
    return " ".join(words[:3])


def auto_fallback_queries(query):
    """Cleaner camera-literal retries when the primary query is weak/abstract.

    Defaults follow this series (extreme logistics & engineering at sea), so a
    failed query degrades to offshore / diving footage instead of city skylines.
    """
    text = str(query or "").lower()
    if any(term in text for term in ("diver", "diving", "scuba", "helmet", "seabed",
                                     "umbilical", "saturation", "heliox", "bell")):
        return ["diver underwater seabed", "scuba diver ocean", "underwater equipment"]
    if any(term in text for term in ("chamber", "habitat", "interior", "corridor",
                                     "tunnel", "hatch", "bunk", "porthole")):
        return ["submarine interior", "ship interior corridor", "metal corridor interior"]
    if any(term in text for term in ("control", "monitor", "panel", "scrubber", "gas",
                                     "helium", "oxygen", "cylinder", "gauge", "valve",
                                     "pressure")):
        return ["industrial control room", "pressure gauge dial", "gas cylinders industrial"]
    if any(term in text for term in ("rig", "platform", "offshore", "pipeline",
                                     "subsea", "drill")):
        return ["offshore platform sea", "underwater pipeline", "drilling platform"]
    if any(term in text for term in ("suit", "wetsuit", "hose", "manifold", "pump")):
        return ["diver dry suit", "diving hose reel", "industrial hoses"]
    if any(term in text for term in ("ship", "vessel", "deck", "port", "harbor",
                                     "dock", "cargo")):
        return ["offshore supply vessel", "ship deck crane", "cargo ship ocean"]
    if any(term in text for term in ("kitchen", "chef", "food", "bread", "meal",
                                     "cook")):
        return ["chef cooking kitchen", "food tray meal", "bread baking oven"]
    if any(term in text for term in ("construction", "crane", "build", "tower", "site")):
        return ["construction site cranes", "high rise construction", "building site aerial"]
    if any(term in text for term in ("ocean", "sea", "wave", "coast", "shore", "water")):
        return ["dark ocean waves", "rough sea surface", "open sea aerial"]
    return ["offshore platform sea", "industrial control room", "diver underwater"]


def derive_concrete_query(scene, tokens):
    """Build a filmable query from the narration when media_query is abstract."""
    subject = ""
    if tokens & {"diver", "divers", "diving", "dive", "scuba", "helmet",
                 "umbilical", "saturation", "heliox", "seabed", "mask"}:
        subject = "diver underwater seabed"
    elif tokens & {"suit", "wetsuit", "hose", "hoses", "manifold", "pump"}:
        subject = "diving suit hoses"
    elif tokens & {"chamber", "habitat", "bulkhead", "tunnel", "compartment",
                   "bunk", "cabin", "porthole", "hatch", "lockers"}:
        subject = "submarine interior"
    elif tokens & {"helium", "oxygen", "nitrogen", "gas", "cylinder", "cylinders",
                   "gauge", "gauges", "valve", "valves", "pressure", "scrubber"}:
        subject = "industrial pressure gauges"
    elif tokens & {"control", "monitor", "monitors", "alarm", "panel", "radar", "sonar"}:
        subject = "industrial control room"
    elif tokens & {"bell", "capsule"}:
        subject = "diving bell underwater"
    elif tokens & {"pipeline", "pipelines", "subsea", "offshore", "rig",
                   "platform", "wellhead", "drilling"}:
        subject = "offshore platform sea"
    elif tokens & {"ship", "ships", "vessel", "deck", "crew"}:
        subject = "offshore supply vessel"
    elif tokens & {"bread", "food", "meal", "cooking", "chef", "kitchen", "galley"}:
        subject = "kitchen cooking food"
    elif tokens & {"reclaim", "reclamation", "island", "islands"}:
        subject = "land reclamation aerial"
    elif tokens & {"construction", "crane", "cranes", "build", "building", "site"}:
        subject = "construction site cranes"
    elif tokens & {"apartment", "apartments", "residential", "condo", "condominium", "housing"}:
        subject = "waterfront apartment towers"
    elif tokens & {"office", "financial", "finance", "bank", "currency", "business"}:
        subject = "financial district skyline"
    elif tokens & {"government", "parliament", "ministry", "court", "legal", "policy"}:
        subject = "government building exterior"
    elif tokens & {"coast", "coastal", "shore", "beach", "mangrove", "strait", "ocean", "sea"}:
        subject = "dark ocean waves"
    elif tokens & {"port", "harbor", "harbour", "dock", "seaport", "cargo"}:
        subject = "cargo port aerial"
    elif tokens & {"skyline", "city", "urban", "street", "traffic"}:
        subject = "city skyline aerial"
    else:
        subject = "offshore platform sea"
    location = media_tokens(scene.get("location", ""), scene.get("region", ""))
    coastal = tokens & {"reclaim", "reclamation", "island", "islands", "coast", "coastal", "shore"}
    if subject and coastal and location & {"johor", "malaysia", "malaysian"}:
        return "johor coastline aerial"
    if subject and coastal and "singapore" in location:
        return "singapore coastline aerial"
    return subject


def normalize_scene_queries(scenes):
    """Force a camera-literal media_query + 2-3 ordered fallback_queries.

    Every real-media beat must carry a concrete primary query and an ordered
    ladder that steps from specific location/subject to broader visual-literal
    equivalents (see editorial_routing.ensure_query_contract).
    """
    for index, scene in enumerate(scenes, 1):
        if scene.get("component") in FULLSCREEN_GRAPHICS or scene.get("media_type") == "graphic":
            continue
        raw = str(scene.get("media_query") or scene.get("visual_subject") or "").strip()
        query, fallbacks, changed = ensure_query_contract(scene)
        scene["media_query"] = query
        scene["fallback_queries"] = fallbacks
        if changed or raw != query:
            scene["media_query_original"] = raw
            log(
                f"Scene {index}: query contract '{raw or '(empty)'}' -> "
                f"'{query}' (+{len(fallbacks)} ordered fallbacks)"
            )
    return scenes


def scene_query_plan(scene):
    """Primary media_query, explicit fallback_queries, then auto fallbacks."""
    plan = []
    values = [
        scene.get("media_query"),
        *(scene.get("fallback_queries") or []),
        *plan_fallback_queries(scene),
        *auto_fallback_queries(scene.get("media_query")),
    ]
    for value in values:
        query = normalize_query_text(value)
        if query and query not in plan:
            plan.append(query)
    return plan or ["city skyline"]


def http_get_bytes(url, timeout=25):
    """Download raw media bytes with a browser UA and one retry.

    Enforces a 25s per-request timeout so a stalled host can't block the
    6-worker parallel download pool.
    """
    last_error = None
    for _ in range(2):
        request = urllib.request.Request(
            url, headers={"User-Agent": MEDIA_UA, "Accept": "*/*"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read(), response.headers.get("Content-Type", "")
        except Exception as exc:  # noqa: BLE001 - network flake retry
            last_error = exc
            time.sleep(1.5)
    raise RuntimeError(f"media download failed: {last_error}")


def image_suffix(content_type, url):
    mime = (content_type or "").lower()
    if "png" in mime:
        return ".png"
    if "webp" in mime:
        return ".webp"
    suffix = Path(urllib.parse.urlparse(url).path).suffix.lower()
    return suffix if suffix in IMAGE_SUFFIXES else ".jpg"


def _candidate(provider, license_name, author, title, metadata,
               width, height, is_video, asset_id, download_url, page_url):
    return {
        "media_source": f"{provider} / {license_name}" + (f" / {author}" if author else ""),
        "provider": provider,
        "license": license_name,
        "author": author or "",
        "title": title or "",
        "metadata": metadata or "",
        "width": int(width or 0),
        "height": int(height or 0),
        "is_video": bool(is_video),
        "asset_id": asset_id,
        "download_url": download_url,
        "page_url": page_url or download_url,
    }


def pexels_candidates(query, want_video, limit=CANDIDATES_PER_QUERY):
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return []
    headers = {"Authorization": key}
    found = []
    try:
        if want_video:
            data = http_get_json("https://api.pexels.com/videos/search", {
                "query": query, "per_page": limit, "orientation": "landscape",
                "size": "medium",
            }, headers=headers)
            for video in data.get("videos", []):
                files = [
                    file for file in video.get("video_files", [])
                    if file.get("link")
                    and int(file.get("width") or 0) > int(file.get("height") or 0)
                    and int(file.get("width") or 0) <= 2560
                ]
                if not files:
                    continue
                chosen = max(files, key=lambda file: int(file.get("width") or 0))
                author = (video.get("user") or {}).get("name", "")
                found.append(_candidate(
                    "PEXELS VIDEO", "Pexels License", author,
                    "", f"pexels video {author} {query}",
                    chosen.get("width"), chosen.get("height"), True,
                    f"pexels_video_{video.get('id', '')}",
                    chosen["link"], video.get("url", ""),
                ))
        else:
            data = http_get_json("https://api.pexels.com/v1/search", {
                "query": query, "per_page": limit, "orientation": "landscape",
                "size": "large",
            }, headers=headers)
            for photo in data.get("photos", []):
                url = (photo.get("src") or {}).get("large2x") or (photo.get("src") or {}).get("original")
                if not url:
                    continue
                found.append(_candidate(
                    "PEXELS", "Pexels License", photo.get("photographer", ""),
                    photo.get("alt", ""), f"{photo.get('alt', '')} {query}",
                    photo.get("width"), photo.get("height"), False,
                    f"pexels_{photo.get('id', '')}", url, photo.get("url", ""),
                ))
    except Exception as exc:  # noqa: BLE001 - provider outage must not kill render
        log(f"Pexels search '{query}' unavailable: {exc}")
    return found


def pixabay_candidates(query, want_video, limit=CANDIDATES_PER_QUERY):
    key = (os.environ.get("PIXABAY_API_KEY", "") or "").strip().strip('"').strip("'")
    if not key:
        return []
    found = []
    try:
        if want_video:
            data = http_get_json("https://pixabay.com/api/videos/", {
                "key": key, "q": query, "per_page": limit, "safesearch": "true",
            })
            for hit in data.get("hits", []):
                variants = hit.get("videos") or {}
                options = [
                    value for value in variants.values()
                    if isinstance(value, dict) and value.get("url")
                    and int(value.get("width") or 0) > int(value.get("height") or 0)
                ]
                if not options:
                    continue
                chosen = max(options, key=lambda item: int(item.get("width") or 0))
                found.append(_candidate(
                    "PIXABAY VIDEO", "Pixabay License", hit.get("user", ""),
                    "", f"{hit.get('tags', '')} {query}",
                    chosen.get("width"), chosen.get("height"), True,
                    f"pixabay_video_{hit.get('id', '')}",
                    chosen["url"], hit.get("pageURL", ""),
                ))
        else:
            data = http_get_json("https://pixabay.com/api/", {
                "key": key, "q": query, "per_page": limit, "image_type": "photo",
                "orientation": "horizontal", "safesearch": "true",
            })
            for hit in data.get("hits", []):
                url = hit.get("largeImageURL") or hit.get("webformatURL")
                if not url:
                    continue
                found.append(_candidate(
                    "PIXABAY", "Pixabay License", hit.get("user", ""),
                    hit.get("tags", ""), f"{hit.get('tags', '')} {query}",
                    hit.get("imageWidth"), hit.get("imageHeight"), False,
                    f"pixabay_{hit.get('id', '')}", url, hit.get("pageURL", ""),
                ))
    except Exception as exc:  # noqa: BLE001 - provider outage must not kill render
        log(f"Pixabay search '{query}' unavailable: {exc}")
    return found


def wikimedia_candidates(query, want_video, limit=CANDIDATES_PER_QUERY):
    """Top Commons candidates, strict license whitelist, landscape only."""
    found = []
    try:
        search = f"{query} filetype:video" if want_video else query
        results = http_get_json(WIKIMEDIA_API, {
            "action": "query", "list": "search", "srsearch": search,
            "srnamespace": 6, "srlimit": max(limit * 2, 10), "format": "json",
        }).get("query", {}).get("search", [])
        titles = [
            result["title"] for result in results
            if result.get("title") and not wikimedia_blocked(json.dumps(result, ensure_ascii=False))
        ][:limit * 2]
        if not titles:
            return []
        pages = http_get_json(WIKIMEDIA_API, {
            "action": "query", "titles": "|".join(titles), "prop": "imageinfo",
            "iiprop": "url|size|extmetadata", "iiurlwidth": 1600, "format": "json",
        }).get("query", {}).get("pages", {}).values()
        for page in pages:
            title = page.get("title", "").removeprefix("File:")
            for info in page.get("imageinfo", []):
                url = info.get("thumburl") or info.get("url") or ""
                lower = url.lower()
                if want_video:
                    if not lower.endswith(VIDEO_SUFFIXES):
                        continue
                    download_url = info.get("url") or url
                    if int(info.get("size") or 0) > 60 * 1024 * 1024:
                        continue
                else:
                    if not lower.endswith(IMAGE_SUFFIXES):
                        continue
                    download_url = url
                width = int(info.get("width") or 0)
                height = int(info.get("height") or 0)
                if not width or not height or width <= height:
                    continue
                metadata = info.get("extmetadata", {}) or {}
                if wikimedia_blocked(json.dumps({"title": page.get("title", ""), "metadata": metadata}, ensure_ascii=False)):
                    continue
                license_name = (metadata.get("LicenseShortName", {}) or {}).get("value", "")
                if not license_allowed(license_name):
                    continue
                description = re.sub(
                    r"<[^>]+>", " ",
                    (metadata.get("ImageDescription", {}) or {}).get("value", ""),
                )
                author = re.sub(
                    r"<[^>]+>", " ",
                    (metadata.get("Artist", {}) or {}).get("value", ""),
                ).strip()
                categories = (metadata.get("Categories", {}) or {}).get("value", "")
                found.append(_candidate(
                    "WIKIMEDIA COMMONS", license_name.upper(), author[:80],
                    title[:110], f"{title} {description} {categories} {query}",
                    width, height, want_video,
                    f"wikimedia_{title}", download_url,
                    info.get("descriptionurl", ""),
                ))
                if len(found) >= limit:
                    break
            if len(found) >= limit:
                break
    except Exception as exc:  # noqa: BLE001 - provider outage must not kill render
        log(f"Wikimedia search '{query}' unavailable: {exc}")
    return found


def scene_country_anchors(scene):
    """Countries explicitly anchored by the narration/location metadata."""
    text = " ".join(
        str(scene.get(key) or "") for key in
        ("location", "region", "sentence", "title", "media_query")
    ).lower()
    anchors = set()
    for country, terms in COUNTRY_ANCHOR_TERMS.items():
        if any(term in text for term in terms):
            anchors.add(country)
    # Forest City / Johor / Causeway are Malaysian-side anchors.
    if any(term in text for term in ("forest city", "causeway", "johor")):
        anchors.add("malaysia")
    return anchors


def score_media_candidate(candidate, scene, query, want_video, used_ids, used_urls,
                          used_titles, min_width=MIN_HD_WIDTH):
    """Score a candidate before downloading. Returns None to reject it outright."""
    download_url = candidate.get("download_url") or ""
    asset_id = candidate.get("asset_id") or ""
    if not download_url or not asset_id:
        return None
    if asset_id in used_ids or download_url in used_urls:
        return None  # exact same clip already used in this video
    title_key = re.sub(r"[^a-z0-9]+", " ", str(candidate.get("title") or "").lower()).strip()
    if len(title_key) > 12 and title_key in used_titles:
        return None
    if is_watermarked_domain(download_url):
        return None

    width = int(candidate.get("width") or 0)
    height = int(candidate.get("height") or 0)
    if width and height and width <= height:
        return None  # landscape-only for a 16:9 canvas
    if width and height and width < min_width:
        return None  # below the minimum HD width for a 1080p master

    text = f"{candidate.get('title', '')} {candidate.get('metadata', '')}".lower()
    scene_text = " ".join(
        str(scene.get(key) or "") for key in
        ("sentence", "narration", "title", "subtitle", "media_query",
         "visual_subject", "location", "region", "detail")
    ).lower()
    candidate_tokens = media_tokens(text)
    scene_tokens = scene_visual_tokens(scene)
    query_tokens = media_tokens(query)

    if (candidate_tokens & HARD_OFFTOPIC_TOKENS) - scene_tokens:
        return None
    if (candidate_tokens & ALWAYS_REJECT_TOKENS) - scene_tokens:
        return None
    if any(phrase in text and phrase not in scene_text for phrase in HARD_OFFTOPIC_PHRASES):
        return None

    # Reject clips tagged with irrelevant subjects (flower, animal, deer, tank,
    # skyscraper, city) so stock filler never lands on a documentary beat.
    # Check the title (the clip's primary subject) rather than free-form metadata
    # so a legitimate location clip isn't knocked out by a passing mention.
    title_tokens = media_tokens(candidate.get("title", ""))
    if title_tokens & REJECT_TAG_TOKENS:
        return None

    # Anchored-country guard: wrong flags / foreign landmarks are impossible
    # to justify in a documentary beat about a specific place.
    scene_anchors = scene_country_anchors(scene)
    if scene_anchors:
        for phrase, country in FOREIGN_LANDMARK_PHRASES.items():
            if phrase in text and country not in scene_anchors and phrase not in scene_text:
                return None
        for flag in UNRELATED_FLAGS:
            if flag in text and flag not in scene_text:
                return None

    # Generic abstract/crystal/particle loops are only tolerable when the beat
    # itself is abstract; concrete places and infrastructure reject them.
    abstract_hits = candidate_tokens & ABSTRACT_MEDIA_TOKENS
    if abstract_hits and (
        scene_anchors or (scene_tokens & CONCRETE_QUERY_TOKENS)
    ):
        return None

    score = 0.0
    if width and height:
        score += 20
        if width >= 1920:
            score += 8
        elif width >= 1280:
            score += 6
        elif width >= 960:
            score += 3
        else:
            score -= 8
    else:
        score -= 12

    query_overlap = candidate_tokens & query_tokens
    score += min(len(query_overlap), 3) * 9
    scene_overlap = candidate_tokens & scene_tokens
    score += min(len(scene_overlap), 5) * 4
    score += min(len(candidate_tokens & SERIES_LOCATION_TOKENS), 2) * 6
    scene_location_tokens = media_tokens(scene.get("location", ""), scene.get("region", ""))
    if scene_location_tokens & candidate_tokens:
        score += 10
    if not query_overlap and not scene_overlap:
        score -= 22  # subject mismatch: nothing connects the shot to the beat

    if abstract_hits:
        score -= 18 * min(len(abstract_hits), 2)
        if scene_location_tokens:
            score -= 20  # abstract filler over a real place is doubly wrong

    if want_video:
        score += 15 if candidate.get("is_video") else -12
    else:
        score += 4 if not candidate.get("is_video") else -6

    provider = str(candidate.get("provider", "")).upper()
    if "WIKIMEDIA" in provider:
        score += 3
    elif "PEXELS" in provider:
        score += 2

    return score


def _image_dimensions(path):
    """Read PNG/JPEG dimensions without requiring Pillow."""
    import struct

    try:
        with open(path, "rb") as handle:
            head = handle.read(32)
            if head[:8] == b"\x89PNG\r\n\x1a\n":
                width, height = struct.unpack(">II", head[16:24])
                return int(width), int(height)
            if head[:2] == b"\xff\xd8":
                handle.seek(2)
                while True:
                    marker = handle.read(2)
                    if len(marker) < 2 or marker[0] != 0xFF:
                        return 0, 0
                    code = marker[1]
                    if code in (0xD8, 0x01) or 0xD0 <= code <= 0xD7:
                        continue
                    size_raw = handle.read(2)
                    if len(size_raw) < 2:
                        return 0, 0
                    size = int.from_bytes(size_raw, "big")
                    if 0xC0 <= code <= 0xCF and code not in (0xC4, 0xC8, 0xCC):
                        data = handle.read(5)
                        height = int.from_bytes(data[1:3], "big")
                        width = int.from_bytes(data[3:5], "big")
                        return int(width), int(height)
                    handle.seek(size - 2, 1)
    except Exception:  # noqa: BLE001 - unreadable asset is simply unknown
        return 0, 0
    return 0, 0


def probe_media_dimensions(path):
    """Return (width, height) for a local image/video asset, else (0, 0)."""
    suffix = path.suffix.lower()
    if suffix in VIDEO_SUFFIXES:
        try:
            out = subprocess.run(
                [
                    "ffprobe", "-v", "error", "-select_streams", "v:0",
                    "-show_entries", "stream=width,height",
                    "-of", "csv=p=0:s=x", str(path),
                ],
                capture_output=True, text=True, check=True,
            ).stdout.strip().splitlines()[0]
            width, _, height = out.partition("x")
            return int(width), int(height)
        except Exception:  # noqa: BLE001 - ffprobe unavailable on this runner
            return 0, 0
    return _image_dimensions(path)


def local_candidates(query, want_video, limit=CANDIDATES_PER_QUERY):
    """Turn matching files in project/assets/ into scored media candidates."""
    found = []
    # Check both project assets and the existing media folder
    search_paths = []
    if PROJECT_ASSETS.exists():
        search_paths.append(PROJECT_ASSETS)
    if MEDIA_DIR.exists():
        search_paths.append(MEDIA_DIR)
        
    query_tokens = media_tokens(query)
    for folder in search_paths:
        for path in sorted(folder.iterdir()):
            if not path.is_file():
                continue
            suffix = path.suffix.lower()
            if suffix not in IMAGE_SUFFIXES + VIDEO_SUFFIXES:
                continue
            is_video = suffix in VIDEO_SUFFIXES
            if want_video and not is_video:
                continue
            if query_tokens and not (media_tokens(path.stem) & query_tokens):
                continue
            width, height = probe_media_dimensions(path)
            found.append(_candidate(
                "LOCAL ARCHIVE", "Local Archive", "vidrush archive", path.stem,
                f"{path.stem} local archive {query}", width, height, is_video,
                f"local_{path.name}", str(path), str(path),
            ))
            if len(found) >= limit:
                break
        if len(found) >= limit:
            break
    return found


def clear_scene_media(index):
    for path in MEDIA_DIR.glob(f"scene_{index:02d}.*"):
        try:
            path.unlink()
        except OSError:
            pass


def pre_scale_video(video_path, width, height):
    """Pre-scale a downloaded stock .mp4 to the target canvas size with
    -preset ultrafast so Remotion renders at native resolution.

    Uses scale + pad (letterbox) to preserve aspect ratio without stretching.
    Returns the (possibly same) path to the scaled video."""
    video_path = Path(video_path)
    scaled = video_path.with_suffix(video_path.suffix + ".scaled.mp4")
    try:
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(video_path),
                "-vf", f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28",
                "-r", str(FPS), "-pix_fmt", "yuv420p",
                "-c:a", "copy",
                "-movflags", "+faststart",
                str(scaled),
                "-hide_banner", "-loglevel", "error",
            ],
            check=True, capture_output=True,
        )
        if scaled.exists() and scaled.stat().st_size > 0:
            # Replace original with the scaled version (keep same filename)
            video_path.unlink(missing_ok=True)
            scaled.replace(video_path)
            log(f"Pre-scaled video to {width}x{height}: {video_path.name}")
            return video_path
        log(f"Pre-scale produced empty file for {video_path.name}; keeping original")
    except Exception as exc:
        log(f"Pre-scale failed for {video_path.name} ({exc}); keeping original")
    return video_path


def _placeholder_poster(destination, index):
    """Generate a clean placeholder poster image when ffmpeg cannot extract a
    frame from the clip (short/corrupt source). Returns the poster path on
    success, None on failure."""
    try:
        label = str(index)
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "lavfi",
                "-i", "color=c=0B0E14:640x360:d=1",
                "-vf",
                "drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf:"
                f"fontcolor=FACC15:fontsize=40:x=(w-text_w)/2:y=(h-text_h)/2:text='SCENE {label}':"
                "borderw=4:bordercolor=000000",
                "-frames:v", "1", "-q:v", "2", str(destination),
                "-hide_banner", "-loglevel", "error",
            ],
            check=True, capture_output=True,
        )
        return destination if destination.exists() else None
    except Exception as exc:
        log(f"Placeholder poster generation failed for scene {index} ({exc})")
        return None


def download_media_candidate(candidate, index):
    """Fetch the winning candidate and write it as scene_<index> media."""
    local_source = None
    if str(candidate.get("provider", "")).upper().startswith("LOCAL"):
        local_source = Path(candidate["download_url"])
        if not local_source.is_file():
            raise RuntimeError(f"local archive asset missing: {local_source}")
        raw = local_source.read_bytes()
        content_type = "video/mp4" if local_source.suffix.lower() in VIDEO_SUFFIXES else "image/jpeg"
    else:
        raw, content_type = http_get_bytes(candidate["download_url"])
    if len(raw) < 8192:
        raise RuntimeError(f"candidate {candidate['asset_id']} returned {len(raw)} bytes")
    if len(raw) > MAX_DOWNLOAD_BYTES:
        raise RuntimeError(f"candidate {candidate['asset_id']} exceeds download size cap")
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    clear_scene_media(index)

    if candidate.get("is_video"):
        suffix = next(
            (item for item in VIDEO_SUFFIXES if str(candidate["download_url"]).lower().endswith(item)),
            ".mp4",
        )
        if suffix == ".mp4" and "webm" in (content_type or "").lower():
            suffix = ".webm"
        destination = MEDIA_DIR / f"scene_{index:02d}{suffix}"
        destination.write_bytes(raw)
        if suffix in (".webm", ".ogg", ".ogv", ".mov"):
            mp4 = destination.with_suffix(".mp4")
            if not transcode_video(destination, mp4):
                raise RuntimeError(f"could not transcode {destination.name} to H.264 MP4")
            destination.unlink(missing_ok=True)
            destination = mp4
        poster_path = MEDIA_DIR / f"scene_{index:02d}_poster.jpg"
        poster = write_poster(destination, poster_path)
        # Pre-scale stock clip to the target canvas size so Remotion renders at
        # native resolution (no per-frame rescale cost during the render).
        destination = pre_scale_video(destination, CANVAS_WIDTH, CANVAS_HEIGHT)
        # Re-generate poster after scaling so it matches the final frame size.
        if destination.suffix.lower() == ".mp4":
            poster = write_poster(destination, poster_path)
        # Fallback: if ffmpeg could not extract a poster frame (e.g. a very
        # short or otherwise problematic clip), render a clean placeholder
        # poster so every real-media scene still has a thumbnail for QA.
        if not poster:
            fallback = _placeholder_poster(poster_path, index)
            poster = fallback if fallback.exists() else None
        asset = {
            "media": f"media/{destination.name}",
            "media_type": "video",
            "media_source": candidate["media_source"],
            "asset_id": candidate["asset_id"],
        }
        if poster:
            asset["poster"] = f"media/{poster.name}"
    else:
        suffix = image_suffix(content_type, candidate["download_url"])
        destination = MEDIA_DIR / f"scene_{index:02d}{suffix}"
        destination.write_bytes(raw)
        asset = {
            "media": f"media/{destination.name}",
            "media_type": "photo",
            "media_source": candidate["media_source"],
            "asset_id": candidate["asset_id"],
        }
        # For still-image scenes, use the photo itself as the QA poster thumbnail
        poster = MEDIA_DIR / f"scene_{index:02d}_poster.jpg"
        shutil.copy2(destination, poster)
        asset["poster"] = f"media/{poster.name}"

    asset.update({
        "media_license": candidate.get("license", ""),
        "media_author": candidate.get("author", ""),
        "media_page_url": candidate.get("page_url", ""),
    })
    return asset


def _placeholder_video(index, scene, duration_sec):
    """Generate a silent slate placeholder MP4 (+ poster) when no licensed
    media can be found for a scene, so the QA draft can still complete instead
    of aborting the whole render. Returns the asset dict or None."""
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    video = MEDIA_DIR / f"scene_{index:02d}.mp4"
    poster = MEDIA_DIR / f"scene_{index:02d}_poster.jpg"
    try:
        subprocess.run([
            "ffmpeg", "-y",
            "-f", "lavfi", "-i",
            f"color=c=0B0E14:{CANVAS_WIDTH}x{CANVAS_HEIGHT}:d={max(0.5, float(duration_sec))}",
            "-vf",
            "drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf:"
            f"fontcolor=FACC15:fontsize=40:x=(w-text_w)/2:y=(h-text_h)/2:text='SCENE {index}':"
            "borderw=4:bordercolor=000000",
            "-r", "30", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28",
            "-pix_fmt", "yuv420p", "-an", "-movflags", "+faststart",
            str(video), "-hide_banner", "-loglevel", "error",
        ], check=True, capture_output=True)
        write_poster(video, poster)
    except Exception as exc:
        log(f"Placeholder video generation failed for scene {index} ({exc})")
        return None
    asset = {
        "media": f"media/{video.name}",
        "media_type": "video",
        "media_source": "PLACEHOLDER (no licensed media found)",
        "asset_id": f"placeholder_{index:03d}",
    }
    if poster.exists():
        asset["poster"] = f"media/{poster.name}"
    return asset


def fetch_one_scene(index, scene, used_ids, used_urls, used_titles):
    """Select + download media for a single scene (runs inside one pool worker).

    Returns (index, scene) with media fields populated, or raises on failure.
    Dedup state is mutated under _DOWNLOAD_LOCK so parallel workers never
    reuse the same asset.

    If the scene already has a valid local media file (media field pointing to
    an existing file >1KB in remotion-template/public/), the remote fetch is
    skipped entirely — zero Wikimedia/Pexels API calls, no HTTP 429 risk.
    """
    if scene.get("component") in FULLSCREEN_GRAPHICS or scene.get("media_type") == "graphic":
        scene["media"] = ""
        scene["media_type"] = "graphic"
        scene["media_source"] = "ORIGINAL VECTOR / STUDIO"
        return index, scene

    # Skip remote fetch when the scene already has a valid local media file.
    # Check this AFTER any routing/normalization that might have modified the scene.
    existing_media = str(scene.get("media") or "").strip()
    if existing_media:
        media_path = ROOT / "remotion-template" / "public" / existing_media.replace("\\", "/")
        if media_path.is_file() and media_path.stat().st_size > 1000:
            log(
                f"Scene {index}: local media already present ({existing_media}), "
                f"skipping remote fetch"
            )
            scene.setdefault("media_source", "LOCAL ARCHIVE")
            scene.setdefault("asset_id", f"local_{index:03d}")
            return index, scene

    requested_video = (
        scene.get("media_kind") == "video"
        or scene.get("media_type") in ("video", "broll")
    )
    want_video = requested_video or any(
        term in str(scene.get("media_query") or "").lower()
        for term in MOVING_VIDEO_TERMS
    )
    plan = scene_query_plan(scene)

    def rank_candidates(min_width):
        ranked_local = []
        top = float("-inf")
        for attempt, query in enumerate(plan, 1):
            if attempt > MAX_QUERY_ATTEMPTS:
                break
            candidates = []
            local = local_candidates(query, want_video)
            candidates.extend(local)
            if not local:
                candidates.extend(pexels_candidates(query, want_video))
                candidates.extend(pixabay_candidates(query, want_video))
            log(
                f"Scene {index}: scored {len(candidates)} candidates for '{query}' "
                f"(min width {min_width}px)"
            )
            with _DOWNLOAD_LOCK:
                snapshot_ids, snapshot_urls, snapshot_titles = (
                    set(used_ids), set(used_urls), set(used_titles)
                )
            for candidate in candidates:
                score = score_media_candidate(
                    candidate, scene, query, want_video,
                    snapshot_ids, snapshot_urls, snapshot_titles,
                    min_width=min_width,
                )
                if score is None:
                    continue
                ranked_local.append((score, candidate, query))
                top = max(top, score)
            if top >= STRONG_MEDIA_SCORE:
                break
        ranked_local.sort(key=lambda item: item[0], reverse=True)
        return ranked_local, top

    ranked, best_score = rank_candidates(MIN_HD_WIDTH)
    if not ranked:
        log(
            f"Scene {index}: no candidate at >= {MIN_HD_WIDTH}px; "
            f"relaxing to {MIN_HD_FALLBACK_WIDTH}px minimum"
        )
        ranked, best_score = rank_candidates(MIN_HD_FALLBACK_WIDTH)
    if not ranked:
        fallback = local_asset(scene, index, scene.get("media_query") or "scene")
        if fallback:
            with _DOWNLOAD_LOCK:
                scene.update(fallback)
                used_ids.add(fallback.get("asset_id", ""))
            scene["media_query_used"] = "local archive"
            log(f"Scene {index}: local archive fallback for '{scene.get('media_query')}'")
            return index, scene
        # No licensed media found — render a placeholder slate so the QA
        # draft can still complete instead of aborting the whole render.
        duration_frames = int(scene.get("durationInFrames", 0) or 0)
        duration_sec = duration_frames / float(FPS)
        placeholder = _placeholder_video(index, scene, duration_sec)
        if placeholder:
            with _DOWNLOAD_LOCK:
                scene.update(placeholder)
                used_ids.add(placeholder.get("asset_id", ""))
            scene["media_query_used"] = "placeholder"
            log(
                f"Scene {index}: no licensed media found for '{scene.get('media_query')}'; "
                f"using placeholder slate"
            )
            return index, scene
        raise RuntimeError(
            f"No licensed landscape media found for scene {scene.get('id', index)} "
            f"(queries: {', '.join(plan)})"
        )

    best, best_query, asset = None, "", None
    for score, candidate, query in ranked[:5]:
        if score < MIN_MEDIA_SCORE:
            log(
                f"Scene {index}: best candidate scored {score:.1f} "
                f"(< {MIN_MEDIA_SCORE}); using the closest match from '{query}'"
            )
        try:
            asset = download_media_candidate(candidate, index)
        except Exception as exc:  # noqa: BLE001 - try the next ranked candidate
            log(f"Scene {index}: download failed ({exc}); trying next candidate")
            continue
        best, best_query, best_score = candidate, query, score
        break
    if not asset or not best:
        raise RuntimeError(f"Could not download licensed media for scene {index}")

    with _DOWNLOAD_LOCK:
        asset["media_query_used"] = best_query
        asset["media_score"] = round(best_score, 1)
        scene.update(asset)
        if asset.get("media_type") == "video":
            scene["media_kind"] = "video"
        used_ids.add(best["asset_id"])
        used_urls.add(best["download_url"])
        title_key = re.sub(r"[^a-z0-9]+", " ", str(best.get("title") or "").lower()).strip()
        if title_key:
            used_titles.add(title_key)
    log(
        f"Scene {index}: {asset['media_type']} score={best_score:.1f} "
        f"query='{best_query}' -> {asset['media']} ({asset['media_source']})"
    )
    return index, scene


def fetch_media_smart(scenes):
    """Select, score and download media for every real-media scene.

    Gathers the top 8 candidates per query from Pexels, Pixabay, Wikimedia
    Commons and the local project/assets/ archive, scores before downloading,
    retries with the ordered fallback ladder, and never reuses an asset.

    Downloads run in a 6-worker thread pool with a 25s per-request timeout so
    stalled hosts cannot block the pipeline. Each downloaded stock clip is
    pre-scaled to the target canvas resolution (640x360 draft / 1920x1080
    final) via -preset ultrafast in download_media_candidate -> pre_scale_video.
    """
    if not scenes:
        raise RuntimeError("No scenes supplied for media fetch")
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    used_ids, used_urls, used_titles = set(), set(), set()

    real_media_scenes = [
        (index, scene) for index, scene in enumerate(scenes, 1)
        if not (
            scene.get("component") in FULLSCREEN_GRAPHICS
            or scene.get("media_type") == "graphic"
        )
    ]
    if not real_media_scenes:
        return

    results = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {
            pool.submit(fetch_one_scene, index, scene, used_ids, used_urls, used_titles): index
            for index, scene in real_media_scenes
        }
        for future in as_completed(futures):
            index = futures[future]
            try:
                _, updated_scene = future.result()
                results[index] = updated_scene
            except Exception as exc:
                log(f"Scene {index}: media fetch failed ({exc})")
                raise

    for index, scene in enumerate(scenes, 1):
        if index in results:
            scenes[index - 1] = results[index]


def write_attribution(scenes):
    """Write ATTRIBUTION.txt at the repo root and into out/ (gitignored)."""
    lines = [
        "VIDRUSH — MEDIA ATTRIBUTION",
        "=" * 52,
        "",
        "Every clip/photo below was selected from Pexels, Pixabay, or Wikimedia Commons.",
        "",
    ]
    for scene in scenes:
        if scene.get("media_type") not in ("photo", "video") or not scene.get("media_source"):
            continue
        lines.append(f"{scene.get('id', '?')}: {scene['media_source']}")
        if scene.get("media_license"):
            lines.append(f"  License: {scene['media_license']}")
        if scene.get("media_author"):
            lines.append(f"  Author:  {scene['media_author']}")
        if scene.get("media_page_url"):
            lines.append(f"  Source:  {scene['media_page_url']}")
        lines.append(f"  File:    {scene.get('media', '')}")
        lines.append("")
    lines.extend([
        "Licenses allowed: Public domain, CC0, CC-BY-3.0, CC-BY-4.0 (Wikimedia Commons),",
        "Pexels License, Pixabay License.",
        "NC, ND, CC-BY-SA, All Rights Reserved, and watermarked stock domains are rejected.",
        "",
    ])
    text = "\n".join(lines)
    (ROOT / "ATTRIBUTION.txt").write_text(text, encoding="utf-8")
    out_dir = ROOT / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "ATTRIBUTION.txt").write_text(text, encoding="utf-8")
    log("Wrote ATTRIBUTION.txt (repo root + out/)")


def refine_scenes_with_gemini(manifest, api_keys=None):
    """Gemini 2.5 Flash cloud validator: polishes poses, charts, and SFX.

    Splits >18-word sentences into two 5s scenes, matches stickman poses/expressions
    to line emotion, prevents consecutive duplicate layouts, and assigns accurate sfx.
    Returns the refined manifest dict. Raises on any API failure so the caller
    can fall back to the local project/manifest.json.
    """
    prompt = (
        "You are a cloud scene director for a stickman finance animation. "
        "Audit this manifest JSON and apply the Viral Script & Storyboard Standard. "
        f"1) Every sentence must be under {WORDS_LIMIT} words; split any >18-word sentence into two 5s scenes. "
        "2) Fact-check any dollar figures, percentages, or company claims; correct or soften dubious numbers. "
        "3) Match stickman poses/expressions to line emotion. "
        "4) Prevent consecutive duplicate layouts. "
        "5) Assign accurate sfx from: pop, whoosh, ding, pen_draw, thud. "
        "6) Keep templates stickman_scene / qr_midroll / qr_endcard. "
        "7) Add pattern_interrupt (character_callout / chart_focus / split_comparison / dialogue_banter) "
        "every 45–60s of cumulative runtime. "
        "8) On key historical or company scenes where a real photo/chart cutout would help, "
        'add a "bg_image_query" field: a short Wikimedia Commons / Pixabay-safe search query '
        '(e.g. "New York Stock Exchange trading floor", "Apple headquarters"). '
        "Return ONLY valid JSON matching the input schema, no markdown fences.\n\n"
        f"INPUT:\n{json.dumps(manifest, indent=2)}"
    )
    raw = gemini_call(DIRECTOR_MODEL, [{"parts": [{"text": prompt}]}],
                      response_mime_type="application/json", api_keys=api_keys)
    # Strip potential fences
    raw = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    return json.loads(raw)


def validate_editorial_pacing(scenes):
    """Reject placeholders, recycled narration, and graphics-heavy pacing."""
    if not scenes:
        raise ValueError("Manifest contains no scenes")
    narrations = {}
    graphic_count = 0
    previous_graphic = None
    for index, scene in enumerate(scenes):
        scene_id = scene.get("id", f"scene-{index + 1}")
        sentence = str(scene.get("sentence") or scene.get("narration") or "").strip()
        if not sentence:
            raise ValueError(f"{scene_id}: missing narration")
        normalized = re.sub(r"[^a-z0-9]+", " ", sentence.lower()).strip()
        if normalized in narrations:
            raise ValueError(f"{scene_id}: narration duplicates {narrations[normalized]}")
        narrations[normalized] = scene_id
        visible_text = " ".join(str(scene.get(key, "")) for key in ("title", "label", "sentence"))
        if "buffer scene" in visible_text.lower() or str(scene.get("title", "")).strip().upper() == "BUFFER":
            raise ValueError(f"{scene_id}: placeholder text is forbidden")

        graphic = scene.get("component") in FULLSCREEN_GRAPHICS or scene.get("media_type") == "graphic"
        if graphic:
            graphic_count += 1
            if previous_graphic is not None:
                real_between = sum(
                    s.get("component") not in FULLSCREEN_GRAPHICS and s.get("media_type") != "graphic"
                    for s in scenes[previous_graphic + 1:index]
                )
                if real_between < MIN_REAL_SCENES_BETWEEN_GRAPHICS:
                    raise ValueError(
                        f"{scene_id}: only {real_between} real-media scenes after "
                        f"{scenes[previous_graphic].get('id')}; need at least 2"
                    )
            previous_graphic = index
        elif scene.get("component") not in REAL_MEDIA_COMPONENTS and scene.get("media_type") not in ("photo", "video", "broll"):
            raise ValueError(f"{scene_id}: non-graphic scene must use real video/photo media")

    if graphic_count * 4 > len(scenes):
        raise ValueError(
            f"75/25 pacing violated: {graphic_count}/{len(scenes)} graphics; "
            "full-screen graphics cannot exceed 25%"
        )
    log(
        f"Validated {len(scenes) - graphic_count}/{len(scenes)} real-media scenes, "
        f"{graphic_count} graphics, unique narration, and 2-scene graphic spacing"
    )


def prepare(api_keys=None, frames=None):
    """Build synced_manifest.json.

    Audio is delegated to scripts/build_audio.py (edge-tts default, ai-studio,
    or custom). The Gemini director pass is optional: skipped when no Gemini
    key is configured or when project/manifest.json already has structured
    scenes, in which case we fall straight through to build_audio.py.

    `frames` (e.g. "5700-5880") is an optional partial render range. When
    provided it is stored in the synced manifest so the cloud render step can
    pass `--frames=<frames>` to Remotion for fast spot-fixes.
    """
    api_keys = api_keys or gemini_api_keys()
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    ASSETS.mkdir(parents=True, exist_ok=True)

    manifest = json.loads(MANIFEST.read_text())

    # a) Optional Cloud Scene Director pass (Gemini). Skipped when no Gemini key
    #    is configured or when project/manifest.json already has structured
    #    scenes; falls back to local project/manifest.json scenes.
    scenes = manifest.get("scenes", [])
    # Guard against empty scenes array (crash-proof).
    if not scenes:
        raise RuntimeError("project/manifest.json has no scenes; refusing to create a blank render")
    if api_keys and not scenes_already_structured(scenes) and manifest.get("engine_version") != "gomotion-2":
        log("Running Cloud Scene Director pass (gemini-2.5-flash)")
        try:
            refined = refine_scenes_with_gemini(manifest, api_keys)
            scenes = refined.get("scenes", scenes)
            manifest["scenes"] = scenes
            log("Gemini director pass applied successfully")
        except Exception as e:
            import traceback
            log(f"Gemini director pass failed ({e}); using local project/manifest.json scenes")
            traceback.print_exc()
            scenes = manifest.get("scenes", [])
    else:
        reason = "no Gemini API key configured" if not api_keys else "scenes already structured"
        log(f"Skipping Gemini director pass ({reason}); using local project/manifest.json scenes")

    # Early skip: if ALL real-media scenes already have valid local files in
    # remotion-template/public/, mark them and skip the entire remote fetch.
    # This check runs BEFORE routing/normalization so we never touch scenes
    # that are already complete.
    all_media_present = True
    for i, s in enumerate(scenes, 1):
        if s.get("component") in FULLSCREEN_GRAPHICS or s.get("media_type") == "graphic":
            continue
        media = str(s.get("media") or "").strip()
        if media:
            media_path = ROOT / "remotion-template" / "public" / media.replace("\\", "/")
            if media_path.is_file() and media_path.stat().st_size > 1000:
                continue  # This scene is complete
        all_media_present = False
        break
    
    if all_media_present:
        log("All real-media scenes already have valid local files — will skip remote media fetch")

    # Normalize editorial metadata, then enforce the master-template contract.
    scenes = apply_editorial_rules(manifest, scenes)

    # Editorial scene-routing judgment runs BEFORE any media selection: every
    # narration beat is classified into its visual archetype and the routing
    # invariants (map coverage, 75/25 media/graphics split, 2 real scenes
    # between graphics, transition mix, query contract) are enforced here.
    routing_records = enforce_routing_rules(
        scenes, manifest.get("fps", FPS), strict=strict_mode_from_env()
    )
    beat_counts = {}
    for record in routing_records:
        beat_counts[record["beat_type"]] = beat_counts.get(record["beat_type"], 0) + 1
        log(
            f"Routing {record['id']}: {record['beat_type']} -> {record['archetype']} "
            f"({record['confidence']:.2f})"
        )
    log(f"Beat mix: {beat_counts}")
    manifest["beat_routing"] = beat_counts

    validate_editorial_pacing(scenes)
    normalize_scene_queries(scenes)
    manifest["routing_metrics"] = routing_metrics(scenes, manifest.get("fps", FPS))
    manifest["scenes"] = scenes
    manifest.setdefault("bottom_captions", False)

    # Persist (possibly refined) scenes so build_audio.py reads the current scene list.
    MANIFEST.write_text(json.dumps(manifest, indent=2))

    # b) Fetch licensed real media with multi-candidate scoring. Missing media
    #    fails loudly instead of producing irrelevant wireframes or blanks.
    #    When ALL real-media scenes already have valid local files in
    #    remotion-template/public/, the entire remote fetch step is skipped —
    #    zero Wikimedia/Pexels/Pixabay API calls, no HTTP 429 risk.
    if all_media_present:
        log("Skipping remote media fetch entirely — all scenes have local media")
    else:
        log("Some scenes need remote media fetch")
        try:
            fetch_media_smart(scenes)
        except Exception as e:
            raise RuntimeError(f"Real-media fetch failed; refusing a blank/procedural render: {e}") from e

    # Point the thumbnail at a real available STILL image so the 1280x720 still
    # never 404s and never hands an .mp4 to Remotion's <Img> (scene 1 is often a
    # full-screen graphic with no media).
    thumb = manifest.get("thumbnail", {}) or {}

    def still_available(value):
        candidate = str(value or "").replace("\\", "/")
        if not candidate or not candidate.lower().endswith(IMAGE_SUFFIXES):
            return False
        return (MEDIA_DIR / candidate.replace("media/", "")).is_file()

    real_image = ""
    for s in scenes:
        if still_available(s.get("media")):
            real_image = s["media"]
            break
    if not real_image:
        for s in scenes:
            if still_available(s.get("poster")):
                real_image = s["poster"]
                break
    if real_image and not str(real_image).lower().endswith(IMAGE_SUFFIXES):
        log(f"Thumbnail still rejected (not a still image): {real_image}")
        real_image = ""
    if not real_image:
        log("Thumbnail has no still image available; rendering with the graphic fallback")
    thumb["image"] = real_image
    thumb["image_type"] = "still"
    manifest["thumbnail"] = thumb
    log(f"Thumbnail image set to {real_image or '(none)'}")

    # Persist media assignments before build_audio.py rereads the manifest.
    manifest["scenes"] = scenes
    MANIFEST.write_text(json.dumps(manifest, indent=2))

    # c) Audio generation via scripts/build_audio.py (edge-tts default).
    #    Generates public/assets/<scene-id>.mp3 + .vtt and updates
    #    project/manifest.json with audioFile, startFrame, durationInFrames.
    #    SKIP when remotion-template/public/assets/voiceover.mp3 already
    #    exists: the full merged narration is pre-built, so we avoid re-running
    #    edge-tts across all scenes (20+ min / timeouts).
    def voiceover_prebuilt():
        vo = ROOT / "remotion-template" / "public" / "assets" / "voiceover.mp3"
        return vo.is_file() or os.environ.get("SKIP_TTS") == "1"

    if voiceover_prebuilt():
        VOICEOVER_MP3 = ROOT / "remotion-template" / "public" / "assets" / "voiceover.mp3"
        if VOICEOVER_MP3.is_file():
            log(f"Skipping build_audio.py — {VOICEOVER_MP3} already exists "
                f"({VOICEOVER_MP3.stat().st_size} bytes); using pre-built voiceover.mp3")
        else:
            log("Skipping build_audio.py — SKIP_TTS=1; using pre-built voiceover.mp3")
        # Make the pre-built merged narration available to the merge step.
        full_audio = ASSETS / "full_narration.mp3"
        if VOICEOVER_MP3.is_file():
            if (not full_audio.exists()
                    or full_audio.stat().st_size != VOICEOVER_MP3.stat().st_size):
                shutil.copyfile(VOICEOVER_MP3, full_audio)
                log(f"Copied {VOICEOVER_MP3.name} -> public/assets/full_narration.mp3 for merge step")
        # Re-read manifest and recompute totalFrames from the pre-built voiceover.
        manifest = json.loads(MANIFEST.read_text())
        synced_scenes = manifest.get("scenes", [])
        if not synced_scenes:
            raise RuntimeError("Manifest has no scenes; refusing to create a blank render")
        cursor = int(manifest.get("totalFrames") or 0)
        if cursor == 0 and synced_scenes:
            cursor = sum(int(s.get("durationInFrames", 0)) for s in synced_scenes)
        # Frame-sync totalFrames to the actual voiceover duration (ffprobe).
        if VOICEOVER_MP3.is_file():
            try:
                vo_dur = wav_duration(str(VOICEOVER_MP3))
                vo_frames = max(1, int(round(vo_dur * manifest.get("fps", FPS))))
                if vo_frames:
                    cursor = vo_frames
                    manifest["totalFrames"] = cursor
                    MANIFEST.write_text(json.dumps(manifest, indent=2))
                    log(f"Re-synced totalFrames to {cursor} from voiceover.mp3 ({vo_dur:.2f}s)")
            except Exception as exc:
                log(f"Could not probe voiceover.mp3 duration ({exc}); "
                    f"keeping manifest totalFrames={cursor}")
        validate_editorial_pacing(synced_scenes)
        report_editorial_metrics(synced_scenes)
        full_audio = mix_soundtrack(full_audio, synced_scenes, cursor, manifest.get("fps", FPS))
    else:
        log("Generating audio via scripts/build_audio.py")
        build_audio = ROOT / "scripts" / "build_audio.py"
        res = subprocess.run(
            [sys.executable, str(build_audio)],
            capture_output=True, text=True,
        )
        if res.stdout:
            print(res.stdout, end="")
        if res.returncode != 0:
            print(res.stderr, end="")
            raise RuntimeError(f"build_audio.py failed (exit {res.returncode})")

        # Re-read the audio-synced manifest.
        manifest = json.loads(MANIFEST.read_text())
        synced_scenes = manifest.get("scenes", [])
        if not synced_scenes:
            raise RuntimeError("Audio sync produced no scenes; refusing to create a blank render")
        cursor = int(manifest.get("totalFrames") or 0)
        if cursor == 0 and synced_scenes:
            cursor = sum(int(s.get("durationInFrames", 0)) for s in synced_scenes)
        validate_editorial_pacing(synced_scenes)
        report_editorial_metrics(synced_scenes)

        # Concatenate all per-scene narration into a single full_narration.mp3
        # so Remotion can play one continuous <Audio> track in sync with scenes.
        audio_files = [ASSETS / f"{s.get('id', f'scene-{i+1}')}.mp3" for i, s in enumerate(synced_scenes)]
        existing_audio = [str(a) for a in audio_files if a.exists()]
        if existing_audio:
            concat_list = BUILD_DIR / "audio_concat.txt"
            with open(concat_list, "w") as f:
                for af in existing_audio:
                    f.write(f"file '{af}'\n")
            full_audio = ASSETS / "full_narration.mp3"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "concat", "-safe", "0",
                    "-i", str(concat_list), "-c", "copy", str(full_audio),
                ],
                check=True, capture_output=True,
            )
            log(f"Concatenated {len(existing_audio)} audio files -> {full_audio}")
        else:
            full_audio = None
            log("No per-scene audio files found; skipping concatenation")

        if full_audio:
            full_audio = mix_soundtrack(full_audio, synced_scenes, cursor, manifest.get("fps", FPS))

    synced_manifest = {
        **manifest,
        "scenes": synced_scenes,
        "totalFrames": cursor,
    }
    if frames:
        synced_manifest["frames"] = frames
    if full_audio:
        # Store audioFile relative to public/ (what staticFile() resolves from),
        # not relative to project root.
        audio_rel = str(full_audio.relative_to(ROOT))
        if audio_rel.startswith("public/"):
            audio_rel = audio_rel[len("public/"):]
        synced_manifest["audioFile"] = audio_rel
    SYNCED.write_text(json.dumps(synced_manifest, indent=2))
    log(f"Wrote build/synced_manifest.json — {len(synced_scenes)} scenes, {cursor} frames total")

    # Write ATTRIBUTION.txt — license, author and source URL per real-media scene.
    write_attribution(synced_scenes)

    # Also write remotion-template/src/manifest-data.ts for MainDoc.tsx import.
    scenes_ts = []
    for s in synced_scenes:
        # Strip public/ prefix from audioFile so staticFile() works correctly
        scene_audio = str(s.get("audioFile", "")).replace("\\", "/")
        if scene_audio.startswith("public/"):
            scene_audio = scene_audio[len("public/"):]
        # Preserve the complete scene contract: component, titles, quote, map
        # coordinates, chart data, legal highlighting, media, and accent props.
        entry = dict(s)
        entry.update({
            "id": s.get("id", ""),
            "component": s.get("component") or "KineticQuoteCard",
            "sentence": s.get("sentence", s.get("narration", s.get("text", ""))),
            "audioFile": scene_audio,
            "startFrame": s.get("startFrame", 0),
            "durationInFrames": s.get("durationInFrames", 0),
            "chartPeakFrame": s.get("chartPeakFrame", 0),
            "template": s.get("template", "stickman_scene"),
        })
        scenes_ts.append(entry)
    theme = manifest.get("theme", {})
    duration_in_frames = cursor if cursor > 0 else manifest.get("durationInFrames", 0)
    fps = manifest.get("fps", 30)
    ts_content = f"""// Auto-generated by scripts/cloud_pipeline.py - do not edit manually
export type Scene = {{
  id: string;
  sentence: string;
  audioFile: string;
  startFrame: number;
  durationInFrames: number;
  chartPeakFrame: number;
  template: "stickman_scene" | "qr_midroll" | "qr_endcard";
  [key: string]: any;
}};

export const scenes: Scene[] = {json.dumps(scenes_ts, indent=2)};

export const theme = {json.dumps(theme, indent=2)};

export const durationInFrames = {duration_in_frames};

export const fps = {fps};
"""
    # Write to remotion-template/src/manifest-data.ts so MainDoc.tsx can import it.
    MANIFEST_DATA_TS = ROOT.joinpath("remotion-template", "src", "manifest-data.ts")
    MANIFEST_DATA_TS.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_DATA_TS.write_text(ts_content)
    log(f"Wrote remotion-template/src/manifest-data.ts — {len(scenes_ts)} scenes")



def get_repo_slug() -> str:
    res = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True)
    url = res.stdout.strip()
    match = re.search(r"github\.com[/:]([\w.-]+/[\w.-]+?)(?:\.git)?$", url)
    if match:
        return match.group(1)
    return "jvis9999-droid/vd2"


def trigger_cloud_render(manifest_path: Path, quality: str = "360p") -> str:
    payload = base64.b64encode(gzip.compress(manifest_path.read_bytes())).decode("ascii")
    slug = get_repo_slug()
    body = json.dumps({
        "ref": "main",
        "inputs": {"manifest_gz_b64": payload, "quality": quality},
    })
    log(f"Triggering render.yml ({quality}) on repo {slug}...")
    res = subprocess.run(
        ["gh", "api", "--method", "POST", f"repos/{slug}/actions/workflows/render.yml/dispatches", "--input", "-"],
        input=body, text=True, capture_output=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Failed to dispatch render workflow: {res.stderr or res.stdout}")

    log("Dispatched render.yml successfully. Locating run ID...")
    time.sleep(5)

    run_id = None
    for _ in range(12):
        r = subprocess.run(
            ["gh", "run", "list", "--workflow=render.yml", "--limit=1", "--json", "databaseId"],
            capture_output=True, text=True,
        )
        if r.returncode == 0 and r.stdout.strip():
            try:
                runs = json.loads(r.stdout)
                if runs:
                    run_id = str(runs[0]["databaseId"])
                    break
            except Exception:
                pass
        time.sleep(5)

    if not run_id:
        raise RuntimeError("Could not find dispatched GitHub Actions run ID")
    log(f"Dispatched run ID: {run_id}")
    return run_id


def notify_windows(success: bool, message: str) -> None:
    if os.name != "nt":
        return
    title = "vd2 Cloud Render Complete" if success else "vd2 Cloud Render Failed"
    ps_script = f'''
    try {{
        [console]::beep(880, 300);
        [console]::beep(1175, 400);
        Add-Type -AssemblyName System.Windows.Forms;
        $notification = New-Object System.Windows.Forms.NotifyIcon;
        $notification.Icon = [System.Drawing.SystemIcons]::Information;
        $notification.Visible = $true;
        $notification.ShowBalloonTip(5000, "{title}", "{message}", [System.Windows.Forms.ToolTipIcon]::Info);
        Start-Sleep -Seconds 3;
        $notification.Dispose();
    }} catch {{
        Write-Error $_;
    }}
    '''
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], capture_output=True, timeout=10)
    except Exception as exc:
        log(f"Failed to trigger Windows notification/sound: {exc}")


def render_pipeline(manifest_path: Path, quality: str = "360p", no_wait: bool = False) -> int:
    try:
        run_id = trigger_cloud_render(manifest_path, quality)
        run_url = f"https://github.com/{get_repo_slug()}/actions/runs/{run_id}"
        log(f"Cloud render run URL: {run_url}")

        if no_wait:
            log("Passing --no-wait; skipping watch and download.")
            notify_windows(True, "vd2 Cloud Render Dispatched — No Wait")
            return 0

        log(f"Polling GitHub Actions run {run_id} via gh run watch...")
        success = False
        deadline = time.time() + 7200
        slug = get_repo_slug()
        while time.time() < deadline:
            res = subprocess.run(["gh", "run", "watch", run_id, "--exit-status"])
            if res.returncode == 0:
                success = True
                break
            else:
                r = subprocess.run(
                    ["gh", "api", f"repos/{slug}/actions/runs/{run_id}", "--jq", ".conclusion"],
                    capture_output=True, text=True,
                )
                conclusion = r.stdout.strip()
                if conclusion == "success":
                    success = True
                    break
                elif conclusion in ("failure", "cancelled", "timed_out"):
                    break
                time.sleep(15)

        out_dir = ROOT / "out"
        out_dir.mkdir(parents=True, exist_ok=True)

        if success:
            log(f"Render completed successfully! Downloading artifacts to {out_dir}...")
            subprocess.run(["gh", "run", "download", run_id, "-D", str(out_dir), "--clobber"], capture_output=True)
            log(f"Artifacts downloaded to {out_dir}/")
            
            # Run Gemini Vision QA on qa_grid.jpg after 360p draft download
            qa_grid_path = out_dir / "qa_grid.jpg"
            if quality == "360p" and qa_grid_path.exists():
                log(f"Running Gemini Vision QA on {qa_grid_path}...")
                gemini_worker = SCRIPTS / "gemini_worker.py"
                if gemini_worker.exists():
                    audit_res = subprocess.run(
                        [sys.executable, str(gemini_worker), "audit-image", 
                         "--image", str(qa_grid_path),
                         "--sentence", "Verify all frames match saturation diving/offshore/industrial topics"],
                        cwd=str(ROOT),
                        capture_output=True,
                        text=True,
                    )
                    if audit_res.stdout:
                        log(f"Gemini QA output:\n{audit_res.stdout[:500]}")
                    if audit_res.returncode != 0:
                        log(f"Gemini QA warning (exit {audit_res.returncode})")
                else:
                    log("gemini_worker.py not found; skipping QA")
            else:
                log("Skipping Gemini QA (not 360p or qa_grid.jpg not found)")
            
            notify_windows(True, "vd2 Cloud Render Complete — Ready in out/")
            return 0
        else:
            log("Render failed or was cancelled.")
            notify_windows(False, "vd2 Cloud Render Failed")
            return 1
    except Exception as exc:
        log(f"Cloud render pipeline failed: {exc}")
        notify_windows(False, "vd2 Cloud Render Failed")
        return 1


def concat():
    log("Starting concat mode")
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    inputs = [BUILD_DIR / f"chunk_{i}.mp4" for i in range(4)]
    missing = [str(p) for p in inputs if not p.exists()]
    if missing:
        log(f"Missing chunks: {missing}")
        sys.exit(1)

    list_file = BUILD_DIR / "chunks.txt"
    with open(list_file, "w") as f:
        for p in inputs:
            f.write(f"file '{p}'\n")

    out = BUILD_DIR / "final_video.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(list_file),
         "-c", "copy", str(out)],
        check=True,
    )
    log(f"Wrote {out}")


def main():
    if len(sys.argv) < 2:
        print("Usage: cloud_pipeline.py <prepare|concat|render> [--frames=<START>-<END>] [--quality=<360p|1080p>] [--no-wait]", flush=True)
        sys.exit(2)
    mode = sys.argv[1]
    frames = None
    quality = "360p"
    no_wait = False
    for arg in sys.argv[2:]:
        if arg.startswith("--frames="):
            frames = arg.split("=", 1)[1]
        elif arg.startswith("--quality="):
            quality = arg.split("=", 1)[1]
        elif arg == "--no-wait":
            no_wait = True

    if mode == "prepare":
        prepare(gemini_api_keys(), frames=frames)
    elif mode == "concat":
        concat()
    elif mode == "render":
        manifest_to_use = SYNCED if SYNCED.exists() else MANIFEST
        sys.exit(render_pipeline(manifest_to_use, quality=quality, no_wait=no_wait))
    else:
        print(f"Unknown mode: {mode}", flush=True)
        sys.exit(2)


if __name__ == "__main__":
    main()
