#!/bin/bash
# Never lets the firmware version go down, so a rollback to 1.9.7 keeps the 1.10.x units.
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
patch('            version = new\n',
      '            version = max(version, new, key=version_key)\n')
open(p, "w").write(s)
PY
python3 /tmp/reconcile_decoy.py
