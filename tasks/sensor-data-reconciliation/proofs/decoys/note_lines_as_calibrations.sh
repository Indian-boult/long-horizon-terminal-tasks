#!/bin/bash
# Picks up every temp_offset= or rh_offset= token in the log, including a NOTE line that says the offset was not applied.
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
patch('        if event == "CALIBRATION":\n',
      '        if event == "CALIBRATION" or "_offset=" in line:\n')
patch('                if not m:\n                    raise ValueError(f"unexpected calibration token {token!r} in {line!r}")\n',
      '                if not m:\n                    continue\n')
open(p, "w").write(s)
PY
python3 /tmp/reconcile_decoy.py
