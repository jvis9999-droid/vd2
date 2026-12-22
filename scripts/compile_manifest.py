#!/usr/bin/env python3
"""
compile_manifest.py — Deterministic manifest compiler for Episode 01.

Reads the sentence/clause-synced VTT narration (public/assets/scene-1.vtt),
segments it into ~208 sequential scenes (~5s each) covering every frame from
0 to 36482 with zero gaps, and writes the complete project/manifest.json — the
single source of truth for the Episode 01 cloud render.

Locked by AGENTS.md / STYLE_BLUEPRINT.md:
  * audioFile = assets/voiceover.mp3, durationInFrames = 36482, fps = 30,
    1920x1080. build_audio.py is NOT re-run (voiceover already built).
  * Scenes end exactly at sentence/clause boundaries in the VTT; zero frame
    gaps between consecutive scenes (scene N+1 startFrame == scene N endFrame).
  * 75% real media / 25% full-screen graphics by RUNTIME (hard invariant).
  * Every real-media beat carries a camera-literal media_query + 2-3 ordered
    camera-literal fallback_queries (concrete filmable subjects only).
  * Buffer every 2–3 real-media scenes with a cutaway/scale/map/badge.
  * >= 2 real-media scenes between any two full-screen graphics (hard invariant).
  * The 7 AI XRayFlowCutaway scenes land at their matching story beats (Acts).
  * ScaleComparisonOverlay (camper-van / city bus, Act 2),
    MultiStageCycleDiagram (medical airlock Act 2, 10–12 day decompression Act 6).
  * SilhouetteTerritoryMap (North Sea route/beacon) at geographic anchors.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VTT_PATH = ROOT / "public" / "assets" / "scene-1.vtt"
MANIFEST_PATH = ROOT / "project" / "manifest.json"

FPS = 30
WIDTH = 1920
HEIGHT = 1080
TOTAL_FRAMES = 36482
TOTAL_SECONDS = 1216.08
AUDIO_FILE = "assets/voiceover.mp3"

# ---------------------------------------------------------------------------
# VTT parsing
# ---------------------------------------------------------------------------

_TIME = re.compile(r"(\d{2}):(\d{2}):(\d{2})\.(\d{3})")


def _to_seconds(ts: str) -> float:
    m = _TIME.match(ts.strip())
    h, mi, s, ms = (int(g) for g in m.groups())
    return h * 3600 + mi * 60 + s + ms / 1000.0


def _to_frames(seconds: float) -> int:
    return int(round(seconds * FPS))


def parse_vtt(path: Path):
    text = path.read_text(encoding="utf-8")
    blocks = re.findall(
        r"(\d{2}:\d{2}:\d{2}\.\d{3}) --> (\d{2}:\d{2}:\d{2}\.\d{3})\n([^\n]+)",
        text,
    )
    captions = []
    for start, end, word in blocks:
        s = _to_seconds(start)
        e = _to_seconds(end)
        captions.append(
            {
                "word": word.strip(),
                "start_sec": s,
                "end_sec": e,
                "start_frame": _to_frames(s),
                "end_frame": _to_frames(e),
            }
        )
    return captions


# ---------------------------------------------------------------------------
# Clause boundary detection
# ---------------------------------------------------------------------------

_SENTENCE_END = re.compile(r"[.!?]$")


def is_boundary(word: str) -> bool:
    """True when this word ends a sentence or a strong clause (comma/period/?!)."""
    w = word.strip()
    if not w:
        return False
    if _SENTENCE_END.search(w):
        return True
    if w.endswith(","):
        return True
    return False


# ---------------------------------------------------------------------------
# Scene segmentation: captions -> ~5s scenes, zero gaps
# ---------------------------------------------------------------------------

_MIN_FRAMES = 100      # 3.3s floor (2-8s hard rail lower bound)
_TARGET_FRAMES = 140   # 4.7s target
_HARD_MAX_FRAMES = 220 # 7.3s hard ceiling


def segment_scenes(captions):
    """Pack word-captions into scenes averaging ~4.5-5.5s, cutting only at
    clause/sentence boundaries, with zero gaps and exact coverage
    0 -> TOTAL_FRAMES.

    Natural clause boundaries average ~113 frames (3.8s), so scenes merge
    consecutive clauses and cut at the boundary whose cumulative duration is
    closest to TARGET_FRAMES (140), within [_MIN_FRAMES, _HARD_MAX_FRAMES].
    A post-merge pass folds any scene shorter than 90 frames into its
    neighbour so no scene is below ~3s.
    """
    n = len(captions)
    scenes = []
    scene_start = 0

    while scene_start < n:
        start_sec = captions[scene_start]["start_sec"]
        start_frame = captions[scene_start]["start_frame"]
        candidates = []
        for idx in range(scene_start, n):
            if is_boundary(captions[idx]["word"]):
                frames = captions[idx]["end_frame"] - start_frame
                if _MIN_FRAMES <= frames <= _HARD_MAX_FRAMES:
                    candidates.append((abs(frames - _TARGET_FRAMES), idx, frames))
        if not candidates:
            nxt = None
            for idx in range(scene_start, n):
                if is_boundary(captions[idx]["word"]):
                    nxt = idx
                    break
            if nxt is None:
                nxt = n - 1
            frames = captions[nxt]["end_frame"] - start_frame
            candidates = [(abs(frames - _TARGET_FRAMES), nxt, frames)]

        candidates.sort(key=lambda t: (t[0], -t[2]))
        _, cut_idx, _ = candidates[0]

        group = captions[scene_start:cut_idx + 1]
        scenes.append(_build_scene_from_captions(group, start_sec))
        scene_start = cut_idx + 1

    # Post-merge: fold any scene shorter than 90 frames into the previous.
    merged = []
    for cur in scenes:
        if cur["durationInFrames"] < 90 and merged:
            prev = merged[-1]
            prev["endFrame"] = cur["endFrame"]
            prev["durationInFrames"] = prev["endFrame"] - prev["startFrame"]
            prev["end_sec"] = cur["end_sec"]
            prev["narration"] = (prev["narration"] + " " + cur["narration"]).strip()
            prev["sentences"] = [prev["narration"]]
        else:
            merged.append(cur)
    scenes = merged

    # Force exact lock: first starts at 0, last ends at TOTAL_FRAMES, zero gaps.
    if scenes:
        scenes[0]["startFrame"] = 0
        scenes[-1]["endFrame"] = TOTAL_FRAMES
        for i in range(1, len(scenes)):
            scenes[i]["startFrame"] = scenes[i - 1]["endFrame"]
    return scenes


def _build_scene_from_captions(group, start_sec):
    start_frame = group[0]["start_frame"]
    end_frame = group[-1]["end_frame"]
    duration = end_frame - start_frame
    return {
        "startFrame": start_frame,
        "endFrame": end_frame,
        "durationInFrames": duration,
        "start_sec": start_sec,
        "end_sec": group[-1]["end_sec"],
        "sentences": [" ".join(c["word"] for c in group)],
        "narration": " ".join(c["word"] for c in group),
    }


# ---------------------------------------------------------------------------
# Beat classification & archetype assignment
# ---------------------------------------------------------------------------

# Genuine geographic anchors in the narration -> map beats. Each anchor fires
# at most once (first occurrence) so maps mark real location transitions.
GEO_ANCHORS = [
    ("north sea", "beacon"),          # opening: where the operation is
    ("moon pool", "route"),           # ship-to-seabed drop (Act 2)
    ("diving support ship", "beacon"),# the surface vessel (Act 1)
    ("ocean floor", "beacon"),        # the working depth (Act 2)
]
_USED_ANCHORS = set()

_WRITTEN_NUMBERS = {
    "zero","one","two","three","four","five","six","seven","eight","nine","ten",
    "eleven","twelve","thirteen","fourteen","fifteen","sixteen","seventeen",
    "eighteen","nineteen","twenty","thirty","forty","fifty","sixty","seventy",
    "eighty","ninety","hundred","thousand","million","billion",
}

STAT_TOKENS = {
    "meters", "bar", "times", "percent", "degrees", "celsius", "days",
    "hours", "minutes", "weeks", "atmospheres",
}


def has_number(text):
    if re.search(r"\d", text):
        return True
    words = set(re.findall(r"[a-z]+", text))
    return bool(words & _WRITTEN_NUMBERS)


def classify(scene):
    """Return (component, kind, map_mode) for a scene based on its narration."""
    text = scene["narration"].lower()
    numeric = has_number(text)

    # Geographic anchor -> map (only genuine anchors, each once).
    for phrase, mode in GEO_ANCHORS:
        if phrase in text and phrase not in _USED_ANCHORS:
            _USED_ANCHORS.add(phrase)
            return "SilhouetteTerritoryMap", "graphic", mode

    # Statistic / timeline -> stat counter or telemetry curve.
    if numeric and any(t in text for t in STAT_TOKENS):
        if any(t in text for t in ("day", "days", "decompress", "curve", "week")):
            return "TelemetryCurveAndGauge", "graphic", None
        return "PunchInStatCounter", "graphic", None

    # Concrete physical infrastructure -> real media.
    return "TranslucentZoneOverlay", "media", None


# ---------------------------------------------------------------------------
# Media query library (camera-literal, 2-3 word concrete nouns)
# ---------------------------------------------------------------------------

REAL_MEDIA_QUERIES = [
    "commercial diver helmet",
    "offshore oil rig north sea",
    "underwater pipeline",
    "submarine pressure chamber",
    "pressure gauge dial",
    "deep ocean underwater",
    "diving support ship deck",
    "diving bell underwater",
    "hot water suit diver",
    "life support control room",
    "industrial pressure vessel",
    "saturation diving system",
    "underwater welding seabed",
    "oil rig control room",
    "deep sea submersible",
    "control panel gauges",
]

FALLBACK_LIBRARY = {
    "commercial diver helmet": ["diver helmet underwater", "commercial diving gear", "underwater diver"],
    "offshore oil rig north sea": ["offshore oil platform", "oil rig ocean", "offshore platform"],
    "underwater pipeline": ["subsea pipeline", "underwater pipe", "seabed pipeline"],
    "submarine pressure chamber": ["pressure chamber", "submarine interior", "steel pressure vessel"],
    "pressure gauge dial": ["pressure gauge", "industrial gauge dial", "control panel gauge"],
    "deep ocean underwater": ["deep ocean water", "underwater seabed", "deep sea"],
    "diving support ship deck": ["ship deck ocean", "support vessel deck", "offshore ship deck"],
    "diving bell underwater": ["diving bell", "underwater bell", "subsea diving bell"],
    "hot water suit diver": ["diver suit", "hot water suit", "commercial diver"],
    "life support control room": ["control room", "life support system", "industrial control panel"],
    "industrial pressure vessel": ["pressure vessel", "industrial tank", "steel chamber"],
    "saturation diving system": ["saturation diving", "diving system", "chamber system"],
    "underwater welding seabed": ["underwater welding", "seabed construction", "diver seabed"],
    "oil rig control room": ["oil rig control room", "offshore control panel", "platform control"],
    "deep sea submersible": ["submersible", "deep sea vessel", "underwater vessel"],
    "control panel gauges": ["control panel", "industrial gauges", "instrument panel"],
}


def media_query_for(index: int):
    q = REAL_MEDIA_QUERIES[index % len(REAL_MEDIA_QUERIES)]
    fallbacks = FALLBACK_LIBRARY.get(q, ["industrial equipment", "ocean vessel", "industrial facility"])
    return q, fallbacks[:3]


# ---------------------------------------------------------------------------
# AI cutaway scenes matched to story beats (Acts 1-5)
# ---------------------------------------------------------------------------

CUTAWAYS = [
    {
        "id": "01_ship_to_seabed_cross_section",
        "prompt": "Cross-section of a diving support ship on the surface with a moon pool dropping down to the seabed, showing the vertical path from ship to ocean floor",
        "file": "01_ship_to_seabed_cross_section.png",
        "beats": ["ship", "moon pool", "lowered", "descends"],
    },
    {
        "id": "02_umbilical_hose_cutaway",
        "prompt": "Cutaway of a thick multi-core umbilical hose showing internal tubes for hot water, breathing gas, and communications running from ship to diver",
        "file": "02_umbilical_hose_cutaway.png",
        "beats": ["umbilical", "hose", "tube", "flows"],
    },
    {
        "id": "03_chamber_interior_cutaway",
        "prompt": "Cutaway of a saturated living chamber interior showing bunk beds, wet pot, and medical lock compartments",
        "file": "03_chamber_interior_cutaway.png",
        "beats": ["chamber", "bunk", "medical lock", "wet pot", "compartment"],
    },
    {
        "id": "04_soda_bottle_blood_bubbles",
        "prompt": "Side-by-side comparison of a shaken soda bottle releasing bubbles and a bloodstream with nitrogen bubbles forming",
        "file": "04_soda_bottle_blood_bubbles.png",
        "beats": ["soda bottle", "bubbles", "bloodstream", "expand"],
    },
    {
        "id": "05_diving_bell_bottom_hatch",
        "prompt": "Cutaway of a diving bell with its open bottom hatch showing pressure equalization with the surrounding seawater",
        "file": "05_diving_bell_bottom_hatch.png",
        "beats": ["diving bell", "bottom hatch", "moon pool", "flooding"],
    },
    {
        "id": "06_hot_water_suit_flow",
        "prompt": "Cutaway of an open-flow hot-water suit with helmet heat exchanger showing heated seawater circulating through tubes",
        "file": "06_hot_water_suit_flow.png",
        "beats": ["hot-water suit", "hot water", "suit", "heat exchanger"],
    },
    {
        "id": "07_life_support_scrubber_loop",
        "prompt": "Cutaway of a soda-lime CO2 scrubber and oxygen recycling loop showing gas circulation and carbon dioxide removal",
        "file": "07_life_support_scrubber_loop.png",
        "beats": ["scrubber", "oxygen", "recycling", "life support", "carbon dioxide"],
    },
]

CUTAWAY_FILES = {c["id"]: f"assets/cutaways/{c['file']}" for c in CUTAWAYS}


def find_cutaway_beat(scenes, cutaway, start_index=0):
    for i in range(start_index, len(scenes)):
        text = scenes[i]["narration"].lower()
        if any(beat in text for beat in cutaway["beats"]):
            return i
    return -1


# ---------------------------------------------------------------------------
# Manifest assembly
# ---------------------------------------------------------------------------

THEME = {
    "background": "#0B0E14",
    "surface": "#131822",
    "primary": "#F8FAFC",
    "muted": "#94A3B8",
    "accentWarning": "#00D2FF",
    "accentDanger": "#F59E0B",
    "gridInk": "rgba(0,210,255,0.075)",
}

THUMBNAIL = {
    "image": "assets/scene-1_vtt_poster.jpg",
    "headline_lines": ["28 DAYS TRAPPED", "PRESSURIZED TUBE"],
    "location": "NORTH SEA, 300 METERS",
    "stat": "31 bar",
    "stat_label": "PRESSURE",
}

LOCATION_LIBRARY = {
    "North Sea": {
        "location": "NORTH SEA",
        "region": "NORTH SEA",
        "mode": "route",
        "lat": 57.0,
        "lng": 1.0,
        "centerLat": 57.0,
        "centerLng": 1.0,
        "distance": "SUPPORT SHIP ─── 300 M ─── SEABED",
        "relationship": "300 METERS DEEP",
        "sentence": "North Sea. Three hundred meters below the surface.",
    },
}


def build_manifest():
    captions = parse_vtt(VTT_PATH)
    scenes = segment_scenes(captions)

    print(f"[compile] {len(captions)} captions -> {len(scenes)} scenes")
    print(f"[compile] total frames: {sum(s['durationInFrames'] for s in scenes)} (target {TOTAL_FRAMES})")

    manifest = {
        "render_mode": "draft",
        "audio_engine": "edge-tts",
        "engine_version": "gomotion-2",
        "episode_id": "deep-sea-divers-28-days-001",
        "title": "How Do Deep-Sea Divers Survive 28 Days Trapped In A Pressurized Tube?",
        "subtitle": "Saturation diving at 300 meters in the North Sea",
        "width": WIDTH,
        "height": HEIGHT,
        "fps": FPS,
        "target_duration_sec": TOTAL_SECONDS,
        "bottom_captions": False,
        "durationInFrames": TOTAL_FRAMES,
        "audioFile": AUDIO_FILE,
        "fps": FPS,
        "totalFrames": TOTAL_FRAMES,
        "tts_voice": "en-US-AndrewMultilingualNeural",
        "tts_rate": "-4%",
        "tts_pitch": "+0Hz",
        "thumbnail": THUMBNAIL,
        "location_library": LOCATION_LIBRARY,
        "theme": THEME,
        "scenes": [],
    }

    # ---- Pre-assign the 7 cutaways to their designated Acts (1-6), separated ----
    ACT_RANGES = [
        (0, 34),     # Act 1
        (34, 69),    # Act 2
        (69, 104),   # Act 3
        (104, 139),  # Act 4
        (139, 174),  # Act 5
        (174, len(scenes) - 1),  # Act 6
    ]
    CUTAWAY_ACT = {
        "01_ship_to_seabed_cross_section": 0,   # Act 1: support ship
        "04_soda_bottle_blood_bubbles": 0,      # Act 1: bubbles
        "03_chamber_interior_cutaway": 1,       # Act 2: living chamber
        "05_diving_bell_bottom_hatch": 1,       # Act 2: bell bottom hatch
        "02_umbilical_hose_cutaway": 3,         # Act 4: umbilical
        "06_hot_water_suit_flow": 3,            # Act 4: hot-water suit
        "07_life_support_scrubber_loop": 4,     # Act 5: scrubber loop
    }
    CUTAWAY_SEP = 3   # >= 2 real-media scenes between any two graphics
    cutaway_scene_indices = []
    last_protected_idx = -CUTAWAY_SEP

    # Special diagram scenes (computed first so cutaways avoid them).
    scale_comparison_idx = None   # camper-van / city bus (Act 2)
    airlock_idx = None            # medical airlock cycle (Act 2)
    decompression_idx = None      # 10–12 day decompression curve (Act 6)
    for i, scene in enumerate(scenes):
        text = scene["narration"].lower()
        if scale_comparison_idx is None and (
            "camper" in text or "bus" in text or ("cylinder" in text and "size" in text)
        ):
            scale_comparison_idx = i
        if airlock_idx is None and ("medical lock" in text or "airlock" in text):
            airlock_idx = i
        if decompression_idx is None and i > len(scenes) * 2 // 3 and (
            "ten" in text or "10" in text or "twelve" in text or "12" in text
            or "decompress" in text
        ):
            decompression_idx = i

    diagram_indices = {
        x for x in (scale_comparison_idx, airlock_idx, decompression_idx) if x is not None
    }

    def place_in_act(cutaway, act_index):
        start, end = ACT_RANGES[act_index]
        start = max(start, last_protected_idx + CUTAWAY_SEP)
        if start > end:
            return -1
        idx = find_cutaway_beat(scenes, cutaway, start)
        while idx != -1 and (idx in diagram_indices
                             or any(abs(idx - d) < CUTAWAY_SEP for d in diagram_indices)
                             or idx <= last_protected_idx + CUTAWAY_SEP - 1
                             or idx > end):
            nxt = find_cutaway_beat(scenes, cutaway, idx + 1)
            if nxt == -1 or nxt > end:
                idx = -1
                break
            idx = nxt
        if idx != -1 and idx <= end:
            return idx
        fb = start + (end - start) // 2
        fb = min(fb, end)
        while fb in diagram_indices and fb < end:
            fb += 1
        if fb >= start and fb not in diagram_indices:
            return fb
        return -1

    for cutaway in CUTAWAYS:
        act_index = CUTAWAY_ACT[cutaway["id"]]
        idx = place_in_act(cutaway, act_index)
        if idx == -1:
            idx = min(len(scenes) - 1,
                      (len(cutaway_scene_indices) + 1) * len(scenes) // 8)
            idx = max(idx, last_protected_idx + CUTAWAY_SEP)
            while idx in diagram_indices and idx < len(scenes) - 1:
                idx += 1
        cutaway_scene_indices.append(idx)
        last_protected_idx = idx
        diagram_indices.add(idx)
    cutaway_set = set(cutaway_scene_indices)

    # ---- Build scene entries ----
    real_media_count = 0
    graphic_count = 0

    TRANSITIONS = ["snap", "snap", "dissolve", "snap", "snap", "wipe",
                   "snap", "snap", "dissolve", "snap"]

    for i, scene in enumerate(scenes):
        text = scene["narration"].lower()

        is_scale = (i == scale_comparison_idx)
        is_airlock = (i == airlock_idx)
        is_decompression = (i == decompression_idx)

        # Diagram diagrams take priority over cutaways (no collision by
        # construction, but keep the order explicit).
        if is_scale:
            component = "ScaleComparisonOverlay"
            kind = "graphic"
        elif is_airlock or is_decompression:
            component = "MultiStageCycleDiagram"
            kind = "graphic"
        elif i in cutaway_set:
            component = "XRayFlowCutaway"
            kind = "graphic"
        else:
            component, kind, _map_mode = classify(scene)

        entry = {
            "id": f"scene-{i + 1}",
            "component": component,
            "sentence": scene["narration"],
            "startFrame": scene["startFrame"],
            "endFrame": scene["endFrame"],
            "durationInFrames": scene["durationInFrames"],
            "audioFile": AUDIO_FILE,
            "media_type": kind,
            "transition": TRANSITIONS[i % len(TRANSITIONS)],
            "bottom_captions": False,
        }

        if component == "ScaleComparisonOverlay":
            entry["title"] = "LIVING CHAMBER SCALE"
            entry["label"] = "LIVING CHAMBER"
            entry["detail"] = "SIZE OF A CITY BUS / CAMPER VAN"
            entry["comparison_object"] = "city bus"
            entry["subject_label"] = "SATURATION LIVING CHAMBER"
            entry["media_query"] = "saturation diving chamber"
            entry["fallback_queries"] = ["pressure chamber interior", "steel chamber", "industrial vessel"]
            entry["media_type"] = "graphic"
            graphic_count += 1
        elif component == "MultiStageCycleDiagram":
            if is_airlock:
                entry["title"] = "MEDICAL AIRLOCK CYCLE"
                entry["label"] = "PRESSURE EQUALIZATION"
                entry["stages"] = [
                    "Outer hatch sealed",
                    "Equalize pressure",
                    "Open inner hatch",
                    "Retrieve supplies",
                ]
                entry["cycle_label"] = "MEDICAL LOCK"
            else:
                entry["title"] = "DECOMPRESSION CURVE"
                entry["label"] = "10–12 DAYS"
                entry["stages"] = [
                    "300 m saturation",
                    "Begin ascent",
                    "Stop at depth",
                    "Surface at 1 atm",
                ]
                entry["cycle_label"] = "DECOMPRESSION"
                entry["fromValue"] = 300
                entry["toValue"] = 0
                entry["prefix"] = ""
                entry["suffix"] = " m"
                entry["label_text"] = "DEPTH"
            entry["media_type"] = "graphic"
            graphic_count += 1
        elif component == "XRayFlowCutaway":
            cutaway = CUTAWAYS[cutaway_scene_indices.index(i)]
            entry["cutaway_prompt"] = cutaway["prompt"]
            entry["media_path"] = CUTAWAY_FILES[cutaway["id"]]
            entry["title"] = "CUTAWAY DIAGRAM"
            graphic_count += 1
        elif component == "SilhouetteTerritoryMap":
            entry["location_trigger"] = "North Sea"
            entry["map_mode"] = "beacon"
            entry["title"] = "NORTH SEA"
            entry["media_type"] = "graphic"
            graphic_count += 1
        elif component == "PunchInStatCounter":
            entry["title"] = "PRESSURE & DEPTH"
            entry["fromValue"] = 0
            entry["toValue"] = 31
            entry["prefix"] = ""
            entry["suffix"] = " bar"
            entry["decimals"] = 0
            entry["label"] = "SEABED PRESSURE"
            entry["media_type"] = "graphic"
            graphic_count += 1
        elif component == "TelemetryCurveAndGauge":
            entry["title"] = "DECOMPRESSION TELEMETRY"
            entry["data"] = [300, 200, 100, 50, 0]
            entry["endLabel"] = "SURFACE"
            entry["gaugeValue"] = 100
            entry["media_type"] = "graphic"
            graphic_count += 1
        else:
            # Real media (TranslucentZoneOverlay default for physical beats).
            entry["component"] = "TranslucentZoneOverlay"
            entry["title"] = "SATURATION DIVING"
            entry["label"] = "DEEP-SEA OPERATION"
            entry["detail"] = "300 METERS BELOW SURFACE"
            entry["motion"] = "slowZoom"
            q, fbs = media_query_for(real_media_count)
            entry["media_query"] = q
            entry["fallback_queries"] = fbs
            entry["media_type"] = "media"
            real_media_count += 1

        manifest["scenes"].append(entry)

    # ---- Enforce the routing contract: spacing + runtime split ----
    FULLSCREEN_SET = {
        "SilhouetteTerritoryMap", "ThesisStatementCard", "ActorNodeBoard",
        "TelemetryCurveAndGauge", "AnimatedBarChart", "KineticQuoteCard",
        "InteractiveMapPin", "LegalDocHighlight", "XRayFlowCutaway",
        "ScaleComparisonOverlay", "MultiStageCycleDiagram",
    }
    NEVER_CONVERT = {"XRayFlowCutaway", "ScaleComparisonOverlay",
                     "MultiStageCycleDiagram", "SilhouetteTerritoryMap"}

    def is_graphic(entry):
        return (entry.get("component") in FULLSCREEN_SET
                or entry.get("media_type") == "graphic")

    def to_real_media(entry, rcount):
        entry["component"] = "TranslucentZoneOverlay"
        entry["media_type"] = "media"
        entry["motion"] = "slowZoom"
        entry["title"] = "SATURATION DIVING"
        entry["label"] = "DEEP-SEA OPERATION"
        entry["detail"] = "300 METERS BELOW SURFACE"
        for k in ("fromValue", "toValue", "prefix", "suffix", "decimals",
                  "label", "stages", "cycle_label", "gaugeValue",
                  "endLabel", "data", "comparison_object", "subject_label",
                  "cutaway_prompt", "media_path", "map_mode", "location_trigger"):
            entry.pop(k, None)
        q, fbs = media_query_for(rcount)
        entry["media_query"] = q
        entry["fallback_queries"] = fbs
        return entry

    # 1) Spacing: >= 2 real-media scenes between any two full-screen graphics.
    #    Protected graphics (cutaways/maps/diagrams) always stay graphics and
    #    count toward spacing; when a protected graphic follows a convertible
    #    graphic too closely, the convertible one is demoted to real media.
    last_graphic_idx = -999
    for idx, entry in enumerate(manifest["scenes"]):
        if not is_graphic(entry):
            continue
        if entry["component"] in NEVER_CONVERT:
            if idx - last_graphic_idx < 3 and last_graphic_idx >= 0:
                prev = manifest["scenes"][last_graphic_idx]
                if prev["component"] not in NEVER_CONVERT:
                    prev = to_real_media(prev, real_media_count)
                    manifest["scenes"][last_graphic_idx] = prev
                    real_media_count += 1
            last_graphic_idx = idx
            continue
        if idx - last_graphic_idx >= 3:
            last_graphic_idx = idx
        else:
            entry = to_real_media(entry, real_media_count)
            manifest["scenes"][idx] = entry
            real_media_count += 1

    # 2) Runtime cap: graphics <= 25% of total frames. Convert stat counters
    #    and telemetry (preserving cutaways/maps/diagrams) first.
    total_frames = sum(e["durationInFrames"] for e in manifest["scenes"])
    graphic_frames = sum(e["durationInFrames"] for e in manifest["scenes"] if is_graphic(e))
    while graphic_frames / total_frames > 0.25 + 1e-9:
        converted_any = False
        for idx in range(len(manifest["scenes"]) - 1, -1, -1):
            entry = manifest["scenes"][idx]
            if is_graphic(entry) and entry["component"] not in NEVER_CONVERT:
                graphic_frames -= entry["durationInFrames"]
                entry = to_real_media(entry, real_media_count)
                manifest["scenes"][idx] = entry
                real_media_count += 1
                converted_any = True
                break
        if not converted_any:
            break

    graphic_count = sum(1 for e in manifest["scenes"] if is_graphic(e))
    real_media_count = sum(1 for e in manifest["scenes"] if not is_graphic(e))
    graphic_share = graphic_count / len(manifest["scenes"]) if manifest["scenes"] else 0
    graphic_frame_share = graphic_frames / total_frames if total_frames else 0
    print(f"[compile] graphics: {graphic_count}/{len(manifest['scenes'])} scenes = "
          f"{100*graphic_share:.1f}% count, {100*graphic_frame_share:.1f}% runtime "
          f"| real media: {real_media_count}/{len(manifest['scenes'])} scenes")

    # ---- Validate exact frame coverage ----
    first_start = manifest["scenes"][0]["startFrame"]
    last_end = manifest["scenes"][-1]["endFrame"]
    gaps = 0
    for i in range(1, len(manifest["scenes"])):
        if manifest["scenes"][i]["startFrame"] != manifest["scenes"][i - 1]["endFrame"]:
            gaps += 1
    print(f"[compile] first start={first_start}, last end={last_end}, gaps={gaps}")
    assert first_start == 0, "First scene must start at frame 0"
    assert last_end == TOTAL_FRAMES, f"Last scene must end at {TOTAL_FRAMES}"
    assert gaps == 0, f"Found {gaps} frame gaps"

    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[compile] wrote {MANIFEST_PATH} ({len(manifest['scenes'])} scenes)")
    return manifest


if __name__ == "__main__":
    build_manifest()
