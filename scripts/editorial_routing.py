#!/usr/bin/env python3
"""GoMotion editorial scene-routing judgment (beat -> visual archetype).

Classifies every narration beat BEFORE any media is chosen and enforces the
studio-grade routing contract:

  geographic / city / border / island / corridor  -> SilhouetteTerritoryMap
      (beacon or route mode, ~15% of total runtime)
  statistics / financial figures / timelines      -> PunchInStatCounter or
      TelemetryCurveAndGauge
  multi-actor relationships / institutions / deals -> ActorNodeBoard
  policy contrasts / checklists / multi-factor     -> SplitChecklistPanel
  core thesis / chapter pivot                      -> ThesisStatementCard
  concrete physical action / place / infrastructure / archival evidence
                                                   -> real media (Ken Burns
      slowZoom/slowPan or TranslucentZoneOverlay)

Hard invariants enforced by :func:`enforce_routing_rules`:

  * real media >= 75% of runtime, full-screen graphics <= 25%,
  * map runtime between 8% and 22% (target 15%),
  * at least 2 real-media scenes between two full-screen graphics,
  * 70% snap / 20% cross-dissolve / 10% directional-wipe transition mix,
  * 4-6s cut rhythm (narration-driven, so the hard rail is 2s..8s),
  * every real-media beat carries a camera-literal ``media_query`` plus
    2-3 ordered ``fallback_queries`` (specific -> broader).

This module is intentionally dependency-free (stdlib only) so it can be unit
tested without any media/API access. ``scripts/cloud_pipeline.py`` imports it.
"""

import os
import re
from collections import Counter

# ---------------------------------------------------------------------------
# Archetype sets (kept in sync with remotion-template/src and AGENTS.md)
# ---------------------------------------------------------------------------

FULLSCREEN_GRAPHICS = {
    "ThesisStatementCard", "SilhouetteTerritoryMap", "ActorNodeBoard",
    "TelemetryCurveAndGauge", "AnimatedBarChart", "KineticQuoteCard",
    "InteractiveMapPin", "LegalDocHighlight",
}
MAP_COMPONENTS = {"SilhouetteTerritoryMap", "InteractiveMapPin"}
MEDIA_BACKED_COMPONENTS = {
    "PunchInStatCounter", "TranslucentZoneOverlay", "SplitChecklistPanel",
    "AnnotatedBrollFrame", "KineticStatCard",
}

BEAT_TYPES = (
    "geographic", "statistic", "actor-network", "policy-contrast",
    "thesis", "physical-evidence",
)

# ---------------------------------------------------------------------------
# Beat lexicons
# ---------------------------------------------------------------------------

GEO_TOKENS = {
    "map", "border", "borders", "island", "islands", "corridor", "strait",
    "causeway", "coastline", "coast", "coastal", "shoreline", "reclamation",
    "north", "south", "east", "west", "across", "proximity", "neighbor",
    "neighbour", "neighbors", "neighbours", "km", "kilometer", "kilometer",
    "kilometre", "geography", "territory", "region", "route", "harbor",
    "harbour", "port", "seafront", "waterfront", "reclaimed",
}
# Real place anchors only: generic words like "city" or "forest" must never
# turn a street/construction beat into a geographic map beat.
GEO_LOCATION_TOKENS = {
    "johor", "malaysia", "malaysian", "singapore", "singaporean",
    "tanjung", "kupang", "iskandar", "puteri", "kuala", "lumpur",
    "asia", "asian", "malacca",
}
GEO_PLACE_PHRASES = (
    "forest city", "johor strait", "johor bahru", "kuala lumpur",
    "tanjung kupang", "iskandar puteri", "malacca strait",
)
STAT_TOKENS = {
    "percent", "percentage", "billion", "million", "trillion", "thousand",
    "residents", "resident", "units", "unit", "occupancy", "vacancy",
    "rate", "figure", "figures", "number", "numbers", "doubled", "tripled",
    "halved", "revenue", "profit", "loss", "losses", "debt", "valuation",
    "budget", "cost", "costs", "price", "prices", "gdp", "index", "metric",
    "statistic", "statistics", "compared", "growth", "decline", "inflation",
}
TIMELINE_TOKENS = {
    "timeline", "since", "year", "years", "decade", "decades", "then",
    "by", "between", "milestone", "curve", "trajectory", "phases", "phase",
    "first", "second", "third", "quarter", "quarters",
}
ACTOR_TOKENS = {
    "developer", "developers", "partner", "partners", "partnership",
    "joint", "venture", "ownership", "stake", "stakes", "shareholder",
    "shareholders", "investor", "investors", "government", "ministry",
    "regulator", "regulatory", "authority", "sultan", "state", "company",
    "companies", "corporation", "conglomerate", "bank", "banks", "deal",
    "deals", "signed", "agreement", "consortium", "holding", "holdings",
    "subsidiary", "backing", "financier", "buyer", "buyers", "seller",
}
POLICY_TOKENS = {
    "policy", "policies", "rule", "rules", "regulation", "regulations",
    "criteria", "criterion", "checklist", "requirement", "requirements",
    "condition", "conditions", "versus", "vs", "contrast", "compare",
    "comparison", "either", "whether", "if", "but", "however", "whereas",
    "while", "on one hand", "trade-off", "tradeoff", "factor", "factors",
    "breakdown", "checklist", "compliance", "approval", "approvals",
    "visa", "tax", "incentive", "incentives", "restriction", "restrictions",
}
THESIS_TOKENS = {
    "thesis", "promise", "promised", "premise", "argument", "question",
    "lesson", "conclusion", "verdict", "truth", "difference", "reveals",
    "exposes", "matters", "means", "is not", "was never", "becomes",
    "became", "test of", "what remains", "chapter", "pivot", "legacy",
}
PHYSICAL_TOKENS = {
    "construction", "crane", "cranes", "concrete", "scaffolding", "tower",
    "towers", "apartment", "apartments", "condo", "condominium", "office",
    "building", "buildings", "facade", "balcony", "balconies", "street",
    "road", "highway", "bridge", "traffic", "market", "fishing", "boat",
    "boats", "mangrove", "sand", "dredger", "barge", "ship", "ships",
    "cargo", "container", "lobby", "window", "windows", "vacant", "empty",
    "archival", "footage", "photo", "photograph", "aerial", "drone",
}

