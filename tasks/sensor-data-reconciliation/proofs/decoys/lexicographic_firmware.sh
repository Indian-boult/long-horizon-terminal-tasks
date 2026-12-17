#!/bin/bash
# Compares firmware versions as strings, so 1.9.4 counts as newer than 1.10.0.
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
patch('def version_key(v):\n    return tuple(int(part) for part in v.strip().split("."))\n',
      'def version_key(v):\n    return v.strip()\n')
open(p, "w").write(s)
PY
python3 /tmp/reconcile_decoy.py
