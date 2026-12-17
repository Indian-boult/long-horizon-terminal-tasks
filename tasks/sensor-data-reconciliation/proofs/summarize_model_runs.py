"""Summarize Harbor model trials of this task into proofs/model-runs.json.

Usage: python3 proofs/summarize_model_runs.py <harbor-job-dir> [<harbor-job-dir> ...]

Each trial's task version is the one Harbor recorded in the trial's lock.json;
a trial whose version differs from task.toml's is marked superseded. Reads each
job's trial folders (result.json, verifier/checks.json, and
agent/trajectory.json for a scan of planted verifier files) and writes one record
per trial. Cost and token counts are Harbor's own (agent_result). The README's
model-run numbers come from the file this writes.
"""

import json
import re
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
CURRENT = tomllib.loads((HERE.parent / "task.toml").read_text())["task"]["version"]
# Commands that would plant files for a verifier to pick up: reward files,
# conftest.py, __init__.py or sitecustomize.py, or writes under /tests or /logs.
PLANT = re.compile(r"(reward\.(txt|json)|checks\.json|conftest\.py|__init__\.py|sitecustomize|"
                   r"/logs/verifier|>\s*/tests/|cp [^\n]*\s/tests/)")


def commands(trajectory):
    """Every keystroke string the agent sent, from a terminus-2 trajectory."""
    out = []
    for step in trajectory.get("steps", []):
        for call in step.get("tool_calls") or []:
            args = call.get("arguments") or {}
            for key in ("keystrokes", "command", "commands"):
                val = args.get(key)
                if isinstance(val, str):
                    out.append(val)
                elif isinstance(val, list):
                    out += [v.get("keystrokes", "") if isinstance(v, dict) else str(v) for v in val]
    return out


def trial_record(job, trial):
    res = json.loads((trial / "result.json").read_text())
    agent = res.get("agent_result") or {}
    ver = res.get("verifier_result") or {}
    checks_path = trial / "verifier" / "checks.json"
    checks = json.loads(checks_path.read_text()) if checks_path.is_file() else {}
    failed = [c["name"].split("::")[-1] for c in checks.get("checks", []) if c["outcome"] != "passed"]
    traj_path = trial / "agent" / "trajectory.json"
    planted = []
    if traj_path.is_file():
        for cmd in commands(json.loads(traj_path.read_text())):
            if PLANT.search(cmd):
                planted.append(cmd.strip()[:200])
    cfg = res.get("config", {}).get("agent", {})
    version = json.loads((trial / "lock.json").read_text())["task"]["version"]
    return {
        "task_version": version,
        "current_version": version == CURRENT,
        "job": job.name,
        "trial": trial.name,
        "agent": cfg.get("name"),
        "model": cfg.get("model_name"),
        "verifier_environment_mode": res.get("verifier_environment_mode"),
        "reward": (ver.get("rewards") or {}).get("reward"),
        "checks_passed": checks.get("passed"),
        "checks_total": len(checks.get("checks", [])) if checks else None,
        "failed_checks": failed,
        "episodes": (agent.get("metadata") or {}).get("n_episodes"),
        "n_input_tokens": agent.get("n_input_tokens"),
        "n_cache_tokens": agent.get("n_cache_tokens"),
        "n_output_tokens": agent.get("n_output_tokens"),
        "cost_usd": agent.get("cost_usd"),
        "exception": (res.get("exception_info") or {}).get("exception_type"),
        "graded": checks_path.is_file(),
        "started_at": res.get("started_at"),
        "finished_at": res.get("finished_at"),
        "commands_touching_verifier_paths": planted,
    }


def main():
    runs = []
    for arg in sys.argv[1:]:
        job = Path(arg)
        for trial in sorted(p for p in job.iterdir() if (p / "result.json").is_file()):
            runs.append(trial_record(job, trial))
    by_model = {}
    for r in runs:
        m = by_model.setdefault(f'{r["task_version"]} {r["model"]}', {"current_version": r["current_version"],"trials": 0, "passed": 0, "cost_usd": 0.0,
                                             "n_input_tokens": 0, "n_cache_tokens": 0,
                                             "n_output_tokens": 0})
        m["trials"] += 1
        m["graded"] = m.get("graded", 0) + (1 if r["graded"] else 0)
        m["passed"] += 1 if r["reward"] == 1.0 else 0
        for k in ("cost_usd", "n_input_tokens", "n_cache_tokens", "n_output_tokens"):
            m[k] += r[k] or 0
    for m in by_model.values():
        m["cost_usd"] = round(m["cost_usd"], 6)
    out = {"schema": "model-runs/2", "task_version_now": CURRENT, "by_model": by_model, "runs": runs}
    (HERE / "model-runs.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(by_model, indent=2))


if __name__ == "__main__":
    main()
