#!/bin/bash
# Applies deprecated-name rules to assignments but not to %unset, so %unset keepalive or %unset pool removes nothing.
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()

old = """        section, key, kind, text = rename(section, m.group(1).lower(), kind, text)"""
new = """        if m.group(2):
            section, key, kind, text = rename(section, m.group(1).lower(), kind, text)
        else:
            section, key = ("database" if section == "db" else section), m.group(1).lower()"""
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, new)

old2 = """        if section != "features" and key not in TYPES[section]:"""
new2 = """        if section != "features" and key not in TYPES[section] and m.group(2):"""
assert src.count(old2) == 1, "patch does not apply"
src = src.replace(old2, new2)

open("/tmp/migrate_variant.py", "w").write(src)
PY
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
