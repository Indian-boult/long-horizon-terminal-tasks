#!/bin/bash
# Mistake: treats the most recently delivered row as the current version instead of the highest revision, so a late re-send of an old revision undoes a correction.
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
edit("warehouse.py", """        WHERE d.operator = s.operator AND d.ride_id = s.ride_id
        ORDER BY d.revision DESC, d.seq
""", """        WHERE d.operator = s.operator AND d.ride_id = s.ride_id
        ORDER BY d.seq DESC
""")
PY
if [ "${SKIP_RUN:-0}" != "1" ]; then cd /app && python3 -m etl run; fi
