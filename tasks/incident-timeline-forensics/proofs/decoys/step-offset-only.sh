#!/bin/bash
# Mistake: subtracts the amount the clock was stepped back by from every worker line before the step, as if the clock had been off by that much all night.
set -euo pipefail
python3 - <<'PY'
import sys
sys.path.insert(0, "/solution")
import analyze

def step_amount(lines):
    ahead = 0
    for line in lines:
        m = analyze.STEPPED_RE.search(line["msg"])
        if m:
            ahead = -round(float(m.group(1)) * 1000)
    return ahead

def step_only(lines):
    ahead = step_amount(lines)
    _meas, step_idx = analyze.clock_measurements(lines)
    for i, line in enumerate(lines):
        line["t"] = line["printed"] - ahead if step_idx is not None and i < step_idx else line["printed"]
    return lines

analyze.apply_clock_correction = step_only
analyze.STRICT_MATCH = False   # takes the closest worker connection
analyze.main()
PY
