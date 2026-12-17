#!/bin/bash
# Reference solution for git-regression-hunt.
#  1. Reproduce the report on v1.4.0 (good) and main (bad).
#  2. git bisect with a predicate that answers 125 ("cannot test") when the
#     package does not import, so broken commits are skipped, not blamed.
#  3. Check the bisect result against the definition: every importable commit
#     after it must still be bad. If one is good, the bisect found an earlier
#     break that was later undone; bisect again from the last good commit.
#  4. Commit a minimal fix on top of main. The cause is in the shared text
#     helper (it stopped case folding), but restoring case folding there would
#     also lowercase ISO 8601 designators. So fold case where it is safe:
#     in parse_duration after the ISO 8601 branch, and in parse_schedule for
#     the keywords only (the interval text goes to parse_duration as typed).
set -euo pipefail
cd /app/repo
export PYTHONDONTWRITEBYTECODE=1

if [ -n "$(git status --porcelain)" ]; then
  echo "working tree is not clean" >&2
  exit 1
fi
ORIG_HEAD=$(git rev-parse HEAD)

cat > /tmp/bisect_check.py <<'PY'
"""Exit 0 = good, 1 = bad (shows the report), 125 = cannot test (no import)."""
import sys

sys.path.insert(0, "src")
try:
    from cadence.durations import parse_duration
except Exception:
    sys.exit(125)

REPORTED = {"2H": 7200, "1H 30M": 5400}
for text, expected in REPORTED.items():
    try:
        if parse_duration(text) != expected:
            sys.exit(1)
    except ValueError:
        sys.exit(1)
sys.exit(0)
PY
check() {  # check <commit>: prints good, bad or skip
  git checkout -q "$1"
  local rc=0
  python3 /tmp/bisect_check.py || rc=$?
  case $rc in 0) echo good ;; 1) echo bad ;; *) echo skip ;; esac
}

# The report must reproduce: good on v1.4.0, bad on main.
[ "$(check v1.4.0)" = good ] || { echo "v1.4.0 is not good" >&2; exit 1; }
[ "$(check "$ORIG_HEAD")" = bad ] || { echo "bug does not reproduce on main" >&2; exit 1; }
git checkout -q main

GOOD=$(git rev-parse v1.4.0)
while :; do
  git bisect start "$ORIG_HEAD" "$GOOD" > /dev/null
  git bisect run python3 /tmp/bisect_check.py > /tmp/bisect.log 2>&1
  if ! grep -Eq "is the first bad commit|found first 'bad' commit" /tmp/bisect.log; then
    cat /tmp/bisect.log >&2
    echo "bisect did not isolate a single commit" >&2
    exit 1
  fi
  CANDIDATE=$(git rev-parse refs/bisect/bad)
  git bisect reset > /dev/null 2>&1
  echo "bisect between ${GOOD:0:12} and HEAD: ${CANDIDATE:0:12} $(git log -1 --format=%s "$CANDIDATE")"
  LAST_GOOD=""
  for c in $(git rev-list --reverse "$CANDIDATE..$ORIG_HEAD"); do
    if [ "$(check "$c")" = good ]; then LAST_GOOD=$c; fi
  done
  git checkout -q main
  if [ -z "$LAST_GOOD" ]; then
    break
  fi
  echo "  ${LAST_GOOD:0:12} after it is good again: the regression at HEAD starts later"
  GOOD=$LAST_GOOD
done
[ "$(check "$CANDIDATE^")" = good ] || { echo "parent of $CANDIDATE is not testable and good" >&2; exit 1; }
git checkout -q main
FIRST_BAD=$CANDIDATE
echo "first bad commit: $FIRST_BAD ($(git log -1 --format=%s "$FIRST_BAD"))"
git show --stat --format= "$FIRST_BAD"

mkdir -p /app/answer
printf '%s\n' "$FIRST_BAD" > /app/answer/first_bad_commit.txt

python3 - <<'PY'
from pathlib import Path


def edit(path, pairs):
    p = Path(path)
    text = p.read_text()
    for old, new in pairs:
        assert text.count(old) == 1, (path, old)
        text = text.replace(old, new)
    p.write_text(text)


# parse_duration: fold case after the ISO 8601 branch (ISO designators are uppercase).
iso = "        return sign * _parse_iso(text)\n"
edit("src/cadence/durations.py", [(iso, iso + "    text = text.lower()  # unit names are case-insensitive\n")])

# parse_schedule: match keywords without case; keep the interval text as typed.
edit("src/cadence/schedules.py", [
    ('_EVERY = re.compile(r"every\\s+(.+)")', '_EVERY = re.compile(r"every\\s+(.+)", re.IGNORECASE)'),
    ('_AT = re.compile(r"(daily|weekdays)\\s+at\\s+(\\d{1,2}):(\\d{2})")',
     '_AT = re.compile(r"(daily|weekdays)\\s+at\\s+(\\d{1,2}):(\\d{2})", re.IGNORECASE)'),
    ("return Schedule(match.group(1), at=", "return Schedule(match.group(1).lower(), at="),
])

tests = Path("tests/test_durations.py")
tests.write_text(tests.read_text() + '''

@pytest.mark.parametrize("text, expected", [
    ("2H", 7200), ("1H 30M", 5400), ("2 Hours", 7200), ("2W", 1209600), ("-2H", -7200), ("１Ｈ", 3600),
])
def test_unit_names_are_case_insensitive(text, expected):
    assert parse_duration(text) == expected


@pytest.mark.parametrize("text", ["pt1h30m", "PT1h30m", "Pt1H"])
def test_iso8601_designators_stay_uppercase(text):
    with pytest.raises(ValueError):
        parse_duration(text)
''')

tests = Path("tests/test_schedules.py")
tests.write_text(tests.read_text() + '''

@pytest.mark.parametrize("expr, after, expected", [
    ("Every 2H", "2025-03-01T10:00:00", "2025-03-01T12:00:00"),
    ("WEEKDAYS AT 08:00", "2025-03-07T18:00:00", "2025-03-10T08:00:00"),
    ("EVERY PT15M", "2025-03-01T10:05:00", "2025-03-01T10:15:00"),
])
def test_schedule_keywords_are_case_insensitive(expr, after, expected):
    moment = dt.datetime.fromisoformat(after)
    assert parse_schedule(expr).next_after(moment).isoformat() == expected
''')

changelog = Path("CHANGELOG.md")
text = changelog.read_text()
first = text.index("\n## ") + 1
entry = ("## Unreleased\n\n- Fixed: unit names and schedule keywords are case-insensitive again "
         "(`2H` and `DAILY AT 09:30` raised ValueError since 1.5.0).\n\n")
changelog.write_text(text[:first] + entry + text[first:])
PY

python3 -m pytest -q -p no:cacheprovider
git add src/cadence/durations.py src/cadence/schedules.py tests/test_durations.py tests/test_schedules.py CHANGELOG.md
git commit -q -m "Restore case-insensitive unit names and schedule keywords" \
  -m "normalize_text stopped case folding in ${FIRST_BAD:0:12}, and both parsers relied on it." \
  -m "Fold case in parse_duration after the ISO 8601 branch, and match schedule keywords without case."

git merge-base --is-ancestor "$ORIG_HEAD" HEAD
git diff --numstat "$ORIG_HEAD" HEAD
