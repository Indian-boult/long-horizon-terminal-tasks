#!/bin/bash
# Mistake: drops every ride that has a void row of its own, so a cancellation followed by a higher completed revision does not bring the ride back.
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
edit("warehouse.py", "  AND s.status = 'completed'\n", """  AND NOT EXISTS (
        SELECT 1 FROM staged_rows AS v
        WHERE v.operator = s.operator AND v.ride_id = s.ride_id
          AND v.status = 'void')
""")
PY
if [ "${SKIP_RUN:-0}" != "1" ]; then cd /app && python3 -m etl run; fi
