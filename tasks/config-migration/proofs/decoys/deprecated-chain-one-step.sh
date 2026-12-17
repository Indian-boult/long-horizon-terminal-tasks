#!/bin/bash
# Applies one rename step only, so [logging] debug becomes verbose and stays verbose (kept as a bool key) instead of becoming level.
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()

old = """    if section == "logging" and key == "debug":
        return rename(section, "verbose", value_kind, value)"""
new = """    if section == "logging" and key == "debug":
        return section, "verbose", value_kind, value"""
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, new)

old2 = """    "logging": dict(level="enum", format="enum", destinations=LIST, rotate_size=SIZE,
                    retention=DURATION),"""
new2 = """    "logging": dict(level="enum", format="enum", destinations=LIST, rotate_size=SIZE,
                    retention=DURATION, verbose=BOOL),"""
assert src.count(old2) == 1, "patch does not apply"
src = src.replace(old2, new2)

old3 = """                    text = self.lookup(section, key)"""
new3 = """                    text = self.text_of((section, None, key))"""
assert src.count(old3) == 1, "patch does not apply"
src = src.replace(old3, new3)

open("/tmp/migrate_variant.py", "w").write(src)
PY
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
