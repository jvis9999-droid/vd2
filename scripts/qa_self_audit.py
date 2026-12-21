#!/usr/bin/env python3
"""Autonomous 360p -> qa_grid.jpg vision self-audit loop (cloud-only rendering).

Never renders locally. The entire loop is:

  1. dispatch ``render.yml`` (360p, gzip+base64 ``manifest_gz_b64``),
  2. block on ``gh run watch <id> --exit-status``,
  3. download DRAFT_360p.mp4 + qa_grid.jpg + THUMBNAIL.png + ATTRIBUTION.txt
     into ./out/, then delete every remote Actions artifact (storage -> ~0 MB),
  4. audit every panel of qa_grid.jpg against its narration with a
     vision-capable model (Gemini 2.5 Flash),
  5. rewrite ONLY the weak scenes' media_query / fallback_queries,
  6. repeat up to 3 passes; never promote to 1080p until a pass is clean.

Usage:
  python scripts/qa_self_audit.py check             # local query-contract precheck
  python scripts/qa_self_audit.py audit --grid out/qa_grid.jpg
  python scripts/qa_self_audit.py run [--max-passes 3]
  python scripts/qa_self_audit.py promote           # gated 1080p render
  python scripts/qa_self_audit.py download --run-id <id>
"""

import argparse
import base64
import gzip
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from editorial_routing import (  # noqa: E402
    FULLSCREEN_GRAPHICS,
    ensure_query_contract,
    is_abstract_query,
    plan_fallback_queries,
)
from gomotion_pipeline import MEDIA_DIR  # noqa: E402,F401

MANIFEST = ROOT / "project" / "manifest.json"
OUT = ROOT / "out"
STATE = ROOT / "build" / "qa_audit_state.json"
GEMINI_MODEL = os.environ.get("GOMOTION_VISION_MODEL", "gemini-2.5-flash")
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent?key={}"
WORKFLOW = "render.yml"
ARTIFACTS = ("DRAFT_360p", "qa_grid", "THUMBNAIL", "ATTRIBUTION")
MAX_PASSES = 3


def log(message):
    print(f"[qa-audit] {message}", flush=True)


# ---------------------------------------------------------------------------
# gh helpers with retry / resume (PC-sleep / network-drop safe)
# ---------------------------------------------------------------------------

def gh(args, check=True, input_text=None, timeout=1800):
    result = subprocess.run(
        ["gh", *args], capture_output=True, text=True, input=input_text,
        timeout=timeout, encoding="utf-8", errors="replace",
    )
    if check and result.returncode != 0:
        raise RuntimeError(
            f"gh {' '.join(args)} failed ({result.returncode}): "
            f"{(result.stderr or result.stdout)[:1200]}"
        )
    return result


