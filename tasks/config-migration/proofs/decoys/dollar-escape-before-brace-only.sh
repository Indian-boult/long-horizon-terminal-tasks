#!/bin/bash
# Treats only $${ as an escape and leaves other $$ unchanged, so $$5 stays $$5 instead of $5.
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()

old = """        pieces = re.split(r"(\\$\\$|\\$\\{[^}]*\\})", text)"""
new = """        pieces = re.split(r"(\\$\\$\\{|\\$\\{[^}]*\\})", text)"""
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, new)

old2 = """            if piece == "$$":
                out.append("$")"""
new2 = """            if piece == "$${":
                out.append("${")"""
assert src.count(old2) == 1, "patch does not apply"
src = src.replace(old2, new2)

open("/tmp/migrate_variant.py", "w").write(src)
PY
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
