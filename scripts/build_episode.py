#!/usr/bin/env python3
"""
One-command episode builder for the Extreme Logistics & Engineering Documentary.

Runs, in order:
  1. AI cutaway generation        (scripts/generate_cutaways.py)  [--skip-images to disable]
  2. Audio build                  (scripts/build_audio.py)        [--skip-audio to disable]
  3. Stock/media fetch            (cloud_pipeline.fetch_media_smart)
  4. Type check + bundle          (npx tsc --noEmit && npx remotion bundle)

Usage:
    python scripts/build_episode.py
    python scripts/build_episode.py --skip-audio --skip-images
    python scripts/build_episode.py --frames=5700-5880 --skip-audio

Notes:
    - `voiceover.mp3` is already built (1216.08s / 36482 frames). Use --skip-audio
      to avoid regenerating it when only visual scenes are being patched.
    - `--frames=START-END` is recorded for downstream partial renders; `remotion
      bundle` itself produces a web bundle (it does not take a frame range).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "project" / "manifest.json"
REMOTION = ROOT / "remotion-template"
SCRIPTS = ROOT / "scripts"


def log(msg: str) -> None:
    print(f"[build_episode] {msg}", flush=True)


def run(cmd: list[str], cwd: Path | None = None) -> int:
    log("Running: " + " ".join(cmd))
    # On Windows, use shell=True for npm/npx commands to ensure they're found in PATH
    use_shell = os.name == "nt" and cmd and cmd[0] in ("npx", "npm", "node")
    if os.name == "nt" and cmd:
        if cmd[0] == "npx":
            cmd = ["npx.cmd"] + cmd[1:]
        elif cmd[0] == "npm":
            cmd = ["npm.cmd"] + cmd[1:]
    res = subprocess.run(cmd, cwd=str(cwd) if cwd else None, shell=use_shell)
    return res.returncode


def load_manifest(manifest_path: Path) -> dict:
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def generate_cutaways(manifest_path: Path) -> int:
    return run([sys.executable, str(SCRIPTS / "generate_cutaways.py"), "--manifest", str(manifest_path)])


def build_audio(manifest_path: Path) -> int:
    # build_audio.py targets project/manifest.json (legacy public/assets layout)
    # when no --episode is given, which matches our audio assets location.
    return run([sys.executable, str(SCRIPTS / "build_audio.py")])


def fetch_stock_media(manifest_path: Path) -> int:
    """Select + download licensed real media for all real-media scenes.

    Mirrors the media-fetch portion of cloud_pipeline.prepare (editorial rules
    -> routing -> query contract -> scored download) without re-running audio.
    """
    sys.path.insert(0, str(SCRIPTS))
    try:
        from cloud_pipeline import (
            apply_editorial_rules,
            enforce_routing_rules,
            fetch_media_smart,
            normalize_scene_queries,
        )
        from editorial_routing import strict_mode_from_env
    except Exception as exc:
        log(f"Could not import cloud_pipeline media functions ({exc}); skipping stock fetch")
        return 0

    manifest = load_manifest(manifest_path)
    scenes = manifest.get("scenes", [])
    if not scenes:
        log("Manifest has no scenes; skipping stock media fetch")
        return 0

    scenes = apply_editorial_rules(manifest, scenes)
    enforce_routing_rules(scenes, manifest.get("fps", 30), strict=strict_mode_from_env())
    normalize_scene_queries(scenes)
    manifest["scenes"] = scenes

    try:
        fetch_media_smart(scenes)
    except Exception as exc:
        log(f"Stock media fetch failed: {exc}")
        return 1

    # Persist media assignments back to the manifest.
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    log("Stock media fetch complete")
    return 0


def run_gemini_media_audit(manifest_path: Path) -> int:
    """Run Gemini Vision B-Roll audit on all .mp4 media files.
    
    Extracts midpoint frame from every .mp4, inspects via Gemini against topic
    whitelist, rejects off-topic clips, and searches for replacements.
    """
    log("Running Gemini Vision B-Roll audit...")
    audit_script = SCRIPTS / "audit_media_with_gemini.py"
    if not audit_script.exists():
        log(f"Audit script not found: {audit_script}; skipping")
        return 0
    
    res = subprocess.run(
        [sys.executable, str(audit_script)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    if res.stdout:
        print(res.stdout, end="")
    if res.stderr:
        print(res.stderr, end="")
    
    if res.returncode != 0:
        log(f"Gemini media audit failed (exit {res.returncode})")
        return res.returncode
    
    log("Gemini media audit complete")
    return 0


def typecheck_and_bundle(frames: str | None) -> int:
    if frames:
        os.environ["EPISODE_FRAMES"] = frames
        log(f"Frame range recorded: {frames}")

    tsc = run(["npx", "tsc", "--noEmit"], cwd=REMOTION)
    if tsc != 0:
        log("TypeScript type check failed")
        return tsc

    bundle = run(
        ["npx", "remotion", "bundle", "src/index.ts", "--out-dir", "build/bundle"],
        cwd=REMOTION,
    )
    if bundle != 0:
        log("Remotion bundle failed")
        return bundle

    log("Type check + bundle complete")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a documentary episode end-to-end.")
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST),
                        help="Path to project/manifest.json")
    parser.add_argument("--skip-audio", action="store_true",
                        help="Skip audio build (voiceover.mp3 is already built)")
    parser.add_argument("--skip-images", action="store_true",
                        help="Skip AI cutaway image generation")
    parser.add_argument("--frames", default=None,
                        help="Optional frame range START-END for partial renders")
    args = parser.parse_args()

    manifest_path = Path(args.manifest)
    if not manifest_path.exists():
        log(f"Manifest not found: {manifest_path}")
        return 1

    status = 0

    # 1) AI cutaway generation
    if not args.skip_images:
        rc = generate_cutaways(manifest_path)
        if rc != 0:
            log("Cutaway generation reported non-zero exit; continuing")
        status = max(status, rc)
    else:
        log("Skipping cutaway generation (--skip-images)")

    # 2) Audio build
    if not args.skip_audio:
        rc = build_audio(manifest_path)
        if rc != 0:
            log("Audio build reported non-zero exit; continuing")
        status = max(status, rc)
    else:
        log("Skipping audio build (--skip-audio); voiceover.mp3 already built")

    # 3) Stock/media fetch
    rc = fetch_stock_media(manifest_path)
    status = max(status, rc)

    # 4) Gemini Vision B-Roll Audit (before bundling)
    rc = run_gemini_media_audit(manifest_path)
    status = max(status, rc)

    # 5) Type check + bundle
    rc = typecheck_and_bundle(args.frames)
    status = max(status, rc)

    if status == 0:
        log("Episode build complete")
    else:
        log(f"Episode build completed with errors (status {status})")
    return status


if __name__ == "__main__":
    sys.exit(main())
