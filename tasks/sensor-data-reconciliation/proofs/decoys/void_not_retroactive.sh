#!/bin/bash
# Treats VOID as taking effect at its own timestamp, so a voided calibration still applies before the VOID line.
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
patch('    voided = set()\n',
      '    voided = {}\n')
patch('            voided.add(parts[3])\n',
      '            voided[parts[3]] = parse_instant(stamp)\n')
patch('        if cal_id in voided:\n            continue\n        for metric, offset in offsets.items():\n            cal.setdefault((serial, metric), []).append((when, offset))\n',
      '        for metric, offset in offsets.items():\n            cal.setdefault((serial, metric), []).append((when, offset, voided.get(cal_id)))\n')
patch('    for when, offset in cal.get((serial, metric), []):\n        if when <= instant:\n',
      '    for when, offset, void_at in cal.get((serial, metric), []):\n        if void_at is not None and void_at <= instant:\n            continue\n        if when <= instant:\n')
open(p, "w").write(s)
PY
python3 /tmp/reconcile_decoy.py
