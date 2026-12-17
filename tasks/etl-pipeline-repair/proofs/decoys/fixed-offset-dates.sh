#!/bin/bash
# Mistake: computes local_date from the stations.csv standard offset instead of the IANA zone (wrong for Chicago rides before the DST change).
# Starts from the reference fix and then makes this one mistake.
set -euo pipefail
SOL="${SOLUTION_DIR:-/solution}"
python3 "$SOL/fix_etl.py"
python3 - <<'PY'
import os, sys
from pathlib import Path
ETL = Path(os.environ.get("ETL_DIR", "/app/etl"))
def edit(rel, old, new):
    p = ETL / rel
    t = p.read_text(encoding="utf-8")
    if t.count(old) != 1:
        sys.exit(f"decoy edit did not match in {rel}")
    p.write_text(t.replace(old, new), encoding="utf-8")
edit("timeutil.py", "from datetime import datetime, timezone\n",
     "from datetime import datetime, timedelta, timezone\n")
edit("timeutil.py", "    local = moment_utc.astimezone(ZoneInfo(station.timezone))\n",
     "    local = moment_utc + timedelta(hours=station.utc_offset_hours)\n")
PY
if [ "${SKIP_RUN:-0}" != "1" ]; then cd /app && python3 -m etl run; fi
