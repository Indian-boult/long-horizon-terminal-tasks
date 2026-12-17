#!/bin/bash
# Treats empty and NA as missing but keeps -999 sentinel values as real readings.
# Built as the reference reconciler (/solution/reconcile.py) with exactly this
# one mistake patched in, so a failure can only come from this mistake.
set -euo pipefail
cp /solution/reconcile.py /tmp/reconcile_decoy.py
python3 - <<'PY'
p = "/tmp/reconcile_decoy.py"
s = open(p).read()
def patch(old, new):
    global s
    assert s.count(old) == 1, "patch anchor not found: " + old
    s = s.replace(old, new)
patch('    if value == -999:\n        return None\n',
      '')
open(p, "w").write(s)
PY
python3 /tmp/reconcile_decoy.py
