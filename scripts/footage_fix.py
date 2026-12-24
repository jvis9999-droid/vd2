#!/usr/bin/env python3
"""Relevance repair for episode footage.

Takes build/footage_audit.json (what every panel actually shows vs what the
narration says) and rewrites ONLY the media_query / fallback_queries of the
flagged scenes with a 4-step ladder of camera-literal, subject-correct stock
searches, so the cloud prepare step fetches footage that belongs in this film.

Usage:
  python scripts/footage_fix.py plan      # ask Gemini for a family per flagged scene
  python scripts/footage_fix.py show      # print the resulting scene -> ladder table
  python scripts/footage_fix.py apply     # write project/manifest.json (backup first)
"""

import argparse
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "project" / "manifest.json"
AUDIT = ROOT / "build" / "footage_audit.json"
PLAN = ROOT / "build" / "footage_plan.json"
BACKUP = ROOT / "build" / "manifest_before_footage_fix.json"

MODEL = os.environ.get("GOMOTION_VISION_MODEL", "gemini-3-flash-preview")
URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent?key={}"

# Visual families: 1 primary + 3 ordered fallbacks (4 queries = MAX_QUERY_ATTEMPTS).
# Every entry is a filmable subject that exists as stock VIDEO on Pexels/Pixabay.
FAMILIES = {
    "diver_work": ["scuba diver underwater", "diver working seabed",
                   "underwater diver ocean", "scuba diving"],
    "diver_face": ["diver helmet underwater", "diving mask diver face",
                   "scuba diver close up", "diver underwater"],
    "bell": ["diving bell underwater", "submersible descending underwater",
             "underwater capsule sinking", "diving equipment underwater"],
    "chamber": ["submarine interior", "ship interior corridor",
                "industrial pipe tunnel interior", "metal corridor interior"],
    "control": ["control room monitors", "industrial control panel",
                "operator control room screens", "factory control room"],
    "gauge": ["pressure gauge dial", "industrial valves pipes",
              "gas meter closeup", "industrial pressure gauge"],
    "gas": ["gas cylinders industrial", "industrial gas tanks",
            "welding gas bottles", "compressed gas cylinders"],
    "rig": ["offshore oil platform", "oil rig ocean",
            "drilling platform sea", "offshore platform aerial"],
    "vessel": ["offshore supply vessel", "ship deck crane",
               "cargo ship ocean", "support vessel at sea"],
    "pipeline": ["underwater pipeline", "subsea pipeline",
                 "industrial pipeline pipes", "pipeline construction"],
    "suit": ["diver dry suit", "scuba wetsuit diver",
             "diving suit equipment", "diver gearing up"],
    "hose": ["diving hose reel", "industrial hoses",
             "cable reel ship deck", "coiled industrial hoses"],
    "bubbles": ["bubbles underwater", "air bubbles rising",
                "underwater bubbles stream", "water bubbles surface"],
    "darksea": ["dark ocean waves", "stormy sea aerial",
                "ocean at night", "rough sea surface"],
    "deck": ["ship deck crew work", "vessel deck equipment",
             "harbor ship deck", "boat deck at sea"],
    "kitchen": ["chef cooking kitchen", "restaurant kitchen cooking",
                "food preparation kitchen", "cooking flame pan"],
    "food": ["bread baking oven", "food tray meal",
             "pasta steak plate", "soda can pouring"],
    "medical": ["doctor examination patient", "medical checkup examination",
                "person washing shower", "hospital examination room"],
    "time": ["clock closeup ticking", "digital counter display",
             "time lapse clock", "control room screens"],
    "bunk": ["narrow bunk beds", "ship cabin interior",
             "small cabin bunk bed", "boat cabin interior"],
    "porthole": ["ship porthole window", "round window ocean view",
                 "submarine window", "boat window sea"],
    "radar": ["radar screen display", "sonar screen monitor",
              "green scanner screen", "monitor data display"],
    "rov": ["underwater rov robot", "remotely operated underwater vehicle",
            "underwater machine seabed", "deep sea equipment"],
    "heliox": ["breathing mask regulator", "gas mask breathing",
               "oxygen mask closeup", "diver breathing apparatus"],
    "exit": ["crew on ship deck", "workers deck vessel",
             "people boat deck", "ship gangway"],
}