def gh_retry(args, *, retries=4, base_delay=5, timeout=1800, check=True,
             input_text=None, retryable_codes=None):
    """Run a `gh` command, retrying with backoff on transient failure.

    A network drop or PC sleep mid-`gh run watch`/`gh run download` is
    recoverable: we re-attempt the same command so an overnight disconnect
    does not lose the render run.
    """
    retryable_codes = retryable_codes or set()
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            result = subprocess.run(
                ["gh", *args], capture_output=True, text=True, input=input_text,
                timeout=timeout, encoding="utf-8", errors="replace",
            )
            if result.returncode == 0:
                return result
            last_err = RuntimeError(
                f"gh {' '.join(args)} failed ({result.returncode}): "
                f"{(result.stderr or result.stdout)[:1200]}"
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            last_err = exc
        if attempt < retries:
            delay = base_delay * attempt
            log(f"gh {' '.join(args)} attempt {attempt}/{retries} failed; "
                f"retrying in {delay}s")
            time.sleep(delay)
    if check:
        raise last_err
    return None


def run_status(slug, run_id):
    """Return the status/conclusion of a run via the API (works after reconnect)."""
    result = gh([
        "api", f"repos/{slug}/actions/runs/{run_id}",
        "--jq", "{status:.status, conclusion:.conclusion}",
    ], timeout=120)
    return json.loads(result.stdout)


def repo_slug():
    result = gh(["repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"])
    return result.stdout.strip()


def latest_run_id():
    result = gh([
        "run", "list", "--workflow", WORKFLOW, "--limit", "1",
        "--json", "databaseId", "-q", ".[0].databaseId",
    ])
    value = result.stdout.strip()
    return value or None


def trigger_render(manifest_path, quality="360p"):
    """Dispatch render.yml with the manifest as a gzip+base64 input (never committed)."""
    payload = base64.b64encode(gzip.compress(Path(manifest_path).read_bytes())).decode("ascii")
    slug = repo_slug()
    body = json.dumps({
        "ref": "main",
        "inputs": {"manifest_gz_b64": payload, "quality": quality},
    })
    gh([
        "api", "--method", "POST",
        f"repos/{slug}/actions/workflows/{WORKFLOW}/dispatches",
        "--input", "-",
    ], input_text=body, timeout=120)
    log(f"Dispatched {WORKFLOW} ({quality}); manifest payload {len(payload)} b64 chars")

    run_id = None
    for _ in range(24):  # up to ~2 minutes to surface the dispatched run
        time.sleep(5)
        run_id = latest_run_id()
        if run_id:
            break
    if not run_id:
        raise RuntimeError("could not locate the dispatched Actions run")
    log(f"Tracking run {run_id}")
    return run_id


def watch_run(run_id, timeout=5400):
    """Block on a cloud render run, retrying through network drops / PC sleep.

    If `gh run watch` is interrupted (e.g. the PC disconnects overnight), we
    re-check the run status via the API and resume watching once reconnected,
    so an overnight disconnect never loses track of an in-flight cloud render.
    """
    slug = repo_slug()
    log(f"Blocking on gh run watch {run_id} (cloud render + QA)")
    start = time.time()
    deadline = start + timeout
    while time.time() < deadline:
        try:
            gh_retry(
                ["run", "watch", str(run_id), "--exit-status"],
                retries=3, base_delay=8, timeout=min(900, int(deadline - time.time())),
            )
            log(f"Run {run_id} finished successfully")
            return
        except RuntimeError as exc:
            # Re-check status via the API: if the cloud run already completed
            # successfully, treat the watch as done even if `gh run watch`
            # itself errored (e.g. a network blip at the very end).
            remaining = int(deadline - time.time())
            if remaining <= 0:
                raise
            try:
                status = run_status(slug, run_id)
                if status.get("conclusion") == "success":
                    log(f"Run {run_id} already completed successfully via API")
                    return
                if status.get("conclusion") == "failure":
                    raise RuntimeError(
                        f"Run {run_id} finished with conclusion=failure")
            except Exception as api_exc:
                log(f"API status check failed ({api_exc}); will retry watch")
            log(f"Watch interrupted ({exc}); retrying in 10s "
                f"({remaining}s remaining)")
            time.sleep(10)
    raise RuntimeError(f"Run {run_id} did not finish within {timeout}s")


def artifact_ids(slug):
    result = gh([
        "api", "--paginate", f"repos/{slug}/actions/artifacts",
        "--jq", ".artifacts[] | \"\\(.id) \\(.name)\"",
    ])
    ids = []
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0].isdigit():
            ids.append((parts[0], parts[1]))
    return ids


def delete_remote_artifacts():
    """Delete every remote artifact so the 500 MB storage cap stays untouched."""
    slug = repo_slug()
    removed = 0
    for artifact_id, name in artifact_ids(slug):
        result = gh([
            "api", "--method", "DELETE",
            f"repos/{slug}/actions/artifacts/{artifact_id}",
        ], check=False)
        if result.returncode == 0:
            removed += 1
            log(f"Deleted remote artifact {name} ({artifact_id})")
    log(f"Remote artifact cleanup complete ({removed} deleted)")
    return removed


def flatten_downloads():
    """gh run download puts each artifact in its own subfolder; lift files to ./out/."""
    moved = []
    for name in ARTIFACTS:
        folder = OUT / name
        if not folder.is_dir():
            continue
        for item in folder.iterdir():
            if item.is_file():
                destination = OUT / item.name
                if destination.exists():
                    destination.unlink()
                shutil.move(str(item), str(destination))
                moved.append(destination.name)
        try:
            folder.rmdir()
        except OSError:
            pass
    return moved


