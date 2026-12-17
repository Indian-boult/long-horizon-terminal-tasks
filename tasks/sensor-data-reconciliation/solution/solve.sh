#!/bin/bash
# Reference solution: run the stdlib reconciler, which reads only /app/data.
set -euo pipefail
python3 /solution/reconcile.py
head -5 /app/out/daily.csv
wc -l /app/out/daily.csv