FAMILY_HELP = {
    "diver_work": "a diver working underwater / on the seabed",
    "diver_face": "a diver's helmet, mask or face underwater",
    "bell": "a diving bell / capsule being lowered or hanging underwater",
    "chamber": "the interior of a narrow steel tube, corridor or pressure chamber",
    "control": "a control room with monitors, technicians and panels",
    "gauge": "pressure gauges, dials, valves and pipework",
    "gas": "high-pressure gas cylinders and manifolds",
    "rig": "an offshore oil/gas platform or drilling rig",
    "vessel": "a ship / diving support vessel at sea or its deck",
    "pipeline": "subsea or industrial pipelines",
    "suit": "diving suits, dry suits and diver equipment",
    "hose": "hoses, umbilicals, reels and heat exchangers",
    "bubbles": "bubbles rising through water",
    "darksea": "dark, cold, open ocean / sea surface",
    "deck": "ship deck operations",
    "kitchen": "a ship or restaurant kitchen, cooking",
    "food": "food, bread, drinks, meals",
    "medical": "medical / hygiene / examination",
    "time": "clocks, counters, long passing time, digital readouts",
    "bunk": "cramped sleeping quarters, bunks, lockers",
    "porthole": "a round porthole / small window",
    "radar": "radar / sonar / scanner screens",
    "rov": "underwater robots, ROVs, subsea machines",
    "heliox": "breathing apparatus, masks, gas mixtures",
    "exit": "crew stepping out / working on deck",
}


def log(msg):
    print(f"[footage-fix] {msg}", flush=True)


def load_env():
    for env_path in (ROOT / ".env", Path(r"C:\Users\iskan\.config\opencode\.env")):
        if not env_path.exists():
            continue
        for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and v and k not in os.environ:
                os.environ[k] = v


def keys():
    found = [os.environ.get(f"GEMINI_API_KEY_{i}", "").strip() for i in (1, 2, 3)]
    single = os.environ.get("GEMINI_API_KEY", "").strip()
    if single:
        found.append(single)
    return [k for k in dict.fromkeys(found) if k]


def gemini_json(prompt, ks, tries=8):
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.1,
            "maxOutputTokens": 16384,
            "thinkingConfig": {"thinkingBudget": 512},
        },
    }
    last = None
    for attempt in range(tries):
        key = ks[attempt % len(ks)]
        try:
            r = requests.post(URL.format(MODEL, key), json=body, timeout=180)
            if r.status_code in (429, 503):
                last = f"{r.status_code}"
                time.sleep(15 * (attempt + 1))
                continue
            r.raise_for_status()
            return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
        except Exception as exc:  # noqa: BLE001
            last = str(exc)[:300]
            time.sleep(4 * (attempt + 1))
    raise RuntimeError(f"Gemini call failed: {last}")


def flagged_scenes():
    audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    verdicts = {v["id"]: v for v in audit["verdicts"]}
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    out = []
    for idx, scene in enumerate(manifest["scenes"], 1):
        v = verdicts.get(scene.get("id"))
        if not v or v["verdict"] == "match":
            continue
        out.append({
            "index": idx,
            "id": scene.get("id"),
            "verdict": v["verdict"],
            "shows": v.get("shows", ""),
            "query": scene.get("media_query", ""),
            "narration": (scene.get("sentence") or "").strip(),
        })
    return out


PARTIAL = ROOT / "build" / "footage_plan_partial.json"


