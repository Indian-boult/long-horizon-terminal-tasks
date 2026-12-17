#!/bin/bash
# Reference solution: patch the four bugs in /app/etl (see fix_etl.py for what
# each edit fixes), run the package's unit tests, then rebuild the outputs.
set -euo pipefail
SOL="${SOLUTION_DIR:-/solution}"
python3 "$SOL/fix_etl.py"
if [ "${SKIP_RUN:-0}" != "1" ]; then
    cd /app
    python3 -m pytest -q -p no:cacheprovider tests
    python3 -m etl run
fi
