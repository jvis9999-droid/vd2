#!/usr/bin/env python3
"""One-command cloud trigger & download.

1. Commits/pushes latest project/ and assets/ to the private GitHub repo.
2. Waits for the GitHub Actions render run to finish (gh run watch).
3. Downloads FINAL_VIDEO.mp4 into ./out/.
4. Runs python scripts/auto_qa.py automatically.
"""

import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "out"
DRAFTS_DIR = PROJECT_ROOT / "project"
ASSETS_DIR = PROJECT_ROOT / "public" / "assets"
REPO_REMOTE = os.getenv("GITHUB_REMOTE", "origin")
REPO_BRANCH = os.getenv("GITHUB_BRANCH", "main")


def run(cmd, **kw):
    print(f"$ {cmd}")
    return subprocess.run(cmd, shell=True, check=True, cwd=PROJECT_ROOT, text=True, **kw)


def sh(cmd, **kw):
    print(f"$ {cmd}")
    return subprocess.run(cmd, shell=True, cwd=PROJECT_ROOT, text=True, **kw)


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Commit & push latest project manifest + assets
    run("git add project public/assets")
    res = sh("git commit -m \"chore: update project manifest and assets for cloud render\"")
    if res.returncode != 0 and "nothing to commit" not in res.stdout:
        print("Commit failed or nothing to commit; continuing...")
    run(f"git push {REPO_REMOTE} {REPO_BRANCH}")

    # 2. Trigger the render workflow via gh and watch it
    run("gh workflow run render.yml")
    run("gh run watch --exit-status")

    # 3. Download FINAL_VIDEO.mp4 artifact directly into output/
    run("gh run download --name FINAL_VIDEO --dir output --clobber")
    # gh may save as FINAL_VIDEO.mp4 or inside a subdir; normalize
    for f in OUTPUT_DIR.iterdir():
        if f.suffix.lower() == ".mp4":
            final = f
            break
    else:
        raise SystemExit("FINAL_VIDEO.mp4 not found in output/ after download")

    dest = OUTPUT_DIR / "FINAL_VIDEO.mp4"
    if final.name != "FINAL_VIDEO.mp4":
        final.rename(dest)
    print(f"Render complete: {dest}")

    # 4. Run auto QA automatically
    run(f"python {PROJECT_ROOT / 'scripts' / 'auto_qa.py'}")


if __name__ == "__main__":
    main()
