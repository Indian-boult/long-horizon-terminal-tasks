#!/usr/bin/env python3
"""Turn Harbor job folders from model runs into committed per-trial records.

Usage:
  scripts/collect_llm.py jobs/llm/<job> [jobs/llm/<job> ...]
  scripts/collect_llm.py --sample <trial-name> [...]   # copy trajectories into results/trajectories/

Each trial becomes one line of results/llm_runs.jsonl (merged by trial name,
so re-collecting a job is idempotent). Everything a README reports about
model runs is recomputed from that file by scripts/tally.py; the jobs/ folder
itself is not committed.
"""

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RUNS = REPO / "results" / "llm_runs.jsonl"
TRAJ_DIR = REPO / "results" / "trajectories"
KEY_RE = re.compile(r"sk-[A-Za-z0-9]{20,}")


def load_runs():
    if not RUNS.exists():
        return {}
    return {r["trial"]: r for r in map(json.loads, RUNS.read_text().splitlines()) if r}


def save_runs(runs):
    RUNS.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(runs.values(), key=lambda r: (r["task"], r["model"], r["job"], r["trial"]))
    RUNS.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in ordered))


def task_short_name(result):
    name = result.get("task_name") or result["task_id"]["path"]
    return name.split("/")[-1]


def task_version(trial_dir: Path):
    """The task.toml version the trial ran against, as Harbor's trial lock recorded it."""
    lock = trial_dir / "lock.json"
    return json.loads(lock.read_text())["task"]["version"] if lock.exists() else None


def record_for(trial_dir: Path, job_name: str):
    result = json.loads((trial_dir / "result.json").read_text())
    agent_cfg = result["config"]["agent"]
    agent_res = result.get("agent_result") or {}
    meta = agent_res.get("metadata") or {}
    rewards = (result.get("verifier_result") or {}).get("rewards") or {}
    checks_path = trial_dir / "verifier" / "checks.json"
    checks = json.loads(checks_path.read_text()) if checks_path.exists() else {}
    exc = result.get("exception_info")
    timing = result.get("agent_execution") or {}
    return {
        "task": task_short_name(result),
        "task_version": task_version(trial_dir),
        "job": job_name,
        "trial": result["trial_name"],
        "agent": agent_cfg["name"],
        "model": agent_cfg.get("model_name"),
        "agent_kwargs": agent_cfg.get("kwargs") or {},
        "run_date": result["started_at"][:10],
        "reward": rewards.get("reward"),
        "checks_passed": checks.get("passed"),
        "checks_total": len(checks.get("checks", [])) or None,
        "failed_checks": [c["name"].split("::")[-1] for c in checks.get("checks", [])
                          if c["outcome"] != "passed"],
        "cost_usd": agent_res.get("cost_usd"),
        "n_input_tokens": agent_res.get("n_input_tokens"),
        "n_cache_tokens": agent_res.get("n_cache_tokens"),
        "n_output_tokens": agent_res.get("n_output_tokens"),
        "n_episodes": meta.get("n_episodes"),
        "summarization_count": meta.get("summarization_count"),
        "agent_started_at": timing.get("started_at"),
        "agent_finished_at": timing.get("finished_at"),
        "exception": (f"{exc.get('exception_type')}: {str(exc.get('exception_message'))[:200]}"
                      if exc else None),
    }


def collect(job_dirs):
    runs = load_runs()
    added = 0
    for job in map(Path, job_dirs):
        for trial in sorted(p for p in job.iterdir() if p.is_dir() and (p / "result.json").exists()):
            rec = record_for(trial, job.name)
            if KEY_RE.search(json.dumps(rec)):
                sys.exit(f"refusing to store a record that contains a key-like string: {trial}")
            runs[rec["trial"]] = rec
            added += 1
    save_runs(runs)
    print(f"collected {added} trials into {RUNS.relative_to(REPO)} ({len(runs)} total)")


def sample(trials):
    jobs_root = REPO / "jobs" / "llm"
    for name in trials:
        matches = list(jobs_root.glob(f"*/{name}/agent/trajectory.json"))
        if len(matches) != 1:
            sys.exit(f"{name}: found {len(matches)} trajectories")
        text = matches[0].read_text()
        if KEY_RE.search(text):
            sys.exit(f"{name}: trajectory contains a key-like string; not copied")
        if "/Users/" in text or "/home/" in text:
            sys.exit(f"{name}: trajectory contains a host home path; not copied")
        result = json.loads((matches[0].parent.parent / "result.json").read_text())
        dest = TRAJ_DIR / task_short_name(result) / f"{name}.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(matches[0], dest)
        print(f"copied {dest.relative_to(REPO)} ({dest.stat().st_size // 1024} KB)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--sample", action="store_true", help="paths are trial names to copy")
    args = ap.parse_args()
    if args.sample:
        sample(args.paths)
    else:
        collect(args.paths)


if __name__ == "__main__":
    main()
