#!/bin/bash
# Handles key += value like key = value, so list appends from includes and overrides replace the list.
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()

old = """            if s["op"] == "+=":"""
new = """            if False:"""
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, new)

open("/tmp/migrate_variant.py", "w").write(src)
PY
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
