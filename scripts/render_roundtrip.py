#!/usr/bin/env python3
"""Dispatch -> watch -> download a cloud render of project/manifest.json.

The manifest travels as a gzip+base64 workflow_dispatch input (never committed,
never printed). Everything blocks inside OpenCode: one dispatch, one
``gh run watch``, one artifact download + remote cleanup.

Usage:
  python scripts/render_roundtrip.py dispatch [--quality 360p]
  python scripts/render_roundtrip.py watch <run-id>
  python scripts/render_roundtrip.py download <run-id>
"""

import argparse
import base64
import gzip
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "project" / "manifest.json"
OUT = ROOT / "out" / "ep01-saturation-diving"
WORKFLOW = "render.yml"
SLUG = "jvis9999-droid/vd2"
ARTIFACTS = ("DRAFT_360p", "DRAFT_1080p", "qa_grid", "THUMBNAIL", "ATTRIBUTION")


def log(msg):
    print(f"[render] {msg}", flush=True)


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
    if not os.environ.get("GH_TOKEN") and os.environ.get("GITHUB_TOKEN"):
        os.environ["GH_TOKEN"] = os.environ["GITHUB_TOKEN"]


def gh(args, check=True, input_text=None, timeout=1800):
    env = dict(os.environ)
    result = subprocess.run(["gh", *args], capture_output=True, text=True,
                            input=input_text, timeout=timeout, env=env,
                            encoding="utf-8", errors="replace")
    if check and result.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args)} failed: "
                           f"{(result.stderr or result.stdout)[:1500]}")
    return result


def dispatch(quality):
    payload = base64.b64encode(gzip.compress(MANIFEST.read_bytes())).decode()
    body = json.dumps({"ref": "refs/heads/main",
                       "inputs": {"manifest_gz_b64": payload, "quality": quality}})
    log(f"dispatching {WORKFLOW} quality={quality} "
        f"(manifest {MANIFEST.stat().st_size}B -> {len(payload)} b64 chars)")
    gh(["api", "--method", "POST", f"repos/{SLUG}/actions/workflows/{WORKFLOW}/dispatches",
        "--input", "-"], input_text=body, timeout=180)

    run_id = None
    for _ in range(36):
        time.sleep(5)
        out = gh(["run", "list", f"--workflow={WORKFLOW}", "--limit", "1",
                  "--json", "databaseId,status,headSha,displayTitle"], timeout=120)
        runs = json.loads(out.stdout or "[]")
        if runs:
            run_id = runs[0]["databaseId"]
            log(f"run surfaced: {run_id} status={runs[0]['status']} "
                f"title={runs[0]['displayTitle']}")
            break
    if not run_id:
        sys.exit("dispatched, but no run surfaced within 3 minutes")
    print(run_id)


def watch(run_id):
    log(f"blocking on gh run watch {run_id}")
    try:
        gh(["run", "watch", str(run_id), "--exit-status"], timeout=5400)
        log("run finished successfully")
        return 0
    except Exception as exc:  # noqa: BLE001
        log(f"watch failed: {exc}")
        return 1


def download(run_id):
    OUT.mkdir(parents=True, exist_ok=True)
    args = ["run", "download", str(run_id), "-D", str(OUT)]
    for name in ARTIFACTS:
        args.extend(["-n", name])
    downloaded = True
    try:
        gh(args, timeout=1800)
        log(f"artifacts downloaded into {OUT}")
    except Exception as exc:  # noqa: BLE001
        downloaded = False
        log(f"download FAILED, keeping remote artifacts: {exc}")
        return

    # gh extracts each artifact into a same-named subfolder; flatten so the
    # draft/video tools find DRAFT_360p.mp4 etc. at the top level.
    for sub in list(OUT.iterdir()):
        if sub.is_dir() and sub.name in ARTIFACTS:
            for f in sub.iterdir():
                target = OUT / f.name
                if target.exists():
                    target.unlink()
                f.replace(target)
            sub.rmdir()
            log(f"flattened {sub.name}/ into {OUT}")

    # Remove remote artifacts immediately so Actions storage stays ~0 MB.
    try:
        out = gh(["api", f"/repos/{SLUG}/actions/artifacts",
                  "--jq", ".artifacts[] | \"\\(.id) \\(.name)\""], timeout=180)
        for line in out.stdout.splitlines():
            parts = line.split(None, 1)
            if len(parts) == 2 and parts[1] in ARTIFACTS:
                gh(["api", "-X", "DELETE",
                    f"/repos/{SLUG}/actions/artifacts/{parts[0]}"], timeout=120)
                log(f"deleted remote artifact {parts[1]} ({parts[0]})")
    except Exception as exc:  # noqa: BLE001
        log(f"artifact cleanup skipped: {exc}")

    for f in sorted(OUT.iterdir()) if OUT.is_dir() else []:
        log(f"  {f.name}  {f.stat().st_size // 1024} KB")


def main():
    load_env()
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dispatch")
    d.add_argument("--quality", default="360p", choices=["360p", "1080p"])
    w = sub.add_parser("watch")
    w.add_argument("run_id")
    dl = sub.add_parser("download")
    dl.add_argument("run_id")
    args = ap.parse_args()

    if args.cmd == "dispatch":
        dispatch(args.quality)
    elif args.cmd == "watch":
        sys.exit(watch(args.run_id))
    else:
        download(args.run_id)


if __name__ == "__main__":
    main()
