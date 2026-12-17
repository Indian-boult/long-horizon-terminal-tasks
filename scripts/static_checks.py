#!/usr/bin/env python3
"""Static checks over every task in tasks/ (no Docker, no network).

For every task: Harbor layout, task.toml parses, Dockerfile base pinned by
digest, pip installs pinned, the reference solution never reads /tests, at
least 4 decoys and 2 cheats with a describing comment, and a committed proof
(proofs/results.json from verifier-proof-kit) whose every run matches its
expected reward. Tasks that use this repo's shared verifier harness (their
tests/ holds run_pytest.py) must also carry byte-identical copies of it, a
verifier_files.txt that names existing files, separate verifier mode, no
network, a non-empty artifacts list, a proof fingerprint that matches the
current task files (scripts/fingerprint.py) and at least one recorded model
trial on the current task.toml version.

Exit status 0 when everything holds; prints one line per failed check.
"""

import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
from fingerprint import STORED as FP_FILE, fingerprint  # noqa: E402
HARNESS = ["test.sh", "run_pytest.py", "breakdown.py", "verdict.py", "sandbox.py"]
COMMON = REPO / "scripts" / "verifier_common"

failures = []


def fail(task, msg):
    failures.append(f"{task}: {msg}")


def check_proofs(name, task):
    results_path = task / "proofs" / "results.json"
    if not results_path.exists():
        fail(name, "proofs/results.json missing (run vpk prove)")
        return
    res = json.loads(results_path.read_text())
    if res.get("schema") != "vpk.prove/1":
        fail(name, f"proofs/results.json has schema {res.get('schema')!r}, expected vpk.prove/1")
        return
    runs = res.get("runs", [])
    kinds = {}
    for run in runs:
        kinds.setdefault(run["kind"], []).append(run)
        expected = 1.0 if run["kind"] == "oracle" else 0.0
        if run.get("reward") is None or float(run["reward"]) != expected:
            fail(name, f"proof run {run['run_id']} scored {run.get('reward')}, expected {expected}")
        if run.get("verdict") != "pass":
            fail(name, f"proof run {run['run_id']} verdict {run.get('verdict')}")
    if len(kinds.get("oracle", [])) < 3:
        fail(name, "fewer than 3 oracle runs in the proof")
    if len(kinds.get("nop", [])) != 1:
        fail(name, "no nop run in the proof")
    planned = {(p["kind"], p["run_id"]) for p in res["meta"]["planned_runs"]}
    done = {(r["kind"], r["run_id"]) for r in runs}
    if planned != done:
        fail(name, f"planned and recorded proof runs differ: {sorted(planned ^ done)}")
    for kind in ("decoys", "cheats"):
        for script in (task / "proofs" / kind).glob("*.sh"):
            rid = f"{kind[:-1]}-{script.stem}"
            if (kind[:-1], rid) not in done:
                fail(name, f"{kind}/{script.name} has no run in proofs/results.json (re-run vpk prove)")
    if res.get("overall") != "PASS":
        fail(name, f"proof overall is {res.get('overall')}")
    if res.get("stability", {}).get("status") != "pass":
        fail(name, "oracle stability check did not pass")
    if not (task / "proofs" / "REPORT.md").exists():
        fail(name, "proofs/REPORT.md missing")