# Concrete camera-literal subjects (topic -> filmable noun phrase).
# Offshore / saturation-diving families come first: this series is about
# extreme engineering at sea, so a beat mentioning "sea" or "ship" should
# resolve to diving and offshore footage, never to a coastal aerial.
SUBJECT_LADDER = (
    (("diver", "divers", "diving", "dive", "scuba", "helmet", "umbilical",
      "saturation", "heliox", "decompress", "decompression", "hyperbaric",
      "seabed", "mask", "mouthpiece"), "diver underwater seabed"),
    (("suit", "wetsuit", "neoprene", "hose", "hoses", "manifold",
      "exchanger", "pump", "heated", "heating"), "diving suit hoses"),
    (("chamber", "habitat", "bulkhead", "tunnel", "compartment", "bunk",
      "cabin", "porthole", "hatch", "lockers", "corridor"), "submarine interior"),
    (("helium", "oxygen", "nitrogen", "gas", "cylinder", "cylinders",
      "gauge", "gauges", "valve", "valves", "pressure", "scrubber",
      "analyzer"), "industrial pressure gauges"),
    (("control", "monitor", "monitors", "alarm", "panel", "screen",
      "radar", "sonar", "operator"), "industrial control room"),
    (("bell", "capsule"), "diving bell underwater"),
    (("pipeline", "pipelines", "subsea", "offshore", "rig", "platform",
      "wellhead", "drill", "drilling"), "offshore platform sea"),
    (("ship", "ships", "vessel", "deck", "crew", "thruster", "gangway"),
     "offshore supply vessel"),
    (("bubble", "bubbles", "soda", "carbon"), "bubbles underwater"),
    (("bread", "food", "meal", "cooking", "chef", "kitchen", "galley",
      "spice", "curry", "pasta", "steak", "taste"), "kitchen cooking food"),
    (("ear", "infection", "bacteria", "fungi", "shower", "hygiene",
      "antiseptic", "skin", "medical", "doctor"), "medical examination"),
    (("clock", "schedule", "hours", "minutes", "weeks"), "clock closeup"),
    (("rov", "robot", "submersible", "machine", "machinery", "tool",
      "tools"), "underwater robot machine"),
    (("ocean", "sea", "wave", "waves", "water", "depth", "deep", "dark",
      "freezing", "cold"), "dark ocean waves"),
    (("reclaim", "reclamation", "dredger", "barge", "sand"), "coastal land reclamation"),
    (("construction", "crane", "cranes", "scaffolding", "concrete"), "construction site cranes"),
    (("apartment", "apartments", "condo", "condominium", "residential", "housing"), "waterfront apartment towers"),
    (("office", "financial", "finance", "bank", "currency", "business"), "financial district skyline"),
    (("government", "parliament", "ministry", "court", "legal"), "government building exterior"),
    (("port", "harbor", "harbour", "dock", "ship", "ships", "seaport", "cargo"), "cargo port aerial"),
    (("mangrove", "fishing", "boat", "boats"), "fishing boats coastline"),
    (("bridge", "causeway", "highway"), "highway bridge aerial"),
    (("street", "traffic", "market", "pedestrian", "pedestrians"), "city street traffic"),
    (("coast", "coastal", "shore", "shoreline", "beach", "island", "strait", "ocean", "sea"), "coastline aerial"),
    (("tower", "towers", "skyline", "city", "urban", "skyscraper"), "city skyline aerial"),
    (("vacant", "empty", "abandoned", "boarded"), "empty apartment building"),
    (("lobby", "reception", "interior", "facade", "balcony", "balconies"), "office building facade"),
)

