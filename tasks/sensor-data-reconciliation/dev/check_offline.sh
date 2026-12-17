#!/bin/bash
# Offline checks for sensor-data-reconciliation (see check_offline.py). No Docker,
# no network, no API key. Usage (from anywhere): tasks/sensor-data-reconciliation/dev/check_offline.sh
set -euo pipefail
TASK="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(cd "$TASK/../.." && pwd)"
PY="$REPO/.venv/bin/python"
[ -x "$PY" ] || { echo "need $PY (run scripts/check.sh once)"; exit 1; }
exec "$PY" -I "$TASK/dev/check_offline.py"
