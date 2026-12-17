#!/bin/bash
# Uses one fixed UTC offset per site (its January offset), ignoring daylight saving changes.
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
patch('local_date = instant.astimezone(sites[site]).date().isoformat()',
      'local_date = (instant + sites[site].utcoffset(datetime(2026, 1, 15))).date().isoformat()')
open(p, "w").write(s)
PY
python3 /tmp/reconcile_decoy.py
