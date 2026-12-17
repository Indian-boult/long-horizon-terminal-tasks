#!/bin/bash
# Expands %include by pasting the file's text, so the section that is open at the end of the included file stays open afterwards.
# Built from the reference migrator with exactly this one mistake patched in.
set -euo pipefail
python3 - <<'PY'
src = open("/solution/migrate.py").read()
start = src.index("def tokenize(path, active=()):")
end = src.index("# ------------------------------------------------------------------ evaluation")
body = src[start:end]
assert body.count("    current = None\n") == 1, "patch does not apply"
body = body.replace("    current = None\n", "")
assert body.count("current") == 3, "patch does not apply"
body = body.replace("current", 'STATE["current"]')
src = src[:start] + 'STATE = {"current": None}\n\n\n' + body + src[end:]
old = "    statements = list(tokenize(path))"
assert src.count(old) == 1, "patch does not apply"
src = src.replace(old, '    STATE["current"] = None\n' + old)
open("/tmp/migrate_variant.py", "w").write(src)
PY
python3 /tmp/migrate_variant.py /app/legacy /app/migrated
