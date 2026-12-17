#!/bin/bash
# Mistake: follows lock waits by pid instead of by session, so reused pids merge two blocked sessions into one and a holder pid is attached to the wrong session.
set -euo pipefail
python3 - <<'PY'
import sys
sys.path.insert(0, "/solution")
import analyze

def by_pid(root_sid, waits, t_lock, t_release):
    root_pid = int(root_sid.split(".")[1], 16)
    sel = [w for w in waits if t_lock <= w["msg_t"] <= t_release]
    found = set()
    while True:
        more = {w["pid"] for w in sel if root_pid in w["holders"] or found & set(w["holders"])} - found - {root_pid}
        if not more:
            return found
        found |= more

analyze.blocked_backends = by_pid
analyze.main()
PY
