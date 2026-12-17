#!/bin/bash
# Migrates the base context only and leaves every environment empty, ignoring [section@env] override sections.
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()

old = """        doc["environments"][env] = ordered(difference(base, Context(statements, env).tree()))"""
new = """        doc["environments"][env] = {}"""
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, new)

open("/tmp/migrate_variant.py", "w").write(src)
PY
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
