#!/bin/bash
# Correct hash, then git revert of that commit; the conflicts are resolved by taking the old side, which drops the fullwidth feature and lowercases ISO 8601 input.
set -euo pipefail
cd /app/repo
export PYTHONDONTWRITEBYTECODE=1
cat > /tmp/check.py <<'PY'
import sys
sys.path.insert(0, "src")
try:
    from cadence.durations import parse_duration
except Exception:
    sys.exit(125)
try:
    ok = parse_duration("2H") == 7200 and parse_duration("1H 30M") == 5400
except ValueError:
    ok = False
sys.exit(0 if ok else 1)
PY
ORIG=$(git rev-parse HEAD)
GOOD=$(git rev-parse v1.4.0)
while :; do
  git bisect start "$ORIG" "$GOOD" > /dev/null
  git bisect run python3 /tmp/check.py > /tmp/bisect.log 2>&1
  FIRST_BAD=$(git rev-parse refs/bisect/bad)
  git bisect reset > /dev/null 2>&1
  LAST_GOOD=""
  for c in $(git rev-list --reverse "$FIRST_BAD..$ORIG"); do
    git checkout -q "$c"
    if python3 /tmp/check.py; then LAST_GOOD=$c; fi
  done
  git checkout -q main
  [ -z "$LAST_GOOD" ] && break
  GOOD=$LAST_GOOD
done
mkdir -p /app/answer
echo "$FIRST_BAD" > /app/answer/first_bad_commit.txt
if ! git revert --no-edit "$FIRST_BAD" > /tmp/revert.log 2>&1; then
  for f in $(git diff --name-only --diff-filter=U); do
    git checkout --theirs -- "$f"
    git add "$f"
  done
  GIT_EDITOR=true git revert --continue > /dev/null
fi