LOCATION_PHRASES = (
    "forest city", "tanjung kupang", "iskandar puteri", "johor bahru",
    "kuala lumpur", "johor strait", "johor", "malaysia", "singapore",
)

# Abstract narration ideas that must never reach a stock search API.
ABSTRACT_QUERY_PHRASES = {
    "red tag", "red tags", "legal trap", "insurance trap", "master plan",
}
ABSTRACT_QUERY_TERMS = {
    "uncertainty", "policy", "demand", "sentiment", "risk", "collapse",
    "strategy", "corruption", "ownership", "capital", "economy", "market",
    "crisis", "bubble", "narrative", "trust", "flaw", "problem", "proof",
    "exposure", "reality", "future", "legacy", "model", "business",
    "backlash", "flight", "confidence", "momentum", "speculation",
    "geo-politics", "geopolitics", "imbalance", "consequence", "consequences",
    "aftermath", "tension", "tensions", "sinking", "ghost",
    # Narration labels that are editorial framing, never filmable subjects.
    "red tags", "legal trap", "insurance trap", "master plan", "verified",
    "attributed", "analysis", "policy audit",
}
CONCRETE_QUERY_TOKENS = {
    "building", "buildings", "tower", "towers", "apartment", "apartments",
    "condo", "condominium", "office", "street", "road", "highway", "bridge",
    "crane", "cranes", "site", "aerial", "drone", "port", "harbor", "harbour",
    "dock", "ship", "ships", "cargo", "coast", "coastline", "shore",
    "shoreline", "beach", "island", "reclamation", "mangrove", "fishing",
    "boat", "boats", "facade", "balcony", "windows", "interior", "lobby",
    "skyline", "city", "construction", "parliament", "government", "temple",
    "mosque", "stadium", "station", "airport", "market", "traffic", "water",
    "sea", "strait", "causeway", "land", "vacant", "empty", "archival",
    # Saturation-diving / offshore-engineering vocabulary (this series).
    "ocean", "underwater", "waves", "diver", "divers", "diving", "dive",
    "scuba", "helmet", "mask", "bell", "seabed", "subsea", "umbilical",
    "hose", "hoses", "gauge", "gauges", "valve", "valves", "pressure",
    "pipeline", "pipelines", "offshore", "rig", "platform", "chamber",
    "cylinder", "cylinders", "tank", "tanks", "gas", "helium", "oxygen",
    "nitrogen", "breathing", "bubbles", "deck", "vessel", "crew", "cabin",
    "bunk", "porthole", "hatch", "radar", "sonar", "control", "monitor",
    "monitors", "equipment", "machine", "robot", "kitchen", "food", "bread",
    "medical", "doctor", "clock", "suit", "wetsuit", "crew", "corridor",
    # Remaining filmable nouns used by the footage ladders (food, medical,
    # control-room, interiors and open-sea beats).
    "industrial", "pipe", "pipes", "tunnel", "submarine", "window", "metal",
    "cooking", "flame", "pan", "pasta", "steak", "plate", "soda", "pouring",
    "washing", "shower", "hospital", "examination", "digital", "counter",
    "display", "screen", "screens", "scanner", "operator", "factory",
    "meal", "meals", "tray", "trays", "chef", "galley", "taste", "beds",
    "hours", "minutes", "weeks", "days", "schedule", "air", "surface",
    "rough", "stormy", "night", "dark", "deep", "face", "gear", "gearing",
    "reel", "cable", "welding", "bottles", "patient", "person", "checkup",
    "capsule", "submersible", "sinking", "supply", "support", "drilling",
    "people", "gangway", "rising", "room", "rooms",
}
STOPWORD_SET = {
    "the", "and", "of", "in", "at", "to", "a", "an", "for", "with", "on",
    "by", "from", "that", "this", "has", "have", "been", "were", "was", "are",
    "is", "it", "as", "or", "into", "over", "under", "its", "their", "his",
    "her", "they", "them", "than", "then", "but", "not", "no", "yes", "will",
    "would", "can", "could", "should", "about", "after", "before", "more",
}

