#!/bin/bash
# Offline checks for etl-pipeline-repair (no Docker, network or API key).
# Run from anywhere; uses the repo's Python 3.12 venv.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../../.." && pwd)"
exec "$REPO/.venv/bin/python" "$REPO/tasks/etl-pipeline-repair/dev/check_offline.py" "$@"