def download_artifacts(run_id):
    OUT.mkdir(parents=True, exist_ok=True)
    args = ["run", "download", str(run_id)]
    for name in ARTIFACTS:
        args.extend(["-n", name])
    args.extend(["-D", str(OUT)])
    gh_retry(args, retries=4, base_delay=8, timeout=1800)
    moved = flatten_downloads()
    log(f"Downloaded artifacts to {OUT}: {', '.join(moved) or '(none)'}")


# ---------------------------------------------------------------------------
# Vision audit
# ---------------------------------------------------------------------------

def gemini_keys():
    keys = [
        os.environ.get(f"GEMINI_API_KEY_{i}")
        for i in (1, 2, 3)
    ]
    keys = [key for key in keys if key]
    if not keys and os.environ.get("GEMINI_API_KEY"):
        keys.append(os.environ["GEMINI_API_KEY"])
    return keys


def gemini_json(prompt, image_bytes=None, mime="image/jpeg", temperature=0.1):
    keys = gemini_keys()
    if not keys:
        raise RuntimeError("no Gemini API keys (GEMINI_API_KEY_1/2/3 or GEMINI_API_KEY)")
    parts = [{"text": prompt}]
    if image_bytes:
        parts.append({
            "inline_data": {
                "mime_type": mime,
                "data": base64.b64encode(image_bytes).decode("ascii"),
            }
        })
    body = json.dumps({
        "contents": [{"parts": parts}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": temperature,
        },
    }).encode("utf-8")

    last_error = None
    for attempt in range(len(keys) * 2):
        key = keys[attempt % len(keys)]
        request = urllib.request.Request(
            GEMINI_URL.format(GEMINI_MODEL, key),
            data=body, headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                payload = json.loads(response.read().decode("utf-8"))
            texts = []
            for candidate in payload.get("candidates", []):
                for part in candidate.get("content", {}).get("parts", []):
                    if part.get("text"):
                        texts.append(part["text"])
            raw = "\n".join(texts).strip()
            raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            return json.loads(raw)
        except Exception as exc:  # noqa: BLE001 - rotate keys on rate limit
            last_error = exc
            message = str(exc)
            if "429" in message and attempt < len(keys) * 2 - 1:
                log("Gemini 429; rotating key")
                time.sleep(2)
                continue
            raise RuntimeError(f"vision audit call failed: {exc}") from exc
    raise RuntimeError(f"vision audit failed after key rotation: {last_error}")


def audit_prompt(scenes):
    rows = []
    for index, scene in enumerate(scenes, 1):
        if scene.get("component") in FULLSCREEN_GRAPHICS:
            continue
        rows.append({
            "grid_label": f"S{index - 1}",
            "scene": index,
            "narration": str(scene.get("sentence") or scene.get("narration") or "")[:400],
            "component": scene.get("component"),
            "media_query": scene.get("media_query", ""),
            "fallback_queries": scene.get("fallback_queries", []),
            "media_source": str(scene.get("media_source", ""))[:120],
            "location": scene.get("location", ""),
            "region": scene.get("region", ""),
        })
    return (
        "You are the final vision editor for a forensic documentary. The image is a "
        "contact sheet of rendered 360p draft frames. Grid cells are labelled S0, S1, "
        "S2 ... in reading order; S0 is scene 1, S1 is scene 2, and so on.\n\n"
        "Audit EVERY panel against its narration. Flag a panel when it shows:\n"
        "  - a wrong country's flag or a landmark from another country than the anchored one,\n"
        "  - abstract/stock-loop filler (particles, crystals, bokeh, gradients, generic skyline)\n"
        "    on a concrete place/infrastructure beat,\n"
        "  - a blank/black frame or unusable image,\n"
        "  - a visual that does not depict the narration's subject at all.\n\n"
        "For every mismatched panel, propose a camera-literal replacement: a concrete, "
        "filmable subject with geographic context, 2-3 nouns only (e.g. \"kuala lumpur "
        "parliament building exterior\", \"coastal land reclamation dredger aerial\", "
        "\"modern waterfront apartment towers\"). Never propose abstract ideas "
        "(\"policy uncertainty\", \"foreign buyer backlash\"). Provide a primary media_query "
        "plus 2-3 ordered fallback_queries that step from specific to broader.\n\n"
        "Return ONLY JSON with this shape:\n"
        '{"panels":[{"scene":1,"verdict":"ok|mismatch|blank","issues":["..."],'
        '"media_query":"","fallback_queries":[]}],"summary":"..."}\n'
        "Include one entry for EVERY scene listed below.\n\n"
        f"SCENES:\n{json.dumps(rows, ensure_ascii=False)}"
    )


def audit_grid(manifest, grid_path):
    grid_path = Path(grid_path)
    if not grid_path.is_file():
        raise FileNotFoundError(f"qa_grid not found: {grid_path}")
    scenes = manifest.get("scenes", [])
    if not scenes:
        raise RuntimeError("manifest has no scenes")
    report = gemini_json(audit_prompt(scenes), grid_path.read_bytes())
    panels = report.get("panels") or []
    mismatched = [
        panel for panel in panels
        if str(panel.get("verdict", "")).lower() not in ("ok", "clean", "pass")
    ]
    report["panels"] = panels
    report["mismatched_scenes"] = [
        int(panel["scene"]) for panel in mismatched
        if str(panel.get("scene", "")).isdigit()
    ]
    report["clean"] = bool(panels) and not mismatched
    log(
        f"Audited {len(panels)} panels: "
        f"{len(report['mismatched_scenes'])} flagged "
        f"{report['mismatched_scenes']}"
    )
    return report


# ---------------------------------------------------------------------------
# Repairs + gating
# ---------------------------------------------------------------------------

def apply_repairs(manifest, report):
    """Rewrite ONLY the flagged scenes' media_query / fallback_queries."""
    scenes = manifest.get("scenes", [])
    repaired = []
    for panel in report.get("panels", []):
        if str(panel.get("verdict", "")).lower() in ("ok", "clean", "pass"):
            continue
        try:
            index = int(panel.get("scene", 0))
        except (TypeError, ValueError):
            continue
        if index < 1 or index > len(scenes):
            continue
        scene = scenes[index - 1]
        if scene.get("component") in FULLSCREEN_GRAPHICS:
            continue  # graphics carry no stock query

        suggested = str(panel.get("media_query") or "").strip().lower()
        current = str(scene.get("media_query") or "").strip().lower()
        primary = current
        if suggested and not is_abstract_query(suggested):
            primary = " ".join(suggested.split()[:3])
        if not primary or is_abstract_query(primary):
            primary, _, _ = ensure_query_contract({**scene, "media_query": ""})

        merged = []
        candidates = list(panel.get("fallback_queries") or [])
        candidates.extend(plan_fallback_queries(scene, primary))
        candidates.extend(scene.get("fallback_queries") or [])
        for item in candidates:
            normalized = " ".join(str(item).lower().split()[:3])
            if (normalized and normalized != primary
                    and not is_abstract_query(normalized)
                    and normalized not in merged):
                merged.append(normalized)
            if len(merged) >= 3:
                break
        while len(merged) < 2:
            for filler in ("city skyline aerial", "urban buildings", "city street traffic"):
                if filler != primary and filler not in merged:
                    merged.append(filler)
                    break
            else:
                break

        scene["media_query_original"] = scene.get("media_query_original") or scene.get("media_query", "")
        scene["media_query"] = primary
        scene["fallback_queries"] = merged[:3]
        scene["qa_repair_pass"] = int(scene.get("qa_repair_pass") or 0) + 1
        repaired.append(scene.get("id", f"scene-{index}"))
        log(
            f"Repaired {scene.get('id', index)}: query='{primary}' "
            f"fallbacks={merged[:3]}"
        )
    return repaired


def load_state():
    if STATE.exists():
        try:
            return json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - corrupt state means "not clean"
            pass
    return {}


def save_state(**updates):
    state = load_state()
    state.update(updates)
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2), encoding="utf-8")
    return state


