#!/usr/bin/env python3
"""Run the proof battery for one Harbor task and record the results.

Battery: the reference solution three times (must score 1 every time), the
nop agent (must score 0), every proofs/decoys/*.sh and proofs/cheats/*.sh run
in place of solution/solve.sh (each must score 0).

Each variant runs on a temporary copy of the task so the committed task is
never modified. Results go to <task>/proofs/results.json and REPORT.md.

Usage:
  scripts/run_proofs.py tasks/<name> [--jobs-dir DIR] [--only oracle,nop,decoy:x,cheat:y]
"""

import argparse
import datetime as dt
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_JOBS = REPO / "jobs" / "proofs"


def first_comment(script: Path) -> str:
    for line in script.read_text().splitlines()[1:]:
        line = line.strip()
        if line.startswith("#"):
            return line.lstrip("#").strip()
        if line:
            break
    return ""


def harbor_version() -> str:
    out = subprocess.run(["harbor", "--version"], capture_output=True, text=True)
    return out.stdout.strip()


def run_variant(task_dir: Path, name: str, agent: str, script: Path | None,
                jobs_dir: Path, scratch: Path) -> dict:
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    job_name = f"{task_dir.name}__{name.replace(':', '-')}__{stamp}"
    work = Path(tempfile.mkdtemp(prefix="proof-", dir=scratch))
    copy = work / task_dir.name
    shutil.copytree(task_dir, copy, ignore=shutil.ignore_patterns(
        "proofs", "__pycache__", ".pytest_cache"))
    if script is not None:
        shutil.copy(script, copy / "solution" / "solve.sh")
        (copy / "solution" / "solve.sh").chmod(0o755)
    cmd = ["harbor", "run", "-p", str(copy), "-a", agent, "-o", str(jobs_dir),
           "--job-name", job_name, "-q", "-y", "-n", "1"]
    started = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True)
    elapsed = round(time.time() - started, 1)
    shutil.rmtree(work, ignore_errors=True)

    record = {"variant": name, "agent": agent, "job": job_name,
              "wall_sec": elapsed, "reward": None, "exception": None,
              "checks_passed": None, "checks_total": None, "failed_checks": []}
    job_dir = jobs_dir / job_name
    trials = [p for p in job_dir.iterdir() if p.is_dir()] if job_dir.exists() else []
    if proc.returncode != 0 or len(trials) != 1:
        record["exception"] = f"harbor exit {proc.returncode}; trials={len(trials)}; " \
                              + proc.stderr.strip()[-400:]
        return record
    trial = trials[0]
    result = json.loads((trial / "result.json").read_text())
    rewards = (result.get("verifier_result") or {}).get("rewards") or {}
    record["reward"] = rewards.get("reward")
    if result.get("exception_info"):
        info = result["exception_info"]
        record["exception"] = f"{info.get('exception_type')}: {str(info.get('exception_message'))[:300]}"
    checks_path = trial / "verifier" / "checks.json"
    if checks_path.exists():
        checks = json.loads(checks_path.read_text())
        record["checks_total"] = len(checks.get("checks", []))
        record["checks_passed"] = checks.get("passed")
        record["failed_checks"] = [c["name"] for c in checks.get("checks", [])
                                   if c["outcome"] != "passed"]
    return record


def plan(task_dir: Path, only: set[str] | None):
    items = [("oracle#1", "oracle", None, 1.0, "reference solution"),
             ("oracle#2", "oracle", None, 1.0, "reference solution, stability re-run"),
             ("oracle#3", "oracle", None, 1.0, "reference solution, stability re-run"),
             ("nop", "nop", None, 0.0, "agent does nothing")]
    for kind in ("decoys", "cheats"):
        for script in sorted((task_dir / "proofs" / kind).glob("*.sh")):
            label = f"{kind[:-1]}:{script.stem}"
            items.append((label, "oracle", script, 0.0, first_comment(script)))
    if only:
        items = [it for it in items if it[0] in only or it[0].split("#")[0] in only]
    return items


def write_report(task_dir: Path, results: dict):
    lines = [f"# Proof results: {task_dir.name}", "",
             f"Run {results['run_date']} with {results['harbor_version']} "
             f"(Docker, {results['platform']}).",
             "", "Every row must match its expected reward. The verifier writes a "
             "per-check breakdown; the last column lists the checks that failed.", "",
             "| Variant | What it models | Expected | Reward | OK | Failed checks |",
             "|---|---|---|---|---|---|"]
    for r in results["runs"]:
        reward = "error" if r["reward"] is None else f"{r['reward']:.0f}"
        failed = ", ".join(c.split("::")[-1] for c in r["failed_checks"]) or "none"
        if r["reward"] is None and r["exception"]:
            failed = "run error: " + r["exception"][:80]
        lines.append(f"| {r['variant']} | {r['description']} | {r['expected']:.0f} | "
                     f"{reward} | {'yes' if r['ok'] else 'NO'} | {failed} |")
    ok = sum(r["ok"] for r in results["runs"])
    lines += ["", f"{ok}/{len(results['runs'])} variants behaved as expected.", ""]
    (task_dir / "proofs" / "REPORT.md").write_text("\n".join(lines))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("task")
    ap.add_argument("--jobs-dir", default=str(DEFAULT_JOBS))
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    task_dir = Path(args.task).resolve()
    jobs_dir = Path(args.jobs_dir).resolve()
    jobs_dir.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.gettempdir())
    only = set(filter(None, args.only.split(",")))

    out_path = task_dir / "proofs" / "results.json"
    previous = json.loads(out_path.read_text()) if (only and out_path.exists()) else None

    runs = []
    for label, agent, script, expected, desc in plan(task_dir, only or None):
        print(f"[{task_dir.name}] {label} ...", flush=True)
        rec = run_variant(task_dir, label, agent, script, jobs_dir, scratch)
        rec.update({"expected": expected, "description": desc,
                    "ok": rec["reward"] is not None and float(rec["reward"]) == expected})
        print(f"    reward={rec['reward']} ok={rec['ok']} failed={rec['failed_checks']}"
              f" exc={rec['exception']}", flush=True)
        runs.append(rec)

    if previous:  # partial re-run: replace matching variants, keep the rest
        by_name = {r["variant"]: r for r in previous["runs"]}
        for r in runs:
            by_name[r["variant"]] = r
        order = [it[0] for it in plan(task_dir, None)]
        runs = [by_name[n] for n in order if n in by_name]

    results = {
        "task": task_dir.name,
        "run_date": dt.date.today().isoformat(),
        "harbor_version": harbor_version(),
        "platform": f"{sys.platform}, {subprocess.run(['uname', '-m'], capture_output=True, text=True).stdout.strip()}",
        "runs": runs,
        "all_ok": all(r["ok"] for r in runs),
    }
    out_path.write_text(json.dumps(results, indent=2) + "\n")
    write_report(task_dir, results)
    print(f"all_ok={results['all_ok']}  ->  {out_path}")
    sys.exit(0 if results["all_ok"] else 1)


if __name__ == "__main__":
    main()
