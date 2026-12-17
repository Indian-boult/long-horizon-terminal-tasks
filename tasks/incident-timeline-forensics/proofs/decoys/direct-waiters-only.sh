#!/bin/bash
# Mistake: counts only sessions whose lock-wait DETAIL names the root backend, missing those queued behind another waiter (tuple-lock waits).
set -euo pipefail
python3 - <<'PY'
import sys
sys.path.insert(0, "/solution")
import analyze

def direct_only(root_sid, waits, t_lock, t_release):
    return {w["sid"] for w in waits if root_sid in w["holder_sids"] and t_lock <= w["msg_t"] <= t_release}

analyze.blocked_backends = direct_only
analyze.main()
PY
