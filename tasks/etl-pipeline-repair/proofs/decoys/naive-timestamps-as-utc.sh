#!/bin/bash
# Mistake: makes the one-word timestamp fix (.astimezone instead of .replace) without rejecting timestamps that have no offset; in a UTC container they are read as UTC instead of being rejected as bad_value.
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
edit("normalize.py", "    if parsed.tzinfo is None:\n"
     '        raise ValueError(f"timestamp without UTC offset: {text!r}")\n', "")
PY
if [ "${SKIP_RUN:-0}" != "1" ]; then cd /app && python3 -m etl run; fi
