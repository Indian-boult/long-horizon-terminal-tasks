#!/bin/bash
# Mistake: computes duration_seconds from the start and end converted to the station's zone; Python subtracts two datetimes in the same zone on the wall clock, so a ride through the repeated hour on 2026-11-01 comes out an hour short.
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
edit("normalize.py", "from datetime import datetime, timezone\n",
     "from datetime import datetime, timezone\nfrom zoneinfo import ZoneInfo\n")
edit("normalize.py", "        duration_seconds=int((ended - started).total_seconds()),\n",
     "        duration_seconds=int((ended.astimezone(ZoneInfo(station.timezone))\n"
     "                              - started.astimezone(ZoneInfo(station.timezone))).total_seconds()),\n")
PY
if [ "${SKIP_RUN:-0}" != "1" ]; then cd /app && python3 -m etl run; fi
