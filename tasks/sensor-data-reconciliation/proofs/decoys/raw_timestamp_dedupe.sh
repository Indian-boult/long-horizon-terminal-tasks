#!/bin/bash
# Deduplicates on the timestamp text, so the same reading written as epoch seconds and as ISO 8601 counts twice.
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
patch('                key = (device, instant)\n',
      '                key = (device, ts_raw, instant)\n')
patch('    for (device, instant), (temp, rh) in readings.items():\n',
      '    for (device, _raw, instant), (temp, rh) in readings.items():\n')
open(p, "w").write(s)
PY
python3 /tmp/reconcile_decoy.py
