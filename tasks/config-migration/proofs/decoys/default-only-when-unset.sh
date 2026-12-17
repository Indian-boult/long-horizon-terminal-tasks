#!/bin/bash
# Uses the default of ${section.key:-default} only when the key has no value, not when its value is empty.
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()

old = """        if result == "" and default is not None:
            return default
        return result"""
new = """        return result"""
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, new)

open("/tmp/migrate_variant.py", "w").write(src)
PY
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
