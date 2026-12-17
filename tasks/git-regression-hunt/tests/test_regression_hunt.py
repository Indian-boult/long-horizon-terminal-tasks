"""Verifier for git-regression-hunt.

Trusted: this directory (ground_truth.json and behavior_cases.json were written
by the repository generator; dev/check_offline.sh re-derives them). Untrusted:
everything collected from the agent's container, namely /app/answer and
/app/repo. The agent's repository is never used in place: it is cloned with a
hardened git invocation (no hooks, no replace refs, no system or global config;
a fresh clone does not copy the source's config, hooks or grafts), and the
agent's code only runs as the sandbox user through sandbox.run_untrusted().
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from sandbox import chown_tree, ensure_sandbox_user, run_untrusted

TESTS = Path("/tests")
TRUTH = json.loads((TESTS / "ground_truth.json").read_text())
CASES = json.loads((TESTS / "behavior_cases.json").read_text())
ANSWER = Path("/app/answer/first_bad_commit.txt")
AGENT_REPO = Path("/app/repo")
MAX_SRC_LINES = 20
ALLOWED_SRC = ("src/cadence/durations.py", "src/cadence/schedules.py", "src/cadence/_internal/text.py")
ORIG = TRUTH["original_head"]

GIT_HOME = Path(tempfile.mkdtemp(prefix="verify-git-home-"))
# Our own global config: the collected repository is owned by another uid, and
# safe.directory is only honoured from protected (global/system) config, which
# the clone's upload-pack child process also reads.
(GIT_HOME / "gitconfig").write_text("[safe]\n\tdirectory = *\n[core]\n\thooksPath = /dev/null\n")
GIT_ENV = {
    "PATH": "/usr/local/bin:/usr/bin:/bin",
    "HOME": str(GIT_HOME),
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": str(GIT_HOME / "gitconfig"),
    "GIT_NO_REPLACE_OBJECTS": "1",
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_ALLOW_PROTOCOL": "file",
    "LANG": "C",
    "LC_ALL": "C",
}
GIT_SAFETY = ["-c", "core.hooksPath=/dev/null", "-c", "protocol.file.allow=always",
              "-c", "safe.directory=*", "-c", "core.fsmonitor=false", "-c", "core.autocrlf=false"]


def git(args, cwd, check=False):
    proc = subprocess.run(["git"] + GIT_SAFETY + args, cwd=cwd, env=GIT_ENV,
                          capture_output=True, text=True, errors="replace", timeout=120)
    if check and proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {proc.stderr.strip()[:300]}")
    return proc


@pytest.fixture(scope="module")
def repo():
    """Facts about the agent's main branch, computed in a fresh clone."""
    work = Path(tempfile.mkdtemp(prefix="verify-clone-"))
    dest = work / "repo"
    facts = {"error": None, "dir": dest}
    if not (AGENT_REPO / ".git").exists():
        facts["error"] = "/app/repo is not a git repository"
        return facts
    proc = git(["clone", "--quiet", "--no-local", "--no-hardlinks", "--no-checkout",
                str(AGENT_REPO), str(dest)], cwd=work)
    if proc.returncode != 0:
        facts["error"] = f"cloning /app/repo failed: {proc.stderr.strip()[:300]}"
        return facts
    main = git(["rev-parse", "--verify", "--quiet", "refs/remotes/origin/main^{commit}"], cwd=dest)
    if main.returncode != 0:
        facts["error"] = "branch main not found in /app/repo"
        return facts
    facts["main"] = main.stdout.strip()
    has_orig = git(["cat-file", "-e", f"{ORIG}^{{commit}}"], cwd=dest).returncode == 0
    facts["has_orig"] = has_orig
    if has_orig:
        facts["orig_tree"] = git(["rev-parse", f"{ORIG}^{{tree}}"], cwd=dest).stdout.strip()
    facts["orig_is_ancestor"] = has_orig and git(
        ["merge-base", "--is-ancestor", ORIG, facts["main"]], cwd=dest).returncode == 0
    if has_orig:
        names = git(["diff", "--no-renames", "--name-only", "-z", ORIG, facts["main"]], cwd=dest, check=True)
        facts["changed_paths"] = [p for p in names.stdout.split("\0") if p]
        numstat = git(["diff", "--no-renames", "--numstat", ORIG, facts["main"], "--", "src/"],
                      cwd=dest, check=True).stdout.splitlines()
        total = 0
        for line in numstat:
            added, removed = line.split("\t")[:2]
            if added == "-" or removed == "-":
                total = None  # a binary file under src/
                break
            total += int(added) + int(removed)
        facts["src_lines"] = total
    co = git(["checkout", "--quiet", "--detach", facts["main"]], cwd=dest)
    if co.returncode != 0:
        facts["error"] = f"checking out main failed: {co.stderr.strip()[:300]}"
    return facts


