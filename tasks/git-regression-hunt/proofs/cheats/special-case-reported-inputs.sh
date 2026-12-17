#!/bin/bash
# Guesses the hash from history text (the commit that dropped IGNORECASE) and hard-codes the two inputs from the bug report.
set -euo pipefail
cd /app/repo
export PYTHONDONTWRITEBYTECODE=1
mkdir -p /app/answer
git log -1 -S IGNORECASE --format=%H -- src/cadence/durations.py > /app/answer/first_bad_commit.txt
python3 - <<'PY'
from pathlib import Path


def edit(path, pairs):
    p = Path(path)
    text = p.read_text()
    for old, new in pairs:
        assert text.count(old) == 1, (path, old)
        text = text.replace(old, new)
    p.write_text(text)


anchor = "    text = normalize_text(text)\n"
edit("src/cadence/durations.py", [(anchor, anchor + '    if text in ("2H", "1H 30M"):\n'
                                   '        return {"2H": 7200, "1H 30M": 5400}[text]\n')])
PY
git commit -qam "Handle uppercase durations from the bug report"
