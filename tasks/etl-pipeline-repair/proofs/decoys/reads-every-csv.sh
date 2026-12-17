#!/bin/bash
# Mistake: loads every *.csv file in a batch directory instead of only the files the manifest lists, so an aborted partial export is loaded too.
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
edit("manifest.py", """        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for entry in manifest["files"]:
            specs.append(
                FileSpec(
                    batch=batch_dir.name,
                    path=batch_dir / entry["file"],
                    operator=entry["operator"],
                    encoding=entry.get("encoding", "utf-8"),
                    declared_rows=entry.get("rows"),
                )
            )
""", """        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        listed = {entry["file"]: entry for entry in manifest["files"]}
        for path in sorted(batch_dir.glob("*.csv")):
            entry = listed.get(path.name, {})
            specs.append(
                FileSpec(
                    batch=batch_dir.name,
                    path=path,
                    operator=entry.get("operator", path.name.split("_")[0]),
                    encoding=entry.get("encoding", "utf-8"),
                    declared_rows=entry.get("rows"),
                )
            )
""")
PY
if [ "${SKIP_RUN:-0}" != "1" ]; then cd /app && python3 -m etl run; fi
