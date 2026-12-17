#!/bin/bash
# Mistake: honours the manifest encoding but opens UTF-8 files as plain utf-8, so a byte order mark stays glued to the first header name.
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
edit("extract.py",
     '    if codecs.lookup(encoding).name == "utf-8":\n'
     '        encoding = "utf-8-sig"  # a leading byte order mark is not data\n', '')
PY
if [ "${SKIP_RUN:-0}" != "1" ]; then cd /app && python3 -m etl run; fi