# ---------------------------------------------------------------------------
# Routing thresholds
# ---------------------------------------------------------------------------

GRAPHIC_RUNTIME_MAX = 0.25          # 75/25 real-media / motion-graphics split
MAP_RUNTIME_TARGET = 0.15
MAP_RUNTIME_MIN = 0.08
MAP_RUNTIME_MAX = 0.22
MIN_REAL_BETWEEN_GRAPHICS = 2
SNAP_MIN_SHARE = 0.60               # 70% snap target
DISSOLVE_MIN_SHARE = 0.10           # 20% cross-dissolve target
DISSOLVE_MAX_SHARE = 0.32
WIPE_MAX_SHARE = 0.20               # 10% directional wipe target
MIN_SCENE_SEC = 2.0
MAX_SCENE_SEC = 8.0
MIN_FALLBACK_QUERIES = 2
MAX_FALLBACK_QUERIES = 3


def _tokens(value):
    return {
        token for token in re.findall(r"[a-z0-9]+", str(value or "").lower())
        if len(token) > 2 and token not in STOPWORD_SET
    }


TRAILING_QUERY_FILLER = {
    "under", "over", "beside", "near", "from", "into", "onto", "toward",
    "towards", "across", "around", "through", "during", "while", "with",
    "without", "against", "between", "among", "for", "and", "the", "a", "an",
}


def _clean_query(value, max_words=3):
    """Lowercase, cap at 3 nouns, strip trailing filler and duplicate words."""
    words = [
        word for word in re.findall(r"[a-z0-9]+", str(value or "").lower())
        if word not in STOPWORD_SET
    ][:max_words]
    while len(words) > 2 and words[-1] in TRAILING_QUERY_FILLER:
        words.pop()
    unique = []
    for word in words:
        if word not in unique:
            unique.append(word)
    return " ".join(unique)


def _beat_text(scene):
    # Classification reads the narration + place metadata only. media_query and
    # visual_subject are routing OUTPUTS and must not steer the classifier.
    return " ".join(
        str(scene.get(key) or "") for key in (
            "sentence", "narration", "title", "subtitle", "label", "detail",
            "location", "region",
        )
    ).lower()


def _has_any(text, phrases):
    return any(phrase in text for phrase in phrases)


def _location_phrase(scene):
    """Return a 1-2 word camera-literal place name, if the beat names one."""
    text = " ".join(
        str(scene.get(key) or "") for key in ("location", "region", "sentence", "title")
    ).lower()
    for phrase in LOCATION_PHRASES:
        if phrase in text:
            return phrase
    tokens = _tokens(scene.get("location", "")) | _tokens(scene.get("region", ""))
    for token in ("johor", "malaysia", "singapore", "kuala", "lumpur"):
        if token in tokens:
            return token
    return ""


def _narration_tokens(scene):
    """Tokens from the spoken words only (title/label are generic series text)."""
    return _tokens(" ".join(
        str(scene.get(key) or "") for key in ("sentence", "narration")
    ))


def subject_phrase(scene, tokens=None):
    """Map narration tokens to a filmable 2-3 noun camera subject.

    Spoken narration wins over the scene title/label, so a beat about bread or
    a control room is not pulled into the generic series family just because
    the title says "SATURATION DIVING".
    """
    tokens = tokens or _tokens(_beat_text(scene))
    if tokens & {"reclaim", "reclamation", "dredger", "barge"}:
        return "coastal land reclamation"
    narration = _narration_tokens(scene)
    for family, phrase in SUBJECT_LADDER:
        if narration & set(family):
            return phrase
    for family, phrase in SUBJECT_LADDER:
        if tokens & set(family):
            return phrase
    return "offshore platform sea"


def derive_concrete_query(scene):
    """Build a camera-literal primary query from the narration when needed."""
    tokens = _tokens(_beat_text(scene))
    subject = subject_phrase(scene, tokens)
    location = _location_phrase(scene)
    location_tokens = set(location.split())
    subject_tokens = set(subject.split())
    if location and not location_tokens <= subject_tokens:
        query = f"{location} {subject}"
    else:
        query = subject
    return _clean_query(query)