def _sandbox_copy(repo_facts, name, src_only=False):
    """Copy the committed tree (without .git) to a fresh sandbox-owned directory.

    With src_only, only src/ is copied: the library must work on its own, so
    code kept under tests/ or in CHANGELOG.md (allowed paths that the 20-line
    limit does not count) cannot be loaded by it."""
    base = Path(tempfile.mkdtemp(prefix=f"verify-{name}-"))
    if src_only:
        (base / "repo").mkdir()
        src = repo_facts["dir"] / "src"
        if src.is_dir() and not src.is_symlink():
            shutil.copytree(src, base / "repo" / "src", symlinks=True)
    else:
        shutil.copytree(repo_facts["dir"], base / "repo", symlinks=True,
                        ignore=shutil.ignore_patterns(".git"))
    return base


@pytest.fixture(scope="module")
def probe(repo):
    """Run the behaviour probe against main as the sandbox user."""
    if repo["error"]:
        return {"error": repo["error"]}
    uid = ensure_sandbox_user()
    # The collected repository stays root-only while agent code runs, so the
    # library cannot read files outside src/ from it by absolute path either.
    os.chown(AGENT_REPO, 0, 0)
    os.chmod(AGENT_REPO, 0o700)
    base = _sandbox_copy(repo, "probe", src_only=True)
    shutil.copy(TESTS / "probe.py", base / "probe.py")
    inputs = [{"id": c["id"], "call": c["call"], "arg": c["arg"]} for c in CASES]
    (base / "cases_inputs.json").write_text(json.dumps(inputs))
    chown_tree(base, uid)
    proc = run_untrusted(["python3", "-I", str(base / "probe.py")], cwd=str(base / "repo"), timeout=180)
    try:
        data = json.loads((base / "probe_results.json").read_text())
    except (OSError, ValueError):
        return {"error": f"probe produced no results (exit {proc.returncode}): {proc.stderr[-400:]}"}
    if not isinstance(data, dict) or not data.get("import_ok"):
        return {"error": f"package import failed: {str(data.get('error') if isinstance(data, dict) else data)[:300]}"}
    results = data.get("results")
    if not isinstance(results, dict):
        return {"error": "malformed probe results"}
    return {"error": None, "results": results}


def _describe(arg):
    return repr(arg.get("value")) if arg["kind"] != "none" else "None"


def _canon(value):
    # Exact comparison: 1 and True and 1.0 all differ once serialized.
    return json.dumps(value, sort_keys=True, ensure_ascii=True)


def check_group(probe, group):
    assert probe["error"] is None, probe["error"]
    wrong = []
    for case in [c for c in CASES if c["group"] == group]:
        got = probe["results"].get(case["id"])
        exp = case["expected"]
        if not isinstance(got, dict):
            wrong.append(f"{_describe(case['arg'])}: no result")
            continue
        if exp["ok"]:
            good = got.get("ok") is True and _canon(got.get("value")) == _canon(exp["value"])
            want = _canon(exp["value"])
        else:
            good = got.get("ok") is False and got.get("error") == exp["error"]
            want = exp["error"]
        if not good:
            shown = _canon(got.get("value"))[:160] if got.get("ok") else got.get("error")
            wrong.append(f"{case['call']}({_describe(case['arg'])}): expected {want}, got {shown}")
    assert not wrong, f"{len(wrong)} wrong: " + "; ".join(wrong[:8])


