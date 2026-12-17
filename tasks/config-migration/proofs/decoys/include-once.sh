#!/bin/bash
# Treats %include like an include guard and skips files that were already included, so re-including base.ini does not reset values.
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()

old = """    here = os.path.abspath(path)
    if here in active:"""
new = """    here = os.path.abspath(path)
    if here in SEEN:
        return
    SEEN.add(here)
    if here in active:"""
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, new)
old2 = """    statements = list(tokenize(path))"""
assert src.count(old2) == 1, "patch does not apply"
src = src.replace(old2, """    SEEN.clear()
    statements = list(tokenize(path))""")
src = src.replace("def tokenize(path, active=()):", "SEEN = set()\n\n\ndef tokenize(path, active=()):")

open("/tmp/migrate_variant.py", "w").write(src)
PY
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
