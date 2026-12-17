#!/bin/bash
# Follows %environment inheritance one level only, so development inherits staging but not the production overrides that staging inherits.
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()

old = """        line.insert(0, env)
        env = parent_of.get(env)"""
new = """        line.insert(0, env)
        env = parent_of.get(env) if len(line) == 1 else None"""
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, new)

open("/tmp/migrate_variant.py", "w").write(src)
PY
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