def local_query_precheck(manifest):
    """Free pre-pass: catch abstract queries before spending cloud minutes."""
    scenes = manifest.get("scenes", [])
    fixes = []
    for index, scene in enumerate(scenes, 1):
        if scene.get("component") in FULLSCREEN_GRAPHICS or scene.get("media_type") == "graphic":
            continue
        query, fallbacks, changed = ensure_query_contract(scene)
        if changed:
            scene["media_query"] = query
            scene["fallback_queries"] = fallbacks
            fixes.append(scene.get("id", f"scene-{index}"))
    if fixes:
        MANIFEST.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        log(f"Query-contract pre-pass fixed {len(fixes)} scenes: {fixes}")
    else:
        log("Query-contract pre-pass: every real-media beat is already camera-literal")
    return fixes


def run_loop(max_passes=MAX_PASSES):
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    local_query_precheck(manifest)

    clean = False
    last_report = {}
    for pass_index in range(1, max_passes + 1):
        log(f"=== Self-audit pass {pass_index}/{max_passes} (360p cloud draft) ===")
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))

        # Resume support: if a previous run is already in flight (e.g. the PC
        # slept mid-watch or mid-download overnight), re-attach to it instead
        # of dispatching a duplicate render. Artifacts are only considered
        # present once download_artifacts has lifted them into ./out/.
        run_id = None
        state = load_state()
        prior_run_id = state.get("run_id")
        prior_clean = state.get("clean")
        artifacts_present = all((OUT / name).is_file() for name in ARTIFACTS)
        if prior_run_id and not prior_clean and not artifacts_present:
            run_id = str(prior_run_id)
            log(f"Resuming interrupted run {run_id} (artifacts not yet downloaded)")
        else:
            run_id = trigger_render(MANIFEST, "360p")

        watch_run(run_id)
        download_artifacts(run_id)
        delete_remote_artifacts()

        report = audit_grid(manifest, OUT / "qa_grid.jpg")
        last_report = report
        save_state(
            pass_index=pass_index,
            clean=report["clean"],
            run_id=str(run_id),
            mismatched=report.get("mismatched_scenes", []),
            summary=report.get("summary", ""),
        )
        if report["clean"]:
            clean = True
            log("qa_grid audit passed with zero mismatched panels")
            break

        repaired = apply_repairs(manifest, report)
        if not repaired:
            log("No auto-repairable scenes flagged; stopping to avoid a blind loop")
            break
        MANIFEST.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        log(f"Manifest updated for pass {pass_index + 1}")

    save_state(clean=clean)
    if not clean:
        raise SystemExit(
            "qa_grid self-audit did not pass; 1080p promotion stays blocked "
            f"(state: {STATE})"
        )
    log("Self-audit clean — 1080p promotion is now unlocked")
    return True


