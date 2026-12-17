#!/bin/bash
# Mistake: treats every 5xx in the incident window as affected, including the unrelated 500s from a validation bug.
set -euo pipefail
python3 - <<'PY'
import sys
sys.path.insert(0, "/solution")
import analyze

def any_5xx(requests, t_lock, t_release):
    return [r for r in requests.values() if r["status"] >= 500 and t_lock <= r["start"] <= t_release]

analyze.affected_requests = any_5xx
analyze.main()
PY