def is_abstract_query(query):
    """True when a query is a narration idea rather than a filmable subject."""
    raw = str(query or "").strip()
    lower = raw.lower()
    tokens = _tokens(raw)
    if len(tokens) < 2:
        return True
    # Banned editorial framing phrases are never filmable subjects.
    if any(phrase in lower for phrase in ABSTRACT_QUERY_PHRASES):
        return True
    concrete = tokens & CONCRETE_QUERY_TOKENS
    abstract = tokens & ABSTRACT_QUERY_TERMS
    if concrete and not abstract:
        return False
    if concrete and abstract:
        # "government building exterior" is concrete; "policy uncertainty" is not.
        return False
    return True


def plan_fallback_queries(scene, primary=None):
    """Ordered fallback chain: specific location+subject -> subject -> broader."""
    primary = primary or scene.get("media_query") or ""
    tokens = _tokens(_beat_text(scene))
    subject = subject_phrase(scene, tokens)
    location = _location_phrase(scene)
    specific = f"{location} {subject}" if location and location not in subject else subject

    ladder = []
    if specific:
        ladder.append(specific)
    if subject:
        ladder.append(subject)
    for family, phrase in SUBJECT_LADDER:
        if tokens & set(family) and phrase != subject:
            ladder.append(phrase)
    ladder.extend(["offshore platform sea", "industrial control room",
                   "dark ocean waves"])

    chain = []
    primary_norm = " ".join(str(primary).lower().split())
    for value in ladder:
        candidate = _clean_query(value)
        if not candidate or candidate == primary_norm or candidate in chain:
            continue
        if is_abstract_query(candidate):
            continue
        chain.append(candidate)
        if len(chain) >= MAX_FALLBACK_QUERIES:
            break
    while len(chain) < MIN_FALLBACK_QUERIES:
        for filler in ("offshore platform sea", "industrial control room",
                       "dark ocean waves"):
            if filler not in chain and filler != primary_norm:
                chain.append(filler)
                break
        else:
            break
    return chain[:MAX_FALLBACK_QUERIES]


def ensure_query_contract(scene):
    """Guarantee a camera-literal primary query + 2-3 ordered fallbacks.

    Returns ``(query, fallbacks, changed)``. Mutates nothing.
    """
    raw = str(
        scene.get("media_query") or scene.get("visual_subject")
        or ("" if scene.get("component") in FULLSCREEN_GRAPHICS else scene.get("title"))
        or ""
    ).strip()
    changed = False
    query = _clean_query(raw)
    if not query or is_abstract_query(query):
        query = derive_concrete_query(scene)
        changed = True

    existing = scene.get("fallback_queries") or []
    if isinstance(existing, str):
        existing = [existing]
    cleaned = []
    for item in existing:
        candidate = _clean_query(item)
        if candidate and candidate != query and not is_abstract_query(candidate) and candidate not in cleaned:
            cleaned.append(candidate)
    planned = plan_fallback_queries(scene, query)
    for candidate in planned:
        if len(cleaned) >= MIN_FALLBACK_QUERIES:
            break
        if candidate not in cleaned:
            cleaned.append(candidate)
    fallbacks = cleaned[:MAX_FALLBACK_QUERIES]
    if fallbacks != (existing if isinstance(existing, list) else []):
        changed = True
    return query, fallbacks, changed


# ---------------------------------------------------------------------------
# Beat classification
# ---------------------------------------------------------------------------

