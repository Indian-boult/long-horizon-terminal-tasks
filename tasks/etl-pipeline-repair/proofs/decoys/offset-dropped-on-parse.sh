#!/bin/bash
# Mistake: uses IANA zones for local dates but still overwrites a parsed numeric offset with UTC, so cactusride local times become wrong UTC instants.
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
edit("normalize.py", "    return parsed.astimezone(timezone.utc)\n",
     "    return parsed.replace(tzinfo=timezone.utc)\n")
PY
if [ "${SKIP_RUN:-0}" != "1" ]; then cd /app && python3 -m etl run; fi
