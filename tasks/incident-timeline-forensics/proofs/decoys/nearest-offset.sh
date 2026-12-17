#!/bin/bash
# Mistake: corrects each worker line by the offset of the nearest chronyd measurement instead of interpolating between the two measurements around it.
set -euo pipefail
python3 - <<'PY'
import sys
sys.path.insert(0, "/solution")
import analyze

def nearest(meas, printed):
    return min(meas, key=lambda m: abs(m[0] - printed))[1]

analyze.offset_at = nearest
analyze.STRICT_MATCH = False   # takes the closest worker connection
analyze.main()
PY
