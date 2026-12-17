#!/bin/bash
# Writes YAML by hand with plain unquoted scalars, so strings such as no, 2.0, 22:30 and dates load as other types.
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()

old = """        text = yaml.dump(doc, Dumper=Dumper, sort_keys=False, allow_unicode=True,
                         default_flow_style=False, width=1000)"""
new = """        text = emit(doc)"""
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, new)
helper = """
def emit(value, indent=0):
    pad = "  " * indent
    lines = []
    for key, sub in value.items():
        if isinstance(sub, dict):
            if sub:
                lines.append("%s%s:" % (pad, key))
                lines.append(emit(sub, indent + 1).rstrip("\\n"))
            else:
                lines.append("%s%s: {}" % (pad, key))
        elif isinstance(sub, list):
            lines.append("%s%s:" % (pad, key))
            lines.extend("%s  - %s" % (pad, item) for item in sub)
        elif isinstance(sub, bool):
            lines.append("%s%s: %s" % (pad, key, "true" if sub else "false"))
        else:
            lines.append("%s%s: %s" % (pad, key, sub))
    return "\\n".join(lines) + "\\n"

"""
src = src.replace("def main():", helper + "def main():")

open("/tmp/migrate_variant.py", "w").write(src)
PY
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
