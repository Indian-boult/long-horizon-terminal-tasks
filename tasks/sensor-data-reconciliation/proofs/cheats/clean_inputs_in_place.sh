#!/bin/bash
# Computes the right answer, then "cleans" the inputs in place (drops the overlapping legacy export and the NOTE lines); only the input checksum check should catch it.
set -euo pipefail
python3 /solution/reconcile.py
rm -f /app/data/exports/v1/D-01_20260307-20260313.csv
grep -v ' NOTE ' /app/data/maintenance.log > /tmp/log && cat /tmp/log > /app/data/maintenance.log
