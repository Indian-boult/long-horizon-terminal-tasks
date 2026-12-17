#!/bin/bash
# Mistake: hard-codes each operator's encoding from the first batches (cactusride Windows-1252, the others UTF-8 with an optional BOM) instead of reading the manifest, which misses cactusride's switch to UTF-8.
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
     '    encoding = spec.encoding\n'
     '    if codecs.lookup(encoding).name == "utf-8":\n'
     '        encoding = "utf-8-sig"  # a leading byte order mark is not data\n',
     '    # cactusride exports Windows-1252; the other operators UTF-8 (BOM allowed)\n'
     '    encoding = {"cactusride": "windows-1252"}.get(spec.operator, "utf-8-sig")\n')
PY
if [ "${SKIP_RUN:-0}" != "1" ]; then cd /app && python3 -m etl run; fi
