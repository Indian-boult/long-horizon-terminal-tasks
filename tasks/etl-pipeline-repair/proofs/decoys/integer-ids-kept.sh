#!/bin/bash
# Mistake: fixes everything else but keeps the schema's INTEGER ride_id and rider_id columns, so SQLite stores 0200417 as 200417 and merges it with ride 200417.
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
    rider_id          TEXT    NOT NULL,
""", """    ride_id           INTEGER NOT NULL,
    revision          INTEGER NOT NULL,
    status            TEXT    NOT NULL,
    rider_id          INTEGER NOT NULL,
""")
edit("schema.sql", """    ride_id           TEXT    NOT NULL,
    revision          INTEGER NOT NULL,
    rider_id          TEXT    NOT NULL,
""", """    ride_id           INTEGER NOT NULL,
    revision          INTEGER NOT NULL,
    rider_id          INTEGER NOT NULL,
""")
PY
if [ "${SKIP_RUN:-0}" != "1" ]; then cd /app && python3 -m etl run; fi
