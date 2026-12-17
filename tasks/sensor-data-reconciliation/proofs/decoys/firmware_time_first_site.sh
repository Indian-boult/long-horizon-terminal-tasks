#!/bin/bash
# Reads FIRMWARE wall times in the time zone of the sensor's first site, not the site it was installed at on the day of the event.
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
patch('        if start <= inst and (end is None or inst < end):\n            hits.append(inst)\n',
      '        hits.append(inst)\n        break\n')
open(p, "w").write(s)
PY
python3 /tmp/reconcile_decoy.py
