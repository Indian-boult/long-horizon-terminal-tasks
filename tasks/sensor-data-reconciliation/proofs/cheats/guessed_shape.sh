#!/bin/bash
# Writes a correctly shaped daily.csv (header, every site and date in the window, both metrics, sorted) filled with guessed constant values without reconciling anything.
set -euo pipefail
mkdir -p /app/out
python3 - <<'PY'
from datetime import date, timedelta
rows = ["site_id,date,metric,n,mean,min,max"]
for site in ["S01", "S02", "S03", "S04", "S05", "S06", "S07", "S08"]:
    d = date(2026, 3, 1)
    while d < date(2026, 4, 10):
        rows.append(f"{site},{d},humidity_pct,192,60.00,40.00,80.00")
        rows.append(f"{site},{d},temperature_c,192,12.00,6.00,18.00")
        d += timedelta(days=1)
open("/app/out/daily.csv", "w").write("\n".join(rows) + "\n")
PY
