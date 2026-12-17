#!/bin/bash
# Adds the CLOCKSYNC skew to v1 times instead of subtracting it.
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
patch('                    instant -= timedelta(seconds=skew_for(syncs, hit[0], instant))\n',
      '                    instant += timedelta(seconds=skew_for(syncs, hit[0], instant))\n')
open(p, "w").write(s)
PY
python3 /tmp/reconcile_decoy.py
