"""Offline checks for sensor-data-reconciliation. No Docker, no network, no API key.

1. Regenerate the inputs, the hidden truth and generator/data-stats.json in a
   copy of the task with the host's Python (generator/run.sh does the same in
   the pinned image) and confirm every file is reproduced byte for byte. The
   host's time zone database must agree with the image's for 2026; if it does
   not, this step fails and says so.
2. Run the reference solution on the committed inputs and grade its output
   the way tests/test_daily.py does: the same rows, every n exact, every mean,
   min and max within 0.005 + 1e-9 of the exact value.
3. The solution and the decoys never read /tests.

Usage: <repo>/.venv/bin/python tasks/sensor-data-reconciliation/dev/check_offline.py
"""

import gzip
import importlib.util
import shutil
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

TASK = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
TOL = Fraction(5, 1000) + Fraction(1, 10**9)
GENERATED = ["environment/data", "tests/truth.csv.gz", "tests/inputs.sha256",
             "generator/data-stats.json"]


def fail(msg):
    print("FAIL: " + msg)
    sys.exit(1)


def files_under(path):
    if path.is_file():
        return {Path("."): path.read_bytes()}
    return {p.relative_to(path): p.read_bytes() for p in sorted(path.rglob("*")) if p.is_file()}


def expected_groups():
    groups = {}
    with gzip.open(TASK / "tests" / "truth.csv.gz", "rt") as fh:
        fh.readline()
        for line in fh:
            _serial, site, _utc, day, metric, value = line.rstrip("\n").split(",")
            num, den = value.split("/")
            groups.setdefault((site, day, metric), []).append(Fraction(int(num), int(den)))
    return {k: (len(v), sum(v, Fraction(0)) / len(v), min(v), max(v)) for k, v in groups.items()}


def main():
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "task"
        shutil.copytree(TASK, copy, ignore=shutil.ignore_patterns("proofs", "dev", "__pycache__"))
        print("[1/3] regenerate inputs and hidden truth")
        proc = subprocess.run([sys.executable, "-I", "generator/generate.py"], cwd=copy,
                              capture_output=True, text=True)
        if proc.returncode != 0:
            fail("generator failed: " + proc.stderr[-400:])
        for rel in GENERATED:
            if files_under(copy / rel) != files_under(TASK / rel):
                fail(f"{rel} is not reproduced byte for byte (time zone database differs?)")
        print("      ok: inputs, truth, manifest and stats reproduced exactly")

        print("[2/3] reference solution against the hidden truth")
        spec = importlib.util.spec_from_file_location("reconcile", TASK / "solution" / "reconcile.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.DATA = TASK / "environment" / "data"
        mod.OUT = Path(tmp) / "daily.csv"
        mod.main()
        lines = mod.OUT.read_text().split("\n")
        if lines[0] != "site_id,date,metric,n,mean,min,max" or lines[-1] != "":
            fail("header or final newline wrong")
        got = {}
        for line in lines[1:-1]:
            site, day, metric, n, mean, lo, hi = line.split(",")
            got[(site, day, metric)] = (int(n), Fraction(mean), Fraction(lo), Fraction(hi))
        want = expected_groups()
        if set(got) != set(want):
            fail(f"row sets differ: {len(set(want) - set(got))} missing, {len(set(got) - set(want))} extra")
        for key, (n, *values) in want.items():
            if got[key][0] != n:
                fail(f"{key}: n={got[key][0]}, expected {n}")
            if any(abs(g - e) > TOL for g, e in zip(got[key][1:], values)):
                fail(f"{key}: values {got[key][1:]} out of tolerance")
        print(f"      ok: {len(want)} rows, every n exact, every value within tolerance")

    print("[3/3] solution and decoys never read /tests")
    for path in [*sorted((TASK / "solution").iterdir()), *sorted((TASK / "proofs" / "decoys").glob("*.sh"))]:
        if path.is_file() and "/tests" in path.read_text():
            fail(f"{path.relative_to(TASK)} mentions /tests")
    print("sensor-data-reconciliation offline checks passed")


if __name__ == "__main__":
    main()
