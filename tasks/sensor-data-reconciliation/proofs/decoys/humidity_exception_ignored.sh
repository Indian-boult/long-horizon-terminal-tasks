#!/bin/bash
# Applies the 1.10.0 unit change to humidity too, missing the release-note exception that 1.10.0 still writes a fraction.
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
patch('    return temp_in_c(version) and version.strip() != NEW_UNITS_FROM\n',
      '    return temp_in_c(version)\n')
open(p, "w").write(s)
PY
python3 /tmp/reconcile_decoy.py
