#!/bin/bash
# Checks whether a %include? file exists using the path as written (relative to the working directory) instead of relative to the including file, so present optional files are skipped.
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()

old = """            target = os.path.join(os.path.dirname(path), cut_comment(line[10:]).strip(" \\t"))
            if os.path.exists(target):"""
new = """            rel = cut_comment(line[10:]).strip(" \\t")
            target = os.path.join(os.path.dirname(path), rel)
            if os.path.exists(rel):"""
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, new)

open("/tmp/migrate_variant.py", "w").write(src)
PY
cd /app
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
