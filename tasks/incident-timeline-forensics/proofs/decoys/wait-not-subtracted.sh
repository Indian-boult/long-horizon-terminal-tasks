#!/bin/bash
# Mistake: uses the time of the lock wait message as the time the backend began waiting, without subtracting the reported wait.
set -euo pipefail
python3 - <<'PY'
import sys
sys.path.insert(0, "/solution")
import analyze

analyze.wait_start = lambda w: w["msg_t"]
analyze.main()
PY
