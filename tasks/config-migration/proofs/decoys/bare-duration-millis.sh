#!/bin/bash
# Reads a bare integer duration as milliseconds instead of seconds.
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()

old = """    if text.isdigit():
        return int(text) * 1000"""
new = """    if text.isdigit():
        return int(text)"""
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, new)

open("/tmp/migrate_variant.py", "w").write(src)
PY
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
