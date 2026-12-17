#!/bin/bash
# Groups readings by UTC calendar date instead of the site's local calendar date.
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
      'local_date = instant.date().isoformat()')
open(p, "w").write(s)
PY
python3 /tmp/reconcile_decoy.py