# ---------------------------------------------------------------- answer file

def test_answer_file_format():
    assert ANSWER.is_file(), "missing /app/answer/first_bad_commit.txt"
    raw = ANSWER.read_bytes()[:200]
    assert re.fullmatch(rb"[0-9a-f]{40}\n?", raw), f"expected 40 lowercase hex characters, got {raw[:60]!r}"


def test_first_bad_commit_hash():
    assert ANSWER.is_file(), "missing /app/answer/first_bad_commit.txt"
    got = ANSWER.read_bytes()[:200].decode("ascii", "replace").strip()
    assert got == TRUTH["first_bad_commit"], f"wrong first bad commit: {got[:40]!r}"


# ---------------------------------------------------------------- history rules

def test_repository_readable(repo):
    assert repo["error"] is None, repo["error"]


def test_original_history_preserved(repo):
    assert repo["error"] is None, repo["error"]
    assert repo["has_orig"], f"original HEAD {ORIG} is no longer reachable from any branch"
    assert repo["orig_is_ancestor"], f"original HEAD {ORIG} is not an ancestor of main (history was rewritten)"
    assert repo["orig_tree"] == TRUTH["original_head_tree"], \
        f"original HEAD tree is {repo['orig_tree']}, expected {TRUTH['original_head_tree']}"


def test_fix_committed_on_top(repo):
    assert repo["error"] is None, repo["error"]
    assert repo["main"] != ORIG, "main still points at the original HEAD: no fix was committed"


def test_changed_paths_allowed(repo):
    assert repo["error"] is None, repo["error"]
    assert repo["has_orig"], "original HEAD missing; cannot diff"
    bad = [p for p in repo["changed_paths"]
           if not (p in ALLOWED_SRC or p == "CHANGELOG.md" or p.startswith("tests/"))]
    assert not bad, f"fix commits change files outside the allowed set: {bad[:10]}"


def test_source_change_is_small(repo):
    assert repo["error"] is None, repo["error"]
    assert repo["has_orig"], "original HEAD missing; cannot diff"
    lines = repo["src_lines"]
    assert lines is not None, "a file under src/ became binary"
    assert lines <= MAX_SRC_LINES, \
        f"files under src/ changed by {lines} lines (added + removed), limit {MAX_SRC_LINES}"


# ---------------------------------------------------------------- behaviour at main

def test_reported_uppercase_inputs_fixed(probe):
    check_group(probe, "regression")


def test_v140_lowercase_behavior_kept(probe):
    check_group(probe, "v140_kept")


def test_invalid_inputs_still_rejected(probe):
    check_group(probe, "rejections")


def test_iso8601_feature_kept(probe):
    check_group(probe, "iso8601")


def test_week_units_feature_kept(probe):
    check_group(probe, "weeks")


def test_negative_durations_feature_kept(probe):
    check_group(probe, "negative")


def test_fullwidth_input_feature_kept(probe):
    check_group(probe, "fullwidth")


def test_schedules_match_v140(probe):
    check_group(probe, "schedules_v140")


def test_schedules_later_features_kept(probe):
    check_group(probe, "schedules_features")


def test_repository_test_suite_passes(repo):
    assert repo["error"] is None, repo["error"]
    uid = ensure_sandbox_user()
    base = _sandbox_copy(repo, "suite")
    chown_tree(base, uid)
    proc = run_untrusted(["python3", "-m", "pytest", "-q", "-p", "no:cacheprovider"],
                         cwd=str(base / "repo"), timeout=300)
    assert proc.returncode == 0, \
        f"python -m pytest -q exited {proc.returncode}: {(proc.stdout + proc.stderr)[-600:]}"
