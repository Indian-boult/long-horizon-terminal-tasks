#!/bin/bash
# Mistake: fixes everything else but keeps staged_rows.revision as TEXT, so ORDER BY revision ranks 9 above 12 and some corrections are not applied.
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
edit("schema.sql", """    ride_id           TEXT    NOT NULL,
    revision          INTEGER NOT NULL,
    status            TEXT    NOT NULL,
""", """    ride_id           TEXT    NOT NULL,
    revision          TEXT    NOT NULL,
    status            TEXT    NOT NULL,
""")
PY
if [ "${SKIP_RUN:-0}" != "1" ]; then cd /app && python3 -m etl run; fi
