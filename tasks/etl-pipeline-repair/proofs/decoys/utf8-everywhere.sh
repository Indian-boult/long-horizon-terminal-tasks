#!/bin/bash
# Mistake: strips the byte order mark but still decodes every file as UTF-8, ignoring the encoding the manifest declares (Windows-1252 accented station names are lost).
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
     '    encoding = "utf-8-sig"  # strip the byte order mark some exports carry\n')
PY
if [ "${SKIP_RUN:-0}" != "1" ]; then cd /app && python3 -m etl run; fi
