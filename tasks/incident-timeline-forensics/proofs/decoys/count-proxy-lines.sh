#!/bin/bash
# Mistake: counts matching proxy log lines instead of distinct request ids, so lines repeated across a log rotation are counted twice.
set -euo pipefail
python3 - <<'PY'
import json, sys
from datetime import datetime, timezone
sys.path.insert(0, "/solution")
import analyze

def ms(text):
    head, frac = text[:-1].split(".")
    base = datetime.strptime(head, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    return int(base.timestamp()) * 1000 + int(frac[:3])

ans = analyze.build_answer()
t_lock, t_rel = ms(ans["causal_chain"][2]["at"]), ms(ans["lock_released_at"])
ans["affected_request_count"] = sum(
    1 for e in analyze.parse_proxy()
    if e["path"].startswith("/api/") and e["status"] in (502, 503, 504) and t_lock <= e["start"] <= t_rel)
analyze.OUT.parent.mkdir(parents=True, exist_ok=True)
analyze.OUT.write_text(json.dumps(ans, indent=2) + "\n")
PY
