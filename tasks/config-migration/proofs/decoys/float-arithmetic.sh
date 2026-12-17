#!/bin/bash
# Computes durations and sizes with binary floating point and truncates, so 8.2MB gives 8199999 bytes and 4.1m gives 245999 ms.
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()

old = """    total = sum(Fraction(n) * unit_ms[u] for n, u in parts)
    return math.floor(total)          # exact rational, rounded down once"""
new = """    total = sum(float(n) * unit_ms[u] for n, u in parts)
    return int(total)"""
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, new)

old2 = """    total = Fraction(m.group(1)) * mult
    return math.floor(total)"""
new2 = """    total = float(m.group(1)) * mult
    return int(total)"""
assert src.count(old2) == 1, "patch does not apply"
src = src.replace(old2, new2)

open("/tmp/migrate_variant.py", "w").write(src)
PY
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