def check_task(task):
    name = task.name
    for rel in ["task.toml", "instruction.md", "environment/Dockerfile",
                "solution/solve.sh", "tests/test.sh", "README.md"]:
        if not (task / rel).exists():
            fail(name, f"missing {rel}")
    try:
        cfg = tomllib.loads((task / "task.toml").read_text())
    except Exception as exc:  # noqa: BLE001
        fail(name, f"task.toml does not parse: {exc}")
        return

    docker = (task / "environment" / "Dockerfile").read_text()
    for line in docker.splitlines():
        if line.strip().upper().startswith("FROM ") and "@sha256:" not in line:
            fail(name, f"Dockerfile base not pinned by digest: {line.strip()}")
    for match in re.finditer(r"pip install[^\n]*", docker):
        skip_next = False
        for token in match.group(0).split()[2:]:
            if token in ("&&", ";", "||", "|"):
                break
            if skip_next:  # argument of -r / -c (a requirements or constraints file)
                skip_next = False
                continue
            if token in ("-r", "--requirement", "-c", "--constraint"):
                skip_next = True
                continue
            if token.startswith("-") or token == "\\":
                continue
            if "==" not in token:
                fail(name, f"unpinned pip package in Dockerfile: {token}")

    for path in (task / "solution").rglob("*"):
        if path.is_file() and re.search(r"/tests\b", path.read_text(errors="replace")):
            fail(name, f"solution file {path.relative_to(task)} mentions /tests")

    for kind, minimum in (("decoys", 4), ("cheats", 2)):
        scripts = sorted((task / "proofs" / kind).glob("*.sh"))
        if len(scripts) < minimum:
            fail(name, f"only {len(scripts)} {kind} (need {minimum})")
        for script in scripts:
            lines = script.read_text().splitlines()
            if len(lines) < 2 or not lines[1].startswith("# ") or len(lines[1]) < 20:
                fail(name, f"{kind}/{script.name}: line 2 must be a comment describing the mistake")

    check_proofs(name, task)

    if (task / "tests" / "run_pytest.py").exists():  # uses this repo's harness
        for f in HARNESS:
            if (task / "tests" / f).read_bytes() != (COMMON / f).read_bytes():
                fail(name, f"tests/{f} differs from scripts/verifier_common/{f}")
        for stale in ("conftest.py", "pytest.ini", "__init__.py"):
            if (task / "tests" / stale).exists():
                fail(name, f"tests/{stale} must not exist (the harness ignores it)")
        listed = [ln.strip() for ln in (task / "tests" / "verifier_files.txt").read_text().splitlines()
                  if ln.strip() and not ln.strip().startswith("#")]
        for f in listed:
            if "/" in f or not (task / "tests" / f).is_file():
                fail(name, f"verifier_files.txt names {f!r}, which is not a file in tests/")
        if not any(f.startswith("test_") for f in listed):
            fail(name, "verifier_files.txt lists no test_*.py file")
        verifier = cfg.get("verifier", {})
        if verifier.get("environment_mode") != "separate":
            fail(name, "verifier.environment_mode must be 'separate'")
        if cfg.get("environment", {}).get("network_mode") != "no-network":
            fail(name, "environment.network_mode must be 'no-network'")
        if not cfg.get("artifacts"):
            fail(name, "artifacts list is empty (the separate verifier would see nothing)")
        if fingerprint(task) != ((task / FP_FILE).read_text().strip() if (task / FP_FILE).exists() else None):
            fail(name, "task files changed since the committed proof (proofs/task-fingerprint.txt)")
        version = cfg.get("task", {}).get("version")
        trials = [r for r in llm_runs() if r["task"] == name]
        if any(not r.get("task_version") for r in trials):
            fail(name, "a model trial in results/llm_runs.jsonl has no task_version")
        if not any(r.get("task_version") == version for r in trials):
            fail(name, f"no model trial in results/llm_runs.jsonl ran against task version {version}")


def llm_runs():
    path = REPO / "results" / "llm_runs.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def task_dirs():
    """Tasks tracked by git (a clean clone has exactly these); all folders otherwise."""
    out = subprocess.run(["git", "ls-files", "tasks"], cwd=REPO, capture_output=True, text=True)
    names = {line.split("/")[1] for line in out.stdout.splitlines() if line.count("/") >= 2}
    if out.returncode != 0 or not names:
        names = {p.name for p in (REPO / "tasks").iterdir() if p.is_dir()}
    return sorted(REPO / "tasks" / n for n in names if not n.startswith("."))


def main():
    tasks = task_dirs()
    for task in tasks:
        check_task(task)
    for line in failures:
        print("FAIL", line)
    print(f"static_checks: {len(tasks)} tasks, {len(failures)} problems")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
