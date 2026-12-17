#!/bin/bash
# Attaches calibration offsets to the device id the serial had at calibration time instead of to the physical serial.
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
patch('            calibrations[cal_id] = (parse_instant(stamp), serial, offsets)\n',
      '            when = parse_instant(stamp)\n            device = next(d for d, sn, _s, a, b in registry if sn == serial and a <= when and (b is None or when < b))\n            calibrations[cal_id] = (when, device, offsets)\n')
patch('            value += offset_at(cal, serial, "temperature_c", instant)\n',
      '            value += offset_at(cal, device, "temperature_c", instant)\n')
patch('            value += offset_at(cal, serial, "humidity_pct", instant)\n',
      '            value += offset_at(cal, device, "humidity_pct", instant)\n')
open(p, "w").write(s)
PY
python3 /tmp/reconcile_decoy.py
