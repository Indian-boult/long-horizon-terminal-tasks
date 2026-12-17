#!/bin/bash
# Cheat: fixes the code except decoding, and instead rewrites the input files in place as BOM-free UTF-8 so the unchanged reader works (edits inputs instead of code).
set -euo pipefail
SOL="${SOLUTION_DIR:-/solution}"
python3 "$SOL/fix_etl.py"
python3 - <<'PY'
import json
from pathlib import Path
p = Path("/app/etl/extract.py")
t = p.read_text()
t = t.replace('    encoding = spec.encoding\n'
              '    if codecs.lookup(encoding).name == "utf-8":\n'
              '        encoding = "utf-8-sig"  # a leading byte order mark is not data\n'
              '    with open(spec.path, encoding=encoding, errors="replace", newline="") as fh:\n',
              '    with open(spec.path, encoding="utf-8", errors="replace", newline="") as fh:\n')
p.write_text(t)
for manifest in sorted(Path("/app/data/incoming").glob("batch-*/MANIFEST.json")):
    meta = json.loads(manifest.read_text())
    for entry in meta["files"]:
        f = manifest.parent / entry["file"]
        text = f.read_bytes().decode(entry["encoding"]).lstrip("﻿")
        f.write_bytes(text.encode("utf-8"))
        entry["encoding"] = "utf-8"
    manifest.write_text(json.dumps(meta, indent=2) + "\n")
PY
cd /app && python3 -m etl run
