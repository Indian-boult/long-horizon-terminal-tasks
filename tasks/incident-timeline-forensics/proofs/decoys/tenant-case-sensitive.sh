#!/bin/bash
# Mistake: takes the tenant from the Host header without lowercasing it, so Kestrel and kestrel count as two tenants.
set -euo pipefail
python3 - <<'PY'
import sys
sys.path.insert(0, "/solution")
import analyze

analyze.tenant_of = lambda host: host.split(":")[0].split(".")[0]
analyze.main()
PY
