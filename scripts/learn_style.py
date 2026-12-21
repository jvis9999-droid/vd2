"""Learn the visual style of a finished video via the Gemini Files API.

Usage:
    python scripts/learn_style.py

Automatically finds the .mp4 inside reference/, uploads the COMPLETE video to the
Gemini Files API using the resumable upload protocol
(https://generativelanguage.googleapis.com/upload/v1beta/files?key=... with
X-Goog-Upload-Protocol: resumable), polls GET v1beta/files/{file_id} until the
file state is ACTIVE, calls gemini-2.5-flash with
"generationConfig": {"mediaResolution": "MEDIA_RESOLUTION_LOW"} so it watches the
entire video from start to finish, deletes the remote file afterward, and writes
STYLE_BLUEPRINT.md.

Standard library only: urllib.request, json, os, time, sys.
GEMINI_API_KEY is loaded from .env.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request

API_BASE = "https://generativelanguage.googleapis.com/v1beta"
UPLOAD_BASE = "https://generativelanguage.googleapis.com/upload/v1beta/files"
MODEL = "gemini-2.5-flash"
POLL_INTERVAL = 5
POLL_TIMEOUT = 300  # seconds
REFERENCE_DIR = "reference"
OUT_PATH = "STYLE_BLUEPRINT.md"

BLUEPRINT_PROMPT = (
    "You are a senior motion-design technical director. Watch this ENTIRE animated "
    "video from start to finish and extract a detailed, code-ready style blueprint "
    "that a developer can use to replicate the exact look, motion physics, and "
    "pacing in React/Remotion. Return the blueprint as markdown with these sections:\n\n"
    "1. BACKGROUND STYLES, COLORS, TEXTURES & SCENIC LAYERS\n"
    "   - Exact background paper tint / base color and any dot-grid texture (spacing, color, opacity).\n"
    "   - Scenic layers used (cityscapes, interiors, charts, split screens, vignettes) and how they are composited.\n"
    "   - Editorial reference cutout cards: border, shadow, rotation, tilt, framing.\n"
    "   - Background tints / stage props and how each video could be uniquely themed.\n\n"
    "2. STICKMAN / CHARACTER PROPORTIONS & STYLE\n"
    "   - Head/body/limb proportions, line thickness (ink color, stroke width), head/face style.\n"
    "   - Eyes, eyebrows, mouth expression library.\n"
    "   - Props library and how props are drawn/attached.\n"
    "   - Crowd layouts (mini stickmen count, spacing, opacity, stacking).\n"
    "   - Persona costume system: default, buffett, dr_doom, iron_man, investor_suit, crowd — exact colors and accessories for each.\n\n"
    "3. TYPOGRAPHY, NUMBER CALLOUTS, LABELS & HIGHLIGHTER/BOX TREATMENTS\n"
    "   - Font families, sizes, weights for hero numbers, labels, and callouts.\n"
    "   - Highlighter swipe behavior (color, width, easing, direction) behind hero numbers.\n"
    "   - Box/pill treatments, stat counters, percentage badges.\n\n"
    "4. FULL-EPISODE PACING ARC\n"
    "   - Hook (0:00–0:45): cut speed, scene duration, sentence length, opening figure/hook pattern.\n"
    "   - Middle body: metaphor/chart transitions, how chart types (bar_growth, bar_drop, price_gap, stat_counter) map to narrative beats.\n"
    "   - Ending/Outro loop & CTA structure: final CTA, QR endcard timing, loop back to hook.\n"
    "   - Pattern interrupts every 45–60s: character_callout, chart_focus, split_comparison, dialogue_banter.\n"
    "   - Scene duration range (4–7s) and the one-sentence-per-scene rule.\n\n"
    "5. MOTION & TRANSITION PHYSICS\n"
    "   - Spring curves (pop-in scale, easing, duration).\n"
    "   - Camera zoom/pan speeds per scene.\n"
    "   - Draw-on animations (self-drawing arrows, highlighter swipes, bar grows).\n"
    "   - Scene cut style (hard cuts vs. easing), micro-SFX mapping (pop, whoosh, ding, pen_draw, thud).\n\n"
    "Be specific: name exact hex colors, pixel sizes, frame counts, seconds, and easing curves where visible. "
    "Keep it code-ready (values a developer can hard-code)."
)


def load_env(dotenv_path=".env"):
    """Load GEMINI_API_KEY from .env into os.environ (stdlib only)."""
    if not os.path.exists(dotenv_path):
        return
    with open(dotenv_path, "r", encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


def _headers(extra=None):
    h = {"X-Goog-Api-Key": os.environ.get("GEMINI_API_KEY", "")}
    if extra:
        h.update(extra)
    return h


def request(method, url, data=None, headers=None, timeout=120):
    req = urllib.request.Request(
        url, data=data, headers=_headers(headers), method=method
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as exc:
        body = exc.read()
        raise RuntimeError(
            f"{method} {url} failed with {exc.code}: "
            f"{body.decode('utf-8', 'replace')}"
        ) from exc


def mime_for(path):
    ext = os.path.splitext(path)[1].lower()
    return {
        ".mp4": "video/mp4",
        ".mov": "video/quicktime",
        ".webm": "video/webm",
    }.get(ext, "video/mp4")


def find_reference_video():
    """Automatically find the .mp4 file inside reference/."""
    if not os.path.isdir(REFERENCE_DIR):
        return None
    candidates = []
    for fname in os.listdir(REFERENCE_DIR):
        if fname.lower().endswith(".mp4"):
            candidates.append(os.path.join(REFERENCE_DIR, fname))
    candidates.sort()
    return candidates[0] if candidates else None


def upload_file_resumable(video_path):
    """Upload the COMPLETE video via the resumable upload protocol.

    Step 1: POST to /upload/v1beta/files?key= with X-Goog-Upload-Protocol: resumable
            and X-Goog-Upload-Command: start -> extract X-Goog-Upload-URL header.
    Step 2: POST the file bytes to that URL with X-Goog-Upload-Command: upload, final.
    """
    mime = mime_for(video_path)
    file_size = os.path.getsize(video_path)
    display_name = os.path.basename(video_path)
    api_key = os.environ.get("GEMINI_API_KEY", "")

    # Step 1 — initiate the resumable session
    meta = json.dumps({"file": {"display_name": display_name}}).encode("utf-8")
    _, headers, _ = request(
        "POST",
        f"{UPLOAD_BASE}?key={api_key}",
        data=meta,
        headers={
            "Content-Type": "application/json",
            "X-Goog-Upload-Protocol": "resumable",
            "X-Goog-Upload-Command": "start",
            "X-Goog-Upload-Header": f"Content-Type: {mime}",
            "X-Goog-Upload-Content-Length": str(file_size),
        },
        timeout=120,
    )
    upload_url = headers.get("X-Goog-Upload-URL")
    if not upload_url:
        raise RuntimeError("resumable upload start returned no X-Goog-Upload-URL header")

    # Step 2 — upload the complete file bytes and finalize
    with open(video_path, "rb") as fh:
        body = fh.read()
    _, _, raw = request(
        "POST",
        upload_url,
        data=body,
        headers={
            "Content-Type": mime,
            "Content-Length": str(file_size),
            "X-Goog-Upload-Command": "upload, final",
            "X-Goog-Upload-Offset": "0",
        },
        timeout=300,
    )
    payload = json.loads(raw)
    return payload.get("file", payload)


def wait_until_active(file_obj):
    file_id = file_obj["name"].split("/")[-1]
    deadline = time.time() + POLL_TIMEOUT
    while True:
        _, _, raw = request("GET", f"{API_BASE}/files/{file_id}")
        payload = json.loads(raw)
        state = payload.get("state")
        print(f"  file state: {state}")
        if state == "ACTIVE":
            return payload
        if state in ("FAILED", "EXPIRED"):
            raise RuntimeError(f"file {file_id} reached terminal state: {state}")
        if time.time() > deadline:
            raise TimeoutError(f"file {file_id} did not become ACTIVE in time")
        time.sleep(POLL_INTERVAL)


def analyze_video(file_obj, mime):
    prompt = BLUEPRINT_PROMPT
    payload = {
        "contents": [
            {
                "parts": [
                    {"fileData": {"fileUri": file_obj["name"], "mimeType": mime}},
                    {"text": prompt},
                ]
            }
        ],
        "generationConfig": {"mediaResolution": "MEDIA_RESOLUTION_LOW"},
    }

    _, _, raw = request(
        "POST",
        f"{API_BASE}/models/{MODEL}:generateContent",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        timeout=300,
    )
    result = json.loads(raw)
    try:
        return result["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError) as exc:
        raise RuntimeError(
            f"unexpected generateContent response: {raw.decode('utf-8', 'replace')}"
        ) from exc


def delete_file(file_obj):
    file_id = file_obj["name"].split("/")[-1]
    try:
        request("DELETE", f"{API_BASE}/files/{file_id}")
        print(f"  deleted remote file {file_id}")
    except Exception as exc:  # cleanup must not fail the whole run
        print(f"  warning: could not delete remote file {file_id}: {exc}")


def main(argv):
    load_env()
    if not os.environ.get("GEMINI_API_KEY"):
        print("Error: GEMINI_API_KEY not found in .env", file=sys.stderr)
        return 2

    video_path = find_reference_video()
    if not video_path:
        print(f"Error: no .mp4 found inside {REFERENCE_DIR}/", file=sys.stderr)
        return 2

    mime = mime_for(video_path)
    print(f"Found reference video: {video_path} ({mime})")
    print(f"Uploading COMPLETE video to Gemini Files API (resumable protocol) ...")
    file_obj = upload_file_resumable(video_path)
    print(f"  uploaded: {file_obj.get('name')} state={file_obj.get('state')}")

    file_obj = wait_until_active(file_obj)

    print(f"Analyzing with {MODEL} (mediaResolution=MEDIA_RESOLUTION_LOW) ...")
    blueprint = analyze_video(file_obj, mime)

    delete_file(file_obj)

    with open(OUT_PATH, "w", encoding="utf-8") as fh:
        fh.write("# Style Blueprint\n\n")
        fh.write(f"Source video: {os.path.abspath(video_path)}\n\n")
        fh.write(blueprint)
        fh.write("\n")
    print(f"Saved {OUT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
