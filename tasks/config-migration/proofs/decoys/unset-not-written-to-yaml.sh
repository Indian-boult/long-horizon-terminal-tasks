#!/bin/bash
# Resolves %unset correctly but writes only added or changed keys into each environment, so a key that an environment lost is not set to null.
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()

old = """    for key in base:
        if key not in other:
            diff[key] = None"""
new = """    for key in base:
        if key not in other:
            pass"""
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, new)

open("/tmp/migrate_variant.py", "w").write(src)
PY
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
