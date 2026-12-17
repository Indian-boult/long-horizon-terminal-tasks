"""Run the task's checks with pytest from a fresh folder.

Usage: python3 -I <run-dir>/run_pytest.py

test.sh copies only the files named in /tests/verifier_files.txt (plus the
shared harness) into a new mktemp folder and runs this script from there with
`python3 -I`, so nothing planted in /tests, /, /app or the working directory
can be imported. The folder is appended to sys.path (after the standard
library and site-packages), pytest ignores conftest.py and ini files, does not
auto-load plugins and imports test modules without touching sys.path. The
breakdown plugin is passed in as an object. Copied byte for byte into each
task's tests/ directory; scripts/check.sh enforces this.
"""

import os
import sys

RUN_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.append(RUN_DIR)

import pytest  # noqa: E402

import breakdown  # noqa: E402


def main():
    # Run inside the fresh folder so check names are stable
    # ("test_x.py::test_y"). The folder holds only files test.sh copied in, and
    # with -I the working directory is not on sys.path anyway.
    os.chdir(RUN_DIR)
    tests = sorted(name for name in os.listdir(RUN_DIR)
                   if name.startswith("test_") and name.endswith(".py"))
    if not tests:
        print("run_pytest: no test files in the run folder")
        return 4
    args = ["-c", "/dev/null", "--rootdir", RUN_DIR, "--noconftest",
            "--import-mode=importlib", "-p", "no:cacheprovider",
            "-q", "--tb=short", "-rA", *tests]
    return pytest.main(args, plugins=[breakdown])


if __name__ == "__main__":
    sys.exit(main())
