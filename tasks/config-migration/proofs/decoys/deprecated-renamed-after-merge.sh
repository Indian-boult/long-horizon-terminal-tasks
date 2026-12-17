#!/bin/bash
# Renames deprecated keys after merging all assignments, so a deprecated key overrides its replacement even when the replacement was written later.
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()

old = """        section, key, kind, text = rename(section, m.group(1).lower(), kind, text)"""
new = """        raw_key = m.group(1).lower()
        section, key, kind, text = rename(section, raw_key, kind, text)
        late = raw_key != key"""
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, new)
old2 = """               "op": m.group(2), "kind": kind, "text": text}"""
assert src.count(old2) == 1, "patch does not apply"
src = src.replace(old2, """               "op": m.group(2), "kind": kind, "text": text, "late": late}""")
old3 = """        for s in chosen:
            ident = (s[\"section\"], s[\"upstream\"], s[\"key\"])"""
assert src.count(old3) == 1, "patch does not apply"
src = src.replace(old3, """        chosen = [s for s in chosen if not s[\"late\"]] + [s for s in chosen if s[\"late\"]]
        for s in chosen:
            ident = (s[\"section\"], s[\"upstream\"], s[\"key\"])""")

open("/tmp/migrate_variant.py", "w").write(src)
PY
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
