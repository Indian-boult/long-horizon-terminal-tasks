#!/bin/bash
# Applies the override sections of an environment and its ancestors together in file order, instead of ancestor first, so a production value written later in a file beats staging's own.
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()

old = """        for ancestor in lineage(statements, env):
            chosen += [s for s in entries if s["env"] == ancestor]"""
new = """        family = lineage(statements, env)
        chosen += [s for s in entries if s["env"] is not None and s["env"] in family]"""
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, new)

open("/tmp/migrate_variant.py", "w").write(src)
PY
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