def promote(quality="1080p"):
    """Gated 1080p render: refused unless the last 360p audit was clean."""
    state = load_state()
    if not state.get("clean"):
        raise SystemExit(
            "Refusing 1080p: the last 360p qa_grid self-audit did not pass "
            f"(state: {STATE}). Run `python scripts/qa_self_audit.py run` first."
        )
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    local_query_precheck(manifest)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    run_id = trigger_render(MANIFEST, quality)
    watch_run(run_id)
    download_artifacts(run_id)
    delete_remote_artifacts()
    save_state(promoted_run_id=str(run_id), quality=quality)
    log(f"1080p render complete: {OUT / 'DRAFT_360p.mp4'}")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["check", "audit", "run", "promote", "download"])
    parser.add_argument("--grid", default=str(OUT / "qa_grid.jpg"))
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--max-passes", type=int, default=MAX_PASSES)
    args = parser.parse_args()

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {"scenes": []}
    OUT.mkdir(parents=True, exist_ok=True)

    if args.mode == "check":
        local_query_precheck(manifest)
    elif args.mode == "audit":
        report = audit_grid(manifest, args.grid)
        print(json.dumps(report, indent=2, ensure_ascii=False))
        if not report["clean"]:
            sys.exit(3)
    elif args.mode == "run":
        run_loop(args.max_passes)
    elif args.mode == "promote":
        promote()
    elif args.mode == "download":
        run_id = args.run_id or latest_run_id()
        if not run_id:
            raise SystemExit("no run id available")
        download_artifacts(run_id)
        delete_remote_artifacts()


if __name__ == "__main__":
    main()
