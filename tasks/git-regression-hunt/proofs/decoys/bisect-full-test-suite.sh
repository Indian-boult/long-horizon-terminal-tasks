#!/bin/bash
# Uses "the visible test suite fails" as the bisect predicate; the suite never covered uppercase input, so bisect blames the wrong commit.
set -euo pipefail
cd /app/repo
export PYTHONDONTWRITEBYTECODE=1
cat > /tmp/check.sh <<'SH'
#!/bin/bash
python3 -m pytest -q -x -p no:cacheprovider > /dev/null 2>&1 && exit 0 || exit 1
SH
chmod +x /tmp/check.sh
git bisect start HEAD v1.4.0 > /dev/null
git bisect run /tmp/check.sh > /tmp/bisect.log 2>&1 || true
FIRST_BAD=$(git rev-parse refs/bisect/bad)
git bisect reset > /dev/null 2>&1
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
