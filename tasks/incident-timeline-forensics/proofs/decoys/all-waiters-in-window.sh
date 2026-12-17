#!/bin/bash
# Mistake: counts every session that logged a lock wait during the incident, including an unrelated wait on another table whose holder never waited on the root backend.
set -euo pipefail
python3 - <<'PY'
import sys
sys.path.insert(0, "/solution")
import analyze

def everyone(root_sid, waits, t_lock, t_release):
    return {w["sid"] for w in waits if t_lock <= w["msg_t"] <= t_release} - {root_sid}

analyze.blocked_backends = everyone
analyze.main()
PY
