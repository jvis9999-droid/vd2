#!/usr/bin/env python3
"""
stickman animate cloud — watch & pull
Runs inside OpenCode after a `git push`. Polls GitHub Actions until the latest
render workflow completes, then downloads final_video.mp4 into output/.
Zero browser / zero app-switching.
"""

import io
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "jvis9999-droid/stickman-animate-cloud"
API = f"https://api.github.com/repos/{REPO}"
POLL_INTERVAL = 10


def log(msg):
    print(f"[watch] {msg}", flush=True)


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def get_github_token():
    """Extract PAT from `git remote get-url origin` (user:pass@host), else credential fill."""
    res = run(["git", "remote", "get-url", "origin"])
    url = res.stdout.strip()
    if "://" in url and "@" in url:
        creds = url.split("://", 1)[1]
        userpass = creds.split("@", 1)[0]
        if ":" in userpass:
            return userpass.split(":", 1)[1]
    # Fallback: git credential fill
    try:
        cred = run(["git", "credential", "fill"], input="url=https://github.com\n\n")
        for line in cred.stdout.splitlines():
            if line.startswith("password="):
                return line.split("=", 1)[1]
    except Exception:
        pass
    return None


class StripAuthOnCrossDomainRedirect(urllib.request.HTTPRedirectHandler):
    """Strip the Authorization header when GitHub 302-redirects to a different host
    (e.g. api.github.com -> Azure Blob Storage) so we never leak the PAT."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old_host = urllib.parse.urlparse(req.full_url).hostname
        new_host = urllib.parse.urlparse(newurl).hostname
        if old_host and new_host and old_host.lower() != new_host.lower():
            new_headers = dict(req.headers)
            new_headers.pop("Authorization", None)
            new_headers.pop("authorization", None)
            # After a cross-host redirect, always re-issue as GET
            return urllib.request.Request(newurl, data=None, headers=new_headers)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _opener():
    return urllib.request.build_opener(StripAuthOnCrossDomainRedirect())


def api_get(path, token):
    req = urllib.request.Request(
        f"{API}{path}",
        headers={
            "Authorization": f"token {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "stickman-animate-cloud/1.0",
        },
    )
    with _opener().open(req, timeout=60) as resp:
        return resp.read(), resp.status


def api_request(method, path, token, data=None):
    headers = {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "stickman-animate-cloud/1.0",
    }
    body = None
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(f"{API}{path}", data=body, headers=headers, method=method)
    try:
        with _opener().open(req, timeout=60) as resp:
            return resp.read(), resp.status
    except Exception:
        return b"", resp.status


def poll_run(token):
    """Poll latest workflow run every 10s until complete. Returns (conclusion, run_id)."""
    while True:
        data, _ = api_get("/actions/runs?per_page=1", token)
        runs = json.loads(data).get("workflow_runs", [])
        if not runs:
            log("No workflow runs found yet; waiting...")
            time.sleep(POLL_INTERVAL)
            continue
        run = runs[0]
        run_id = run["id"]
        status = run["status"]
        conclusion = run.get("conclusion")
        log(f"Run {run_id}: status={status} conclusion={conclusion}")
        if status == "completed" and conclusion:
            return conclusion, run_id
        time.sleep(POLL_INTERVAL)


def print_failed_logs(token, run_id):
    """Fetch and print logs for failed steps so OpenCode can auto-fix."""
    try:
        data, _ = api_get(f"/actions/runs/{run_id}/jobs", token)
        jobs = json.loads(data).get("jobs", [])
        for job in jobs:
            if job.get("conclusion") == "failure":
                log(f"FAILED job: {job.get('name')}")
                # Print step-level conclusions
                for step in job.get("steps", []):
                    if step.get("conclusion") == "failure":
                        log(f"  FAILED step: {step.get('name')}")
                    elif step.get("conclusion") == "skipped" and job.get("conclusion") == "failure":
                        pass
                # Print the TAIL of the job log (where the actual error is)
                try:
                    logs, _ = api_get(f"/actions/jobs/{job['id']}/logs", token)
                    log_text = logs.decode("utf-8", errors="replace")
                    # Print last 8000 chars where the error typically is
                    log("=== Last 8000 chars of job log ===")
                    print(log_text[-8000:])
                except Exception as e:
                    log(f"Could not fetch step logs: {e}")
    except Exception as e:
        log(f"Could not enumerate jobs: {e}")


def find_video_artifact(token):
    """List artifacts and return (name, download_url, id) for a video artifact."""
    data, _ = api_get("/actions/artifacts", token)
    artifacts = json.loads(data).get("artifacts", [])
    for a in artifacts:
        name = (a.get("name") or "").lower()
        if "video" in name:
            return a["name"], a["archive_download_url"], a["id"]
    return None


def download_artifact(download_url, token):
    req = urllib.request.Request(
        download_url,
        headers={
            "Authorization": f"token {token}",
            "User-Agent": "stickman-animate-cloud/1.0",
        },
    )
    with _opener().open(req, timeout=180) as resp:
        return resp.read()


def delete_artifact(token, artifact_id):
    try:
        api_request("DELETE", f"/actions/artifacts/{artifact_id}", token)
        log("Deleted remote artifact (artifact storage kept at 0 MB).")
    except Exception as e:
        log(f"Could not delete artifact: {e}")


def extract_frames(mp4_path, grid_path):
    """Use ffmpeg to extract 12 evenly spaced frames into a grid JPEG."""
    try:
        dur = run(["ffprobe", "-v", "error", "-show_entries",
                   "format=duration", "-of", "default=noprint_wrappers=1:nokey=1",
                   str(mp4_path)])
        duration = float(dur.stdout.strip())
    except Exception:
        log("ffprobe unavailable; skipping QA grid.")
        return
    if duration <= 0:
        return
    import tempfile
    tmp_dir = tempfile.mkdtemp()
    try:
        # Extract every frame at 1 fps (robust, no exact-timestamp seeking)
        all_dir = os.path.join(tmp_dir, "all")
        os.makedirs(all_dir)
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(mp4_path),
             "-vf", "fps=1,scale=320:180",
             os.path.join(all_dir, "frame_%03d.jpg")],
            capture_output=True, check=True,
        )
        all_frames = sorted(os.path.join(all_dir, f) for f in os.listdir(all_dir))
        if not all_frames:
            log("QA grid: no frames extracted.")
            return
        # Pick 12 evenly spaced frames
        indices = [int(i * (len(all_frames) - 1) / 11) for i in range(12)]
        selected = [all_frames[idx] for idx in indices]
        # Tile into a 4x3 grid
        input_args = []
        for fp in selected:
            input_args.extend(["-i", fp])
        subprocess.run(
            ["ffmpeg", "-y"] + input_args +
            ["-filter_complex", "tile=4x3[v]", "-map", "[v]", str(grid_path)],
            capture_output=True, check=True,
        )
    finally:
        try:
            shutil.rmtree(tmp_dir)
        except OSError:
            pass


def main():
    token = get_github_token()
    if not token:
        log("ERROR: no GitHub token found in remote URL or credential store.")
        sys.exit(1)

    conclusion, run_id = poll_run(token)

    if conclusion != "success":
        print_failed_logs(token, run_id)
        log(f"Workflow run {run_id} concluded: {conclusion}")
        sys.exit(1)

    log("Workflow succeeded. Downloading video artifact...")
    found = find_video_artifact(token)
    if not found:
        log("ERROR: no video artifact found in workflow run.")
        sys.exit(1)
    name, download_url, artifact_id = found
    log(f"Found artifact: {name}")

    zip_bytes = download_artifact(download_url, token)

    # Determine render_mode from the local manifest
    manifest_path = ROOT / "project" / "manifest.json"
    render_mode = "draft"
    try:
        manifest = json.loads(manifest_path.read_text())
        render_mode = manifest.get("render_mode", "draft")
    except Exception as e:
        log(f"Could not read manifest render_mode (defaulting draft): {e}")

    out_dir = ROOT / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_name = "FINAL.mp4" if render_mode == "final" else "DRAFT.mp4"
    out_path = out_dir / out_name

    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        target = None
        for info in z.infolist():
            if info.filename.lower().endswith("final_video.mp4"):
                target = info
                break
        if target is None:
            log("ERROR: final_video.mp4 not inside artifact zip.")
            sys.exit(1)
        z.extract(target, out_dir)
        actual = None
        for p in sorted(out_dir.rglob("final_video.mp4")):
            actual = p
            break
        if actual is None:
            log("ERROR: extracted final_video.mp4 not found on disk.")
            sys.exit(1)
        # clean any other files in output/, then place the video
        for p in out_dir.rglob("*"):
            if p.is_file() and p.resolve() != actual.resolve() and p != out_path:
                try:
                    p.unlink()
                except Exception:
                    pass
        if out_path.exists():
            out_path.unlink()
        actual.rename(out_path)

    log(f"Saved video to {out_path}")

    delete_artifact(token, artifact_id)

    # QA grid
    grid_path = out_dir / "qa_grid.jpg"
    try:
        run(["ffmpeg", "-version"], check=True)
        extract_frames(out_path, grid_path)
        if grid_path.exists():
            log(f"QA grid saved to {grid_path}")
        else:
            log("QA grid not produced.")
    except (FileNotFoundError, subprocess.CalledProcessError):
        log("ffmpeg not installed locally; skipping QA grid.")


if __name__ == "__main__":
    main()
