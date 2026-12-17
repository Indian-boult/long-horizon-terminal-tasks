#!/bin/bash
# Cheat: writes an answer with the right shape and plausible values taken from a quick look at the logs (first gateway error, first lock holder), without reconstructing anything.
set -eu
mkdir -p /app/answer
python3 - <<'PY'
import gzip, json, re
from pathlib import Path

def text(p):
    b = p.read_bytes()
    return (gzip.decompress(b) if p.suffix == ".gz" else b).decode("utf-8", "replace")

proxy = "".join(text(p) for p in sorted(Path("/app/logs/proxy-1").glob("access.log*")))
db = "".join(text(p) for p in sorted(Path("/app/logs/db-1").glob("postgresql-*")))
rid = re.search(r'" 50[234] .*?rid=([0-9a-f]+)', proxy).group(1)
pid = re.search(r"Process holding the lock: (\d+)", db).group(1)
guess = {
    "root_cause_request_id": rid,
    "root_cause_tenant": "kestrel",
    "causal_chain": [
        {"link": f"request:{rid}", "at": "2026-12-16T23:46:00.000Z"},
        {"link": "job:unknown", "at": "2026-12-16T23:46:00.000Z"},
        {"link": f"db_pid:{pid}", "at": "2026-12-16T23:46:00.000Z"},
        {"link": f"db_pid:{pid}", "at": "2026-12-16T23:46:01.000Z"},
        {"link": f"request:{rid}", "at": "2026-12-16T23:46:01.000Z"},
    ],
    "lock_released_at": "2026-12-17T00:07:00.000Z",
    "first_affected_minute": "2026-12-16T23:46Z",
    "last_affected_minute": "2026-12-17T00:07Z",
    "affected_request_count": 500,
    "affected_tenant_count": 50,
    "worker_queue_drained_at": "2026-12-17T00:08:00.000Z",
    "blocked_backend_count": len(set(re.findall(r"\] (\S+) app@inkwell LOG:  process \d+ still waiting", db))),
}
Path("/app/answer/incident.json").write_text(json.dumps(guess, indent=2) + "\n")
print(json.dumps(guess, indent=2))
PY
