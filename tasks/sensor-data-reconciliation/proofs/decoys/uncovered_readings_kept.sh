#!/bin/bash
# Keeps readings that no registry interval covers (bench, storeroom), attributing them to the device id's latest registration.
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
patch('            return serial, site\n    return None\n',
      '            return serial, site\n    rows = [r for r in registry if r[0] == device_id]\n    return (rows[-1][1], rows[-1][2]) if rows else None\n')
open(p, "w").write(s)
PY
python3 /tmp/reconcile_decoy.py
