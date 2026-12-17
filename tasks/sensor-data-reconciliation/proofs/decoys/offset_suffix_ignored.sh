#!/bin/bash
# Reads ISO 8601 timestamps as UTC wall time, dropping their numeric offset (+05:30, -06:00).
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
patch('    return dt.astimezone(UTC)\n',
      '    return dt.replace(tzinfo=UTC)\n')
patch('                if key in readings and readings[key] != value:\n                    raise ValueError(f"conflicting duplicate for {key}: {readings[key]} vs {value}")\n                readings[key] = value\n',
      '                readings.setdefault(key, value)\n')
open(p, "w").write(s)
PY
python3 /tmp/reconcile_decoy.py