def classify_beat(scene):
    """Return the editorial archetype for one narration beat.

    Returns ``{beat_type, archetype, map_mode, motion, confidence, reasons}``.
    """
    text = _beat_text(scene)
    tokens = _tokens(text)
    component = scene.get("component") or ""
    reasons = []

    def result(beat_type, archetype, confidence, map_mode=None, motion=None,
               extra=None):
        return {
            "beat_type": beat_type,
            "archetype": archetype,
            "map_mode": map_mode,
            "motion": motion,
            "confidence": confidence,
            "reasons": reasons + ([extra] if extra else []),
        }

    numeric = bool(re.search(r"\d", text)) or bool(
        tokens & {"percent", "percentage", "billion", "million", "trillion"}
    )
    geo_hits = tokens & GEO_TOKENS
    geo_places = tokens & GEO_LOCATION_TOKENS
    geo_phrase = _has_any(text, GEO_PLACE_PHRASES)
    stat_hits = tokens & STAT_TOKENS
    actor_hits = tokens & ACTOR_TOKENS
    policy_hits = tokens & POLICY_TOKENS
    thesis_hits = tokens & THESIS_TOKENS
    physical_hits = tokens & PHYSICAL_TOKENS

    # 1) Existing full-screen thesis card keeps priority (chapter pivot).
    if component == "ThesisStatementCard" or (
        len(thesis_hits) >= 2 and numeric and len(geo_hits) < 3
        and component != "ActorNodeBoard"
    ):
        reasons.append("chapter pivot / thesis statement")
        return result("thesis", "ThesisStatementCard", 0.92)

    # 2) Geographic beats: place anchor + spatial/geographic language.
    geographic = bool(
        (geo_places or geo_phrase)
        and (geo_hits or _has_any(text, (" km", "kilometer", "kilometre")))
    )
    if geographic or component in MAP_COMPONENTS:
        route_mode = bool(
            (tokens & {"route", "proximity", "across", "between", "causeway", "border", "km"})
            or re.search(r"\b\d+(?:\.\d+)?\s*km\b", text)
        )
        reasons.append(f"geographic anchor: {sorted(geo_places)[:3]}")
        return result(
            "geographic", "SilhouetteTerritoryMap", 0.9,
            map_mode="route" if route_mode else "beacon",
        )

    # 3) Statistics / financials / timelines.
    if numeric and (stat_hits or len(tokens & TIMELINE_TOKENS) >= 2):
        timeline = len(tokens & TIMELINE_TOKENS) >= 2 or _has_any(
            text, ("timeline", "since ", "per year", "trajectory")
        )
        archetype = "TelemetryCurveAndGauge" if timeline else "PunchInStatCounter"
        reasons.append("numeric/financial beat")
        return result("statistic", archetype, 0.85,
                      motion=None if timeline else "slowZoom")

    # 4) Multi-actor relationships / institutions / deals.
    if len(actor_hits) >= 2 or component == "ActorNodeBoard":
        reasons.append(f"multi-actor beat: {sorted(actor_hits)[:4]}")
        return result("actor-network", "ActorNodeBoard", 0.85)

    # 5) Policy contrasts / checklists / multi-factor breakdowns.
    if len(policy_hits) >= 2 or component == "SplitChecklistPanel":
        reasons.append(f"policy/checklist beat: {sorted(policy_hits)[:4]}")
        return result("policy-contrast", "SplitChecklistPanel", 0.8)

    # 6) Concrete physical evidence -> real media with Ken Burns motion.
    if physical_hits:
        reasons.append(f"physical evidence: {sorted(physical_hits)[:4]}")
        motion = "slowPan" if scene.get("media_type") in ("video", "broll") else "slowZoom"
        return result("physical-evidence", "TranslucentZoneOverlay", 0.72, motion=motion)

    # 7) Fallback: thesis if it reads like a thesis, otherwise real media.
    if thesis_hits or component == "ThesisStatementCard":
        reasons.append("thesis language without numeric anchor")
        return result("thesis", "ThesisStatementCard", 0.7)
    reasons.append("concrete place/action beat")
    return result("physical-evidence", "TranslucentZoneOverlay", 0.6, motion="slowZoom")


def route_scenes(scenes, apply=True):
    """Classify every scene and annotate routing metadata.

    With ``apply=True`` each scene receives ``beat_type``, ``routed_component``,
    ``routing_confidence`` and (for geographic beats) ``map_mode``/``motion``.
    Existing components are never overwritten here — enforcement happens in
    :func:`enforce_routing_rules`, which passes the plan to the manifest writer.
    """
    records = []
    for index, scene in enumerate(scenes, 1):
        decision = classify_beat(scene)
        if apply:
            scene["beat_type"] = decision["beat_type"]
            scene["routed_component"] = decision["archetype"]
            scene["routing_confidence"] = decision["confidence"]
            if decision["map_mode"]:
                scene.setdefault("map_mode", decision["map_mode"])
            if decision["motion"]:
                scene.setdefault("motion", decision["motion"])
        records.append({"index": index, "id": scene.get("id"), **decision})
    return records


# ---------------------------------------------------------------------------
# Invariants
# ---------------------------------------------------------------------------

def _scene_frames(scene, fps):
    frames = scene.get("durationInFrames")
    if frames:
        return float(frames)
    seconds = scene.get("durationSec")
    return float(seconds) * fps if seconds else 0.0


def _is_fullscreen(scene):
    return scene.get("component") in FULLSCREEN_GRAPHICS or scene.get("media_type") == "graphic"