# ---------------------------------------------------------------------------
# Local (API-free) family assignment: narration keyword scoring.
# Used when Gemini quota is exhausted; deterministic and free.
# ---------------------------------------------------------------------------
# Order = priority: the first family with the strongest match wins ties.
FAMILY_KEYWORDS = [
    ("diver_face", ["helmet", "headlamp", "mouthpiece", "face mask", "mask"]),
    ("porthole", ["porthole", "acrylic"]),
    ("bell", ["diving bell", "the bell", "bell", "capsule", "moon pool",
              "bottom hatch"]),
    ("chamber", ["chamber", "habitat", "wet pot", "bulkhead", "compartment",
                 "bunks", "bunk", "lockers", "transfer tunnel", "living section",
                 "pressurized metal", "steel cylinder", "cylinder",
                 "hatch"]),
    ("control", ["control room", "monitors", "monitor", "gas analyzers",
                 "scrubber", "soda lime", "alarm", "alarms", "supervisors",
                 "control panel", "life-support technician", "technician",
                 "technicians", "engineers", "life support"]),
    ("gauge", ["gauge", "gauges", "valve", "valves", "manifold", "needle",
               "dial", "pressure"]),
    ("suit", ["hot-water suit", "hot water suit", "wetsuit", "neoprene",
              "scald", "boiler", "heated", "heat", "warmth", "hypothermia",
              "shivering", "temperature", "warm", "suit"]),
    ("hose", ["umbilical", "hose", "hoses", "heat exchanger", "pump", "kinks"]),
    ("kitchen", ["galley", "chef", "cooking", "frying", "seasoning", "garlic",
                 "chili", "curry", "kitchen", "flame"]),
    ("food", ["bread", "dough", "meals", "meal", "taste", "food", "pasta",
              "steak", "trays", "seasoned"]),
    ("medical", ["ear", "infection", "bacteria", "fungi", "shower",
                 "antiseptic", "hygiene", "skin", "medical"]),
    ("bubbles", ["bubbles", "bubble", "soda", "carbonated", "fizzy",
                 "carbon dioxide", "soda bottle", "expand into"]),
    ("time", ["clock", "days", "hours", "minutes", "schedule", "twenty-eight",
              "weeks", "paperbacks", "movies", "exercising", "day after day",
              "four straight weeks"]),
    ("rig", ["offshore", "rig", "semi-submersible", "byford", "drilling",
             "wellhead", "oil"]),
    ("pipeline", ["pipeline", "subsea", "fiber-optic", "wrench", "machinery"]),
    ("vessel", ["ship", "vessel", "deck", "thrusters", "crane", "steams",
                "gangway"]),
    ("rov", ["subsea machinery", "tools", "machine", "wrench"]),
    ("gas", ["helium", "heliox", "oxygen", "nitrogen", "breathing mix",
             "gas", "gases", "cylinders", "breath", "lungs"]),
    ("darksea", ["ocean", "sea", "black", "darkness", "freezing", "cold",
                 "water column", "north sea", "depth", "meters below"]),
    ("diver_work", ["diver", "divers", "diving", "seabed", "underwater",
                    "dive"]),
]


KEYWORD_MAP = dict(FAMILY_KEYWORDS)


def score_family(family, narration):
    """Score a family against the narration with word-boundary matching.

    Short keywords ("ear", "sea", "gas") must match whole words only, otherwise
    "heart"/"nearly"/"search" silently drag a beat into the wrong family.
    """
    text = narration.lower()
    score = 0
    for word in KEYWORD_MAP[family]:
        if " " in word:
            if word in text:
                score += 3
        elif re.search(rf"(?<![a-z]){re.escape(word)}(?![a-z])", text):
            score += 1
    return score


def assign_local(scenes):
    """Deterministic narration -> family assignment (no API calls)."""
    order = [name for name, _ in FAMILY_KEYWORDS]
    assignments = {}
    specific = [name for name in order if name != "diver_work"]
    for scene in scenes:
        narration = scene["narration"]
        best, best_score = "diver_work", 0
        for name in specific:
            score = score_family(name, narration)
            if score > best_score:
                best, best_score = name, score
        assignments[scene["id"]] = best
    return assignments


def plan_local():
    scenes = flagged_scenes()
    log(f"local keyword assignment for {len(scenes)} scenes (no API calls)")
    assignments = assign_local(scenes)
    PARTIAL.write_text(json.dumps(assignments, indent=2), encoding="utf-8")
    build_plan(assignments)
    show()


def build_plan(assignments):
    all_flagged = flagged_scenes()
    plan_rows = []
    for s in all_flagged:
        fam = assignments.get(s["id"])
        if not fam:
            fam = "diver_work"
            log(f"WARN {s['id']}: no family assigned, defaulting to diver_work")
        plan_rows.append({**s, "family": fam, "ladder": FAMILIES[fam]})
    PLAN.write_text(json.dumps(plan_rows, indent=2, ensure_ascii=False), encoding="utf-8")
    counts = {}
    for row in plan_rows:
        counts[row["family"]] = counts.get(row["family"], 0) + 1
    log(f"plan -> {PLAN}")
    log(f"family spread: {json.dumps(counts, sort_keys=True)}")


