#!/bin/bash
# Computes durations and sizes exactly but rounds a fractional result to the nearest whole number instead of down (2.7KiB gives 2765, not 2764).
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()

old = """    return math.floor(total)          # exact rational, rounded down once"""
new = """    return round(total)"""
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, new)

old2 = """    total = Fraction(m.group(1)) * mult
    return math.floor(total)"""
new2 = """    total = Fraction(m.group(1)) * mult
    return round(total)"""
assert src.count(old2) == 1, "patch does not apply"
src = src.replace(old2, new2)

open("/tmp/migrate_variant.py", "w").write(src)
PY
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
