#!/bin/bash
# Strips everything after any # or ; outside quotes, even without a blank before it, which cuts URLs such as /verify#v2 and values such as a;b.
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()

old = """    m = re.search(r\"[ \\t][#;]\", text)
    return (text[:m.start()] if m else text).rstrip(\" \\t\")"""
new = """    m = re.search(r\"[#;]\", text)
    return (text[:m.start()] if m else text).rstrip(\" \\t\")"""
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, new)

open("/tmp/migrate_variant.py", "w").write(src)
PY
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
