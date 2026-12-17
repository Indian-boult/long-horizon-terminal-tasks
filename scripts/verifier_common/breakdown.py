"""Pytest plugin that records the outcome of every check.

One pytest test is one check. run_pytest.py passes this module to pytest as a
plugin object (conftest.py files are disabled with --noconftest), and the
summary lands in /logs/verifier/checks.json next to the binary reward. Copied
byte for byte into each task's tests/ directory; scripts/check.sh fails if a
copy drifts from this canonical version.
"""

import json
import os
import time

BREAKDOWN_PATH = os.environ.get("VERIFIER_BREAKDOWN", "/logs/verifier/checks.json")

_results = {}
_order = []
_started = time.time()


def _check_name(nodeid):
    # "test_answer.py::test_root_cause_request" -> "test_answer.py::test_root_cause_request"
    return nodeid.split("/")[-1]


def pytest_runtest_logreport(report):
    name = _check_name(report.nodeid)
    if name not in _results:
        _order.append(name)
        _results[name] = {"outcome": "passed", "detail": ""}
    entry = _results[name]
    if report.when == "call" and report.skipped:
        entry["outcome"] = "skipped"
    if report.failed:
        entry["outcome"] = "failed" if report.when == "call" else "error"
        text = report.longreprtext or ""
        # Keep the last lines of the assertion message; enough to see why.
        entry["detail"] = "\n".join(text.strip().splitlines()[-6:])[:1500]


def pytest_sessionfinish(session, exitstatus):
    checks = [{"name": n, **_results[n]} for n in _order]
    summary = {
        "collected": session.testscollected,
        "passed": sum(1 for c in checks if c["outcome"] == "passed"),
        "failed": sum(1 for c in checks if c["outcome"] in ("failed", "error")),
        "skipped": sum(1 for c in checks if c["outcome"] == "skipped"),
        "pytest_exit_status": int(exitstatus),
        "elapsed_sec": round(time.time() - _started, 2),
        "checks": checks,
    }
    os.makedirs(os.path.dirname(BREAKDOWN_PATH), exist_ok=True)
    if os.path.lexists(BREAKDOWN_PATH):  # never write through a planted symlink
        os.remove(BREAKDOWN_PATH)
    with open(BREAKDOWN_PATH, "w") as fh:
        json.dump(summary, fh, indent=2)
