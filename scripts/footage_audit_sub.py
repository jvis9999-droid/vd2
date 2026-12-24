#!/usr/bin/env python3
"""Bridge footage_audit.py to subagent-based vision judging (Gemini quota out).

  python scripts/footage_audit_sub.py plan    # build sheets + job files
  python scripts/footage_audit_sub.py merge   # collect verdict JSONs -> report

Job files land in build/audit_jobs/sheet_XX.json with the sheet image path,
the exact Gemini-style prompt, and the chunk metadata. A subagent reads the
sheet image, follows the prompt, writes build/audit_jobs/sheet_XX.out.json.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import footage_audit as fa  # noqa: E402

JOBS = fa.ROOT / "build" / "audit_jobs"


def plan():
    fa.load_env()
    entries = fa.load_scenes()
    sig = fa.video_sig()
    prior = {}
    if fa.REPORT.is_file():
        try:
            old = json.loads(fa.REPORT.read_text(encoding="utf-8"))
            if old.get("video_sig") == sig:
                prior = {v["id"]: v for v in old.get("verdicts", [])}
        except Exception:
            prior = {}
    todo = [e for e in entries if e["id"] not in prior]
    fa.log(f"{len(entries)} media scenes, {len(prior)} done, {len(todo)} todo, sig={sig}")
    JOBS.mkdir(parents=True, exist_ok=True)
    for old in JOBS.glob("*.json"):
        old.unlink()
    sheets = fa.build_sheets(todo)
    for sheet_no, (path, chunk) in enumerate(sheets, 1):
        job = {
            "sheet_no": sheet_no,
            "sheet": str(path),
            "prompt": fa.prompt_for(chunk),
            "chunk": [{k: (str(e[k]) if k == "poster" else e[k])
                       for k in ("index", "id", "narration", "title", "query")}
                      for e in chunk],
        }
        (JOBS / f"sheet_{sheet_no:02d}.json").write_text(
            json.dumps(job, indent=1, ensure_ascii=False), encoding="utf-8")
    fa.log(f"wrote {len(sheets)} jobs -> {JOBS}")


def merge():
    fa.load_env()
    sig = fa.video_sig()
    jobs = sorted(JOBS.glob("sheet_*.json"))
    if not jobs:
        sys.exit("no job files - run plan first")
    verdicts, missing = [], []
    for job_path in jobs:
        out_path = job_path.with_name(job_path.stem + ".out.json")
        if not out_path.is_file():
            missing.append(job_path.name)
            continue
        job = json.loads(job_path.read_text(encoding="utf-8"))
        data = json.loads(out_path.read_text(encoding="utf-8"))
        got = {v.get("label"): v for v in data.get("verdicts", [])}
        for entry in job["chunk"]:
            v = got.get(f"S{entry['index']}", {})
            verdicts.append({
                "index": entry["index"],
                "id": entry["id"],
                "narration": entry["narration"],
                "query": entry["query"],
                "shows": v.get("shows", ""),
                "verdict": v.get("verdict", "unknown"),
                "fix_query": (v.get("fix_query") or "").strip(),
            })
    if missing:
        fa.log(f"WARNING missing {len(missing)} outputs: {missing}")
    if not verdicts:
        sys.exit("no verdicts collected")
    # keep any prior verdicts for scenes not in these jobs (resume safety)
    if fa.REPORT.is_file():
        try:
            old = json.loads(fa.REPORT.read_text(encoding="utf-8"))
            if old.get("video_sig") == sig:
                have = {v["id"] for v in verdicts}
                for v in old.get("verdicts", []):
                    if v["id"] not in have:
                        verdicts.append(v)
        except Exception:
            pass
    partial = bool(missing)
    report = fa.write_report(verdicts, sig, partial=partial)
    fa.log(f"counts: {report['counts']} partial={partial}")
    fa.print_report(report)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "plan":
        plan()
    elif cmd == "merge":
        merge()
    else:
        sys.exit("usage: footage_audit_sub.py plan|merge")
