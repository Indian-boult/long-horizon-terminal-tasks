#!/bin/bash
# Mistake: filters out void rows before choosing the highest revision, so a cancelled ride falls back to its previous revision instead of disappearing.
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
        ORDER BY""", """        WHERE d.operator = s.operator AND d.ride_id = s.ride_id
          AND d.status = 'completed'
        ORDER BY""")
PY
if [ "${SKIP_RUN:-0}" != "1" ]; then cd /app && python3 -m etl run; fi
