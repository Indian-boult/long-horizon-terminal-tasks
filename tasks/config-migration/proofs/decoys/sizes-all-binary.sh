#!/bin/bash
# Treats KB, MB and GB as powers of 1024, the same as KiB, MiB and GiB.
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()

old = """\"KB\": 1000, \"MB\": 1000**2, \"GB\": 1000**3,"""
new = """\"KB\": 1024, \"MB\": 1024**2, \"GB\": 1024**3,"""
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, new)

open("/tmp/migrate_variant.py", "w").write(src)
PY
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
