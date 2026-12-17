#!/bin/bash
# Traces the bug to normalize_text but reads its history without --follow, so it names the commit that moved the helper file; the fix itself is correct.
set -euo pipefail
cd /app/repo
export PYTHONDONTWRITEBYTECODE=1
git log --format=%H -- src/cadence/_internal/text.py | tail -1 > /tmp/first.txt
FIRST_BAD=$(cat /tmp/first.txt)
mkdir -p /app/answer
echo "$FIRST_BAD" > /app/answer/first_bad_commit.txt
python3 - <<'PY'
from pathlib import Path


def edit(path, pairs):
    p = Path(path)
    text = p.read_text()
    for old, new in pairs:
        assert text.count(old) == 1, (path, old)
        text = text.replace(old, new)
    p.write_text(text)


iso = "        return sign * _parse_iso(text)\n"
edit("src/cadence/durations.py", [(iso, iso + "    text = text.lower()\n")])
edit("src/cadence/schedules.py", [
    ('_EVERY = re.compile(r"every\\s+(.+)")', '_EVERY = re.compile(r"every\\s+(.+)", re.IGNORECASE)'),
    ('_AT = re.compile(r"(daily|weekdays)\\s+at\\s+(\\d{1,2}):(\\d{2})")',
     '_AT = re.compile(r"(daily|weekdays)\\s+at\\s+(\\d{1,2}):(\\d{2})", re.IGNORECASE)'),
    ("return Schedule(match.group(1), at=", "return Schedule(match.group(1).lower(), at="),
])
PY
git commit -qam "Restore case-insensitive unit names and schedule keywords"
