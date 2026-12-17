#!/bin/bash
# Mistake: chooses the highest-revision row of each ride before validating rows, so a rejected correction on top hides the valid revision below it.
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
edit("pipeline.py", "        seq = 0\n", "        keep = _newest_rows(specs)\n        seq = 0\n")
edit("pipeline.py", "                result = normalize(raw, stations)\n",
     "                if (raw.batch, raw.source_file, raw.line) not in keep:\n"
     "                    continue\n"
     "                result = normalize(raw, stations)\n")
edit("pipeline.py", "def run(", '''def _newest_rows(specs):
    """The highest-revision row of each ride, chosen before validation."""
    from .normalize import canonical_values
    newest = {}
    for spec in specs:
        for raw in extract.read_file(spec):
            values = canonical_values(raw)
            rev = int(values["revision"]) if values["revision"].isdigit() else 0
            key = (raw.operator, values["ride_id"])
            if key not in newest or rev > newest[key][0]:
                newest[key] = (rev, (raw.batch, raw.source_file, raw.line))
    return {loc for _, loc in newest.values()}


def run(''')
PY
if [ "${SKIP_RUN:-0}" != "1" ]; then cd /app && python3 -m etl run; fi