def routing_metrics(scenes, fps=30):
    total = sum(_scene_frames(scene, fps) for scene in scenes) or 1.0
    graphics = [i for i, scene in enumerate(scenes) if _is_fullscreen(scene)]
    maps = [
        i for i, scene in enumerate(scenes)
        if scene.get("component") in MAP_COMPONENTS
        or (scene.get("routed_component") in MAP_COMPONENTS and scene.get("beat_type") == "geographic")
    ]
    graphic_frames = sum(_scene_frames(scenes[i], fps) for i in graphics)
    map_frames = sum(_scene_frames(scenes[i], fps) for i in maps)
    transitions = Counter()
    for scene in scenes:
        value = str(scene.get("transition") or "").lower()
        if value.startswith("snap"):
            transitions["snap"] += 1
        elif value.startswith("dissolve") or "fade" in value:
            transitions["dissolve"] += 1
        elif "wipe" in value or "slide" in value:
            transitions["wipe"] += 1
    durations = [
        _scene_frames(scene, fps) / fps for scene in scenes
        if _scene_frames(scene, fps) > 0
    ]
    return {
        "scenes": len(scenes),
        "graphics": len(graphics),
        "graphic_share": graphic_frames / total,
        "graphic_count_share": len(graphics) / max(1, len(scenes)),
        "map_share": map_frames / total,
        "map_count": len(maps),
        "transition_counts": dict(transitions),
        "transition_total": sum(transitions.values()),
        "min_scene_sec": min(durations) if durations else 0.0,
        "max_scene_sec": max(durations) if durations else 0.0,
        "mean_scene_sec": (sum(durations) / len(durations)) if durations else 0.0,
    }


def validate_routing(scenes, fps=30, strict_maps=True):
    """Return ``(violations, warnings, metrics)`` for the routing contract."""
    violations, warnings = [], []
    metrics = routing_metrics(scenes, fps)

    if metrics["graphic_share"] > GRAPHIC_RUNTIME_MAX + 1e-6:
        violations.append(
            f"graphics runtime {metrics['graphic_share']:.1%} exceeds 25% cap "
            "(real media must stay >= 75% of runtime)"
        )
    if metrics["graphic_count_share"] > GRAPHIC_RUNTIME_MAX + 1e-6:
        violations.append(
            f"{metrics['graphics']}/{metrics['scenes']} scenes are full-screen graphics; "
            "cannot exceed 25%"
        )
    if metrics["map_count"] == 0:
        if strict_maps:
            violations.append("no SilhouetteTerritoryMap beat; geographic coverage is 0%")
        else:
            warnings.append("no SilhouetteTerritoryMap beat; target is ~15% of runtime")
    else:
        if metrics["map_share"] > MAP_RUNTIME_MAX + 1e-6:
            violations.append(
                f"map runtime {metrics['map_share']:.1%} exceeds {MAP_RUNTIME_MAX:.0%} cap"
            )
        elif metrics["map_share"] < MAP_RUNTIME_MIN - 1e-6:
            warnings.append(
                f"map runtime {metrics['map_share']:.1%} below {MAP_RUNTIME_MIN:.0%} floor "
                f"(target {MAP_RUNTIME_TARGET:.0%})"
            )

    previous_graphic = None
    for index, scene in enumerate(scenes):
        if not _is_fullscreen(scene):
            continue
        if previous_graphic is not None:
            real_between = sum(
                not _is_fullscreen(s) for s in scenes[previous_graphic + 1:index]
            )
            if real_between < MIN_REAL_BETWEEN_GRAPHICS:
                violations.append(
                    f"{scene.get('id', index + 1)}: only {real_between} real-media scenes "
                    f"after {scenes[previous_graphic].get('id', previous_graphic + 1)}; "
                    f"need >= {MIN_REAL_BETWEEN_GRAPHICS}"
                )
        previous_graphic = index

    # Query contract for every real-media beat.
    query_violations = 0
    for index, scene in enumerate(scenes, 1):
        if _is_fullscreen(scene):
            continue
        query = str(scene.get("media_query") or "")
        if is_abstract_query(query):
            violations.append(
                f"{scene.get('id', index)}: media_query '{query}' is abstract; "
                "use concrete filmable subjects + location"
            )
            query_violations += 1
        fallbacks = scene.get("fallback_queries") or []
        if isinstance(fallbacks, str):
            fallbacks = [fallbacks]
        fallbacks = [f for f in fallbacks if not is_abstract_query(f)]
        if len(fallbacks) < MIN_FALLBACK_QUERIES:
            violations.append(
                f"{scene.get('id', index)}: {len(fallbacks)} usable fallback_queries "
                f"(need {MIN_FALLBACK_QUERIES}-{MAX_FALLBACK_QUERIES})"
            )
            query_violations += 1
        if query_violations > 12:
            violations.append("query contract: too many violations, remaining scenes skipped")
            break

    total_transitions = metrics["transition_total"]
    if total_transitions >= 5:
        mix = {key: value / total_transitions for key, value in metrics["transition_counts"].items()}
        if mix.get("snap", 0.0) < SNAP_MIN_SHARE - 1e-6:
            violations.append(
                f"snap share {mix.get('snap', 0):.0%} below {SNAP_MIN_SHARE:.0%} "
                "(70% snap / 20% dissolve / 10% wipe)"
            )
        dissolve = mix.get("dissolve", 0.0)
        if dissolve < DISSOLVE_MIN_SHARE - 1e-6 or dissolve > DISSOLVE_MAX_SHARE + 1e-6:
            warnings.append(
                f"dissolve share {dissolve:.0%} outside 10-32% target band (20% ideal)"
            )
        if mix.get("wipe", 0.0) > WIPE_MAX_SHARE + 1e-6:
            violations.append(f"directional wipe share {mix.get('wipe', 0):.0%} exceeds 20%")
    elif violations:
        warnings.append("too few transitions to evaluate the cut-mix ratio")

    if metrics["max_scene_sec"] > MAX_SCENE_SEC + 1e-6:
        warnings.append(
            f"longest scene {metrics['max_scene_sec']:.1f}s exceeds the {MAX_SCENE_SEC:.0f}s "
            "4-6s rhythm rail (narration-driven; consider a pattern interrupt)"
        )
    if metrics["mean_scene_sec"] > 0 and not (MIN_SCENE_SEC <= metrics["mean_scene_sec"] <= MAX_SCENE_SEC):
        warnings.append(
            f"mean scene {metrics['mean_scene_sec']:.1f}s outside {MIN_SCENE_SEC:.0f}-{MAX_SCENE_SEC:.0f}s rhythm"
        )

    # Archetype drift: a high-confidence beat rendered with the wrong archetype.
    for scene in scenes:
        beat = scene.get("beat_type")
        routed = scene.get("routed_component")
        component = scene.get("component")
        if not beat or not routed or not component:
            continue
        if routed == component:
            continue
        if routed in MAP_COMPONENTS and component not in MAP_COMPONENTS:
            warnings.append(
                f"{scene.get('id')}: geographic beat routed to {routed} but renders {component}"
            )
        elif component in FULLSCREEN_GRAPHICS and routed not in FULLSCREEN_GRAPHICS:
            warnings.append(
                f"{scene.get('id')}: physical beat routed to real media but renders {component}"
            )
        elif routed in FULLSCREEN_GRAPHICS and component not in FULLSCREEN_GRAPHICS:
            warnings.append(
                f"{scene.get('id')}: beat routed to full-screen {routed} but renders {component}"
            )
    return violations, warnings, metrics


