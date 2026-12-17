#!/bin/bash
# Applies each CLOCKSYNC skew to the readings after the sync (until the next one) instead of back to the previous sync.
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
patch('    previous = None\n    for when, skew in syncs.get(serial, []):\n        if (previous is None or stamped > previous) and stamped <= when:\n            return skew\n        previous = when\n    return 0\n',
      '    current = 0\n    for when, skew in syncs.get(serial, []):\n        if when < stamped:\n            current = skew\n    return current\n')
open(p, "w").write(s)
PY
python3 /tmp/reconcile_decoy.py
