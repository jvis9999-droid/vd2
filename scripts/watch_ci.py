#!/usr/bin/env python3
"""
watch_ci.py — Poll GitHub Actions for the latest render run matching HEAD SHA.
Zero extra dependencies (urllib only). Prints a clean progress line per poll.
Runs 100% in the cloud via the GitHub API — never renders locally.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from urllib.parse import urlparse

POLL_INTERVAL = 20
QUEUED_STUCK_SEC = 180    # warn if queued > 3 mins
NO_PROGRESS_STUCK_SEC = 240  # warn if no job progress > 4 mins


def die(msg):
    print(f"[watch] ERROR: {msg}", flush=True)
    sys.exit(1)


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def _git(cmd):
    """Run a git command, trying PATH first then the full Windows path."""
    try:
        return run(cmd)
    except FileNotFoundError:
        full = r"C:\Program Files\Git\cmd\git.exe"
        return run([full] + cmd[1:])


def get_remote_info():
    res = _git(["git", "remote", "get-url", "origin"])
    if res.returncode != 0 or not res.stdout.strip():
        die("could not read git remote origin")
    url = res.stdout.strip()
    # https://user:token@github.com/owner/repo.git
    if "@" in url:
        after_at = url.split("@", 1)[1]
    else:
        after_at = url
    host_path = after_at.split("://", 1)[-1] if "://" in after_at else after_at
    parts = host_path.strip("/").split("/")
    # parts[0] is the host (e.g. github.com); owner/repo follow it.
    if len(parts) < 3:
        die(f"could not parse owner/repo from remote: {url}")
    owner = parts[1]
    repo = parts[2].replace(".git", "")
    token = None
    if "@" in url:
        creds = url.split("://", 1)[-1].split("@", 1)[0]
        if ":" in creds:
            token = creds.split(":", 1)[1]
    return owner, repo, token or os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")


def get_head_sha():
    res = _git(["git", "rev-parse", "HEAD"])
    if res.returncode != 0:
        die("could not get HEAD sha")
    return res.stdout.strip()


def api_get(owner, repo, path, token):
    url = f"https://api.github.com/repos/{owner}/{repo}{path}"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"token {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "stickman-animate-cloud/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fmt_elapsed(sec):
    sec = int(sec)
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}h {m}m {s}s"
    if m:
        return f"{m}m {s}s"
    return f"{s}s"


def main():
    target_sha = sys.argv[1] if len(sys.argv) > 1 else None
    owner, repo, token = get_remote_info()
    if target_sha:
        head_sha = target_sha
        print(f"[watch] owner/repo={owner}/{repo} targeting SHA={head_sha[:7]}", flush=True)
    else:
        head_sha = get_head_sha()
        print(f"[watch] owner/repo={owner}/{repo} HEAD={head_sha[:7]}", flush=True)

    # Find latest run matching head_sha
    run_id = None
    deadline = time.time() + 90
    while time.time() < deadline:
        try:
            data = api_get(owner, repo, "/actions/runs?per_page=10", token)
        except Exception as e:
            print(f"[watch] API error fetching runs: {e}; retrying...", flush=True)
            time.sleep(POLL_INTERVAL)
            continue
        for r in data.get("workflow_runs", []):
            if r.get("head_sha", "").startswith(head_sha):
                run_id = r["id"]
                break
        if run_id:
            break
        time.sleep(POLL_INTERVAL)

    if not run_id:
        die(f"no Actions run found for SHA {head_sha[:7]}")

    run = api_get(owner, repo, f"/actions/runs/{run_id}", token)
    html_url = run["html_url"]
    print(f"[watch] tracking run {run_id} ({run['name']}) -> {html_url}", flush=True)

    start_time = time.time()
    last_progress_time = start_time
    last_done = -1
    last_active = ""

    while True:
        run = api_get(owner, repo, f"/actions/runs/{run_id}", token)
        status = run["status"]
        conclusion = run.get("conclusion")
        elapsed = time.time() - start_time

        # Stuck: queued > 3 mins
        if status == "queued" and elapsed > QUEUED_STUCK_SEC:
            print(f"[watch] WARNING: run queued for > {QUEUED_STUCK_SEC//60} mins; may be stuck.", flush=True)

        # Jobs
        try:
            jobs_data = api_get(owner, repo, f"/actions/runs/{run_id}/jobs", token)
        except Exception as e:
            print(f"[watch] API error fetching jobs: {e}", flush=True)
            jobs_data = {"jobs": []}

        jobs = jobs_data.get("jobs", [])
        total = len(jobs)
        done = sum(1 for j in jobs if j.get("status") == "completed")
        active = ""
        for j in jobs:
            if j.get("status") in ("in_progress", "queued"):
                active = j.get("name", "?")
                break

        # Progress detection
        if done != last_done or active != last_active:
            last_progress_time = time.time()
            last_done = done
            last_active = active

        no_progress = time.time() - last_progress_time
        if no_progress > NO_PROGRESS_STUCK_SEC and status != "completed":
            print(f"[watch] WARNING: no job progress for > {NO_PROGRESS_STUCK_SEC//60} mins; may be stuck.", flush=True)

        line = f"[{fmt_elapsed(elapsed)}] {status} | {done}/{total} jobs done"
        if active:
            line += f" | Running: {active}"
        print(line, flush=True)

        if status == "completed" and conclusion:
            print(f"[watch] FINISHED: conclusion={conclusion} run={run_id}", flush=True)
            print(f"[watch] Actions URL: {html_url}", flush=True)
            if conclusion == "failure":
                for j in jobs:
                    if j.get("conclusion") == "failure":
                        print(f"[watch] FAILED job: {j.get('name')}", flush=True)
                        for step in j.get("steps", []):
                            if step.get("conclusion") == "failure":
                                print(f"[watch]   FAILED step: {step.get('name')}", flush=True)
                        break
            sys.exit(0 if conclusion == "success" else 1)

        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