def plan():
    load_env()
    ks = keys()
    scenes = flagged_scenes()
    log(f"{len(scenes)} flagged scenes -> {len(FAMILIES)} visual families")

    # Resume: keep whatever a previous (possibly interrupted) run already assigned.
    assignments = {}
    if PARTIAL.is_file():
        assignments = json.loads(PARTIAL.read_text(encoding="utf-8"))
        log(f"resuming with {len(assignments)} assignments from a previous run")
    done = {s["id"] for s in scenes if s["id"] in assignments}
    scenes = [s for s in scenes if s["id"] not in done]
    log(f"{len(scenes)} scenes still need a family")

    catalog = "\n".join(f'- "{name}": {desc}' for name, desc in FAMILY_HELP.items())
    chunk_size = 55
    for start in range(0, len(scenes), chunk_size):
        chunk = scenes[start:start + chunk_size]
        lines = [
            "You are the footage editor for a documentary about commercial saturation "
            "diving (North Sea divers living 28 days inside a pressurised habitat at "
            "300 m, diving bells, heliox gas, hot-water suits, life-support control "
            "rooms, offshore support vessels, decompression).",
            "",
            "For each narration beat below, pick the ONE visual family whose footage "
            "would best support it. Only these families exist:",
            catalog,
            "",
            "Rules:",
            "- Pick the subject the viewer should SEE while this line is spoken.",
            "- Abstract ideas (biology, physics, feelings) map to the closest physical, "
            "filmable subject (e.g. gas laws -> gas cylinders or pressure gauges; "
            "bubbles in blood -> bubbles underwater; time passing -> clock).",
            "- Never pick a family that would show a city, beach, balloon or animal.",
            "",
            "SCENES:",
        ]
        for s in chunk:
            lines.append(f"{s['id']} | previously showed: {s['shows']} | narration: {s['narration']}")
        lines.append("")
        lines.append('Return ONLY JSON: {"assignments":[{"id":"scene-2","family":"diver_work"}],'
                     '"summary":"one sentence"}')
        data = gemini_json("\n".join(lines), ks)
        got = {a.get("family"): None for a in data.get("assignments", [])}
        for a in data.get("assignments", []):
            fam = a.get("family")
            if fam in FAMILIES:
                assignments[a.get("id")] = fam
        log(f"  chunk {start // chunk_size + 1}: {len(data.get('assignments', []))} assigned")
        PARTIAL.write_text(json.dumps(assignments, indent=2), encoding="utf-8")
        time.sleep(3)

    build_plan(assignments)
    show()


def show():
    rows = json.loads(PLAN.read_text(encoding="utf-8"))
    print(f"\n{'scene':<11}{'verdict':<9}{'family':<12}ladder")
    for r in rows:
        print(f"{r['id']:<11}{r['verdict']:<9}{r['family']:<12}{' > '.join(r['ladder'])}")


def apply():
    if not PLAN.is_file():
        sys.exit(f"no plan at {PLAN} - run `footage_fix.py plan` first")
    rows = {r["id"]: r for r in json.loads(PLAN.read_text(encoding="utf-8"))}
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if not BACKUP.is_file():
        shutil.copy2(MANIFEST, BACKUP)
        log(f"backup -> {BACKUP}")
    changed = 0
    for scene in manifest["scenes"]:
        row = rows.get(scene.get("id"))
        if not row:
            continue
        scene["media_query"] = row["ladder"][0]
        scene["fallback_queries"] = row["ladder"][1:]
        # Force a fresh remote fetch for this scene (cloud and local alike).
        scene["media"] = ""
        scene["poster"] = ""
        scene["media_source"] = "RE-FETCH PENDING"
        scene["media_query_used"] = ""
        changed += 1
    MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    log(f"rewrote queries for {changed} scenes -> {MANIFEST}")


def main():
    load_env()
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "plan-local", "show", "apply"])
    args = ap.parse_args()
    if args.cmd == "plan":
        plan()
    elif args.cmd == "plan-local":
        plan_local()
    elif args.cmd == "show":
        show()
    else:
        apply()


if __name__ == "__main__":
    main()
