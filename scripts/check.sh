#!/bin/bash
# One command for every offline check in this repo. Needs no Docker, no
# network and no API key; runs on a clean clone in a few minutes.
#   1. secret scan
#   2. static checks over every task (layout, pins, harness copies, proofs)
#   3. each task's own offline checks (data regeneration, reference
#      implementations, decoys against the ground truth)
#   4. every generated table in the READMEs matches the committed results
set -u
cd "$(dirname "$0")/.."

if [ ! -x .venv/bin/python ] || ! .venv/bin/python -c "import pytest, yaml, jsonschema" 2>/dev/null; then
  echo "creating .venv (Python 3.12, packages pinned in requirements-dev.txt)"
  [ -x .venv/bin/python ] || uv venv --python 3.12 .venv -q || exit 1
  uv pip install -p .venv -q -r requirements-dev.txt || exit 1
fi
PY=.venv/bin/python

status=0
step() { echo; echo "== $1"; }

step "secret scan"
scripts/check_secrets.sh || status=1

step "static checks"
$PY scripts/static_checks.py || status=1

step "task offline checks"
for t in $(git ls-files tasks | cut -d/ -f2 | sort -u); do
  script=tasks/$t/dev/check_offline.sh
  if [ -f "$script" ]; then
    if bash "$script" > /tmp/check_offline_$$.log 2>&1; then
      echo "ok    $t ($(tail -1 /tmp/check_offline_$$.log))"
    else
      echo "FAIL  $t"; tail -20 /tmp/check_offline_$$.log; status=1
    fi
    rm -f /tmp/check_offline_$$.log
  else
    echo "skip  $t (no dev/check_offline.sh)"
  fi
done

step "re-tally committed results"
$PY scripts/tally.py --check || status=1

echo
if [ $status -eq 0 ]; then echo "check: ALL OK"; else echo "check: FAILED"; fi
exit $status
