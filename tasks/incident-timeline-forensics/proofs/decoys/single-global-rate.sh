#!/bin/bash
# Mistake: fits one drift rate (least squares) to all of chronyd's measurements before the step, although the rate changed during the night.
set -euo pipefail
python3 - <<'PY'
import sys
sys.path.insert(0, "/solution")
import analyze

def global_fit(meas, printed):
    n = len(meas)
    mx = sum(x for x, _ in meas) / n
    my = sum(y for _, y in meas) / n
    slope = sum((x - mx) * (y - my) for x, y in meas) / sum((x - mx) ** 2 for x, _ in meas)
    return my + slope * (printed - mx)

analyze.offset_at = global_fit
analyze.STRICT_MATCH = False   # takes the closest worker connection
analyze.main()
PY
