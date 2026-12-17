#!/bin/bash
# Reference solution: run the migrator in /solution/migrate.py over /app/legacy.
# It reads only /app/legacy and the rules in /app/docs.
set -euo pipefail
python3 /solution/migrate.py /app/legacy /app/migrated
python3 - <<'PY'
import json, os, yaml
from jsonschema import Draft202012Validator
schema = json.load(open("/app/schema/service-config.schema.json"))
bad = 0
for fn in sorted(os.listdir("/app/migrated")):
    doc = yaml.safe_load(open(os.path.join("/app/migrated", fn)))
    errors = list(Draft202012Validator(schema).iter_errors(doc))
    bad += len(errors)
print("schema errors:", bad)
raise SystemExit(1 if bad else 0)
PY