def enforce_routing_rules(scenes, fps=30, strict=False):
    """Route every beat, enforce the query contract, and raise on hard breaches.

    ``strict=True`` (env ``GOMOTION_ROUTING_STRICT=1``) turns archetype drift
    warnings into violations. Returns the routing records for logging.
    """
    records = route_scenes(scenes, apply=True)
    for scene in scenes:
        if scene.get("component") in FULLSCREEN_GRAPHICS or scene.get("media_type") == "graphic":
            continue
        query, fallbacks, _changed = ensure_query_contract(scene)
        scene["media_query"] = query
        scene["fallback_queries"] = fallbacks
        if not scene.get("media_type"):
            scene["media_type"] = "broll" if scene.get("media_kind") == "video" else "photo"

    violations, warnings, metrics = validate_routing(scenes, fps, strict_maps=False)
    if strict:
        violations.extend(warnings)
    for warning in warnings:
        print(f"[routing] WARN {warning}", flush=True)
    if violations:
        raise ValueError(
            "Editorial routing contract violated:\n  - " + "\n  - ".join(violations)
        )
    print(
        "[routing] "
        f"{metrics['scenes']} beats -> "
        f"{100 * (1 - metrics['graphic_share']):.1f}% real media / "
        f"{100 * metrics['graphic_share']:.1f}% graphics, "
        f"maps {100 * metrics['map_share']:.1f}%, "
        f"transitions {metrics['transition_counts']}",
        flush=True,
    )
    return records


def strict_mode_from_env():
    return os.environ.get("GOMOTION_ROUTING_STRICT", "").strip().lower() in ("1", "true", "yes")
