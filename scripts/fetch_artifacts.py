#!/usr/bin/env python3
"""
fetch_artifacts.py — Download the latest successful GitHub Actions render
artifacts (DRAFT_480p.mp4, qa_grid.jpg) directly into ./out/.

Uses `gh run download` (GitHub CLI). Requires `gh auth login` to have been
run once (token stored via GITHUB_TOKEN env or `gh auth login --with-token`).
100% cloud artifact fetch — no local rendering, no browser.
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out"
ARTIFACTS = ["DRAFT_360p", "qa_grid"]


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def latest_successful_run():
    res = run(
        [
            "gh",
            "run",
            "list",
            "--limit",
            "5",
            "--status",
            "success",
            "--json",
            "databaseId,workflowName,status,conclusion,headSha",
        ]
    )
    if res.returncode != 0:
        raise RuntimeError(f"gh run list failed: {res.stderr.strip()}")
    runs = json.loads(res.stdout)
    if not runs:
        raise RuntimeError("No successful workflow runs found")
    return runs[0]["databaseId"]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    run_id = latest_successful_run()
    print(f"[fetch_artifacts] latest successful run: {run_id}", flush=True)

    for art in ARTIFACTS:
        res = run(
            [
                "gh",
                "run",
                "download",
                str(run_id),
                "-n",
                art,
                "-D",
                str(OUT),
            ]
        )
        if res.returncode != 0:
            print(
                f"[fetch_artifacts] WARNING: could not download {art}: "
                f"{res.stderr.strip()}",
                flush=True,
            )
            continue
        print(f"[fetch_artifacts] downloaded {art} -> {OUT}", flush=True)

    print(f"[fetch_artifacts] contents of {OUT}:", flush=True)
    for f in sorted(OUT.iterdir()):
        print(f"  {f.name}  ({f.stat().st_size:,} bytes)", flush=True)


if __name__ == "__main__":
    main()
