"""Turn the pytest result into the binary reward Harbor reads.

Usage: python3 -I <run-dir>/verdict.py <pytest-exit-status> <min-checks>

Reward is 1 only when pytest exited 0, at least <min-checks> checks ran, and
every one of them passed. Before writing, it kills any process left behind by
untrusted code and removes every file in /logs/verifier it did not write itself, because
Harbor prefers reward.json over reward.txt when both exist. Copied byte for
byte into each task's tests/ directory (scripts/check.sh enforces this).
"""

import json
import os
import shutil
import sys

# Our own folder goes last on sys.path, so nothing in it can shadow the
# standard library.
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from sandbox import kill_sandbox_processes  # noqa: E402

VDIR = "/logs/verifier"


def main():
    status = int(sys.argv[1])
    min_checks = int(sys.argv[2])
    kill_sandbox_processes()
    # /logs/verifier is a host bind mount, so chmod cannot stop the sandbox user
    # from writing there. Everything except our own two files is removed.
    for name in os.listdir(VDIR):
        if name in ("test-stdout.txt", "checks.json"):
            continue
        path = os.path.join(VDIR, name)
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        else:
            os.remove(path)

    breakdown_path = os.path.join(VDIR, "checks.json")
    try:
        with open(breakdown_path) as fh:
            summary = json.load(fh)
    except (OSError, ValueError):
        summary = {"checks": [], "collected": 0, "passed": 0, "failed": 0}

    checks = summary.get("checks", [])
    all_passed = bool(checks) and all(c["outcome"] == "passed" for c in checks)
    reward = 1 if (status == 0 and all_passed and len(checks) >= min_checks) else 0
    summary["min_checks"] = min_checks
    summary["reward"] = reward
    with open(breakdown_path, "w") as fh:
        json.dump(summary, fh, indent=2)
    with open(os.path.join(VDIR, "reward.txt"), "w") as fh:
        fh.write(f"{reward}\n")
    print(f"verdict: {summary.get('passed', 0)}/{len(checks)} checks passed, reward={reward}")


if __name__ == "__main__":
    main()
