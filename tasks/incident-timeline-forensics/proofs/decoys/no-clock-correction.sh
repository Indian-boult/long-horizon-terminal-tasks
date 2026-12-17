#!/bin/bash
# Mistake: trusts the worker's printed timestamps (ignores chronyd's measurements), so the root backend is matched to the wrong job.
set -euo pipefail
python3 - <<'PY'
import sys
sys.path.insert(0, "/solution")
import analyze

def no_correction(lines):
    for line in lines:
        line["t"] = line["printed"]
    return lines

analyze.apply_clock_correction = no_correction
analyze.main()
PY
