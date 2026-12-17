#!/bin/bash
# Offline checks for incident-timeline-forensics. No Docker, no network.
#
# 1. Regenerate the log archive with the seeded generator (its --verify mode
#    prints the margins of the drift and pid-reuse invariants, which are
#    asserted on every run) and confirm that the committed
#    tests/ground_truth.json and tests/log_manifest.json are reproduced byte
#    for byte (so the image, the ground truth and the manifest all describe
#    the same logs).
# 2. Run the reference solution on the regenerated archive and confirm it
#    reaches the ground truth within the verifier's tolerance. The solution
#    only parses logs, so this is the evidence that the answer is derivable.
# 3. Run every decoy's logic on the same archive and confirm each one is
#    rejected by at least one check.
#
# Usage (from anywhere): tasks/incident-timeline-forensics/dev/check_offline.sh
set -euo pipefail
TASK="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(cd "$TASK/../.." && pwd)"
PY="$REPO/.venv/bin/python"
[ -x "$PY" ] || PY="$(command -v python3.12 || true)"
[ -n "$PY" ] || { echo "need Python 3.12 (.venv/bin/python or python3.12)"; exit 1; }
"$PY" -c 'import sys; assert sys.version_info[:2] == (3, 12), sys.version' \
  || { echo "the generator's output is pinned to Python 3.12"; exit 1; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

echo "[1/3] regenerate and compare ground truth + manifest"
"$PY" "$TASK/environment/generator/generate.py" --out "$WORK/gen" --verify | sed 's/^/      /'
cmp "$WORK/gen/truth/ground_truth.json" "$TASK/tests/ground_truth.json"
cmp "$WORK/gen/truth/log_manifest.json" "$TASK/tests/log_manifest.json"
echo "      ok: ground_truth.json and log_manifest.json reproduced exactly"

score() {  # score <answer.json>: prints the failing fields, or "ok"
  "$PY" - "$TASK/tests/ground_truth.json" "$1" <<'PY'
import json, sys
from datetime import datetime, timezone
exp = json.load(open(sys.argv[1]))["expected"]
got = json.load(open(sys.argv[2]))
def t(x):
    h, f = x[:-1].split(".")
    return datetime.strptime(h, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp() + int(f.ljust(6, "0")) / 1e6
bad = []
for k, v in exp.items():
    if k == "causal_chain":
        if [c["link"] for c in got[k]] != [c["link"] for c in v]:
            bad.append("causal_chain links")
        if any(abs(t(a["at"]) - t(b["at"])) > 0.05 for a, b in zip(got[k], v)):
            bad.append("causal_chain times")
    elif k in ("lock_released_at", "worker_queue_drained_at"):
        if abs(t(got[k]) - t(v)) > 0.05:
            bad.append(k)
    elif got[k] != v:
        bad.append(k)
print(", ".join(bad) if bad else "ok")
PY
}

echo "[2/3] reference solution on the regenerated archive"
INCIDENT_LOGS="$WORK/gen/logs" INCIDENT_ANSWER="$WORK/oracle.json" "$PY" "$TASK/solution/analyze.py" > /dev/null
result="$(score "$WORK/oracle.json")"
[ "$result" = "ok" ] || { echo "      FAIL: oracle disagrees with ground truth: $result"; exit 1; }
echo "      ok: oracle matches the ground truth"

echo "[3/3] decoys must each miss at least one field"
for decoy in "$TASK"/proofs/decoys/*.sh; do
  sed "s#/solution#$TASK/solution#; s#python3 #$PY #" "$decoy" > "$WORK/decoy.sh"
  rm -f "$WORK/decoy.json"
  INCIDENT_LOGS="$WORK/gen/logs" INCIDENT_ANSWER="$WORK/decoy.json" bash "$WORK/decoy.sh" > /dev/null 2>&1 || true
  if [ ! -f "$WORK/decoy.json" ]; then
    echo "      FAIL: $(basename "$decoy") produced no answer"; exit 1
  fi
  result="$(score "$WORK/decoy.json")"
  [ "$result" != "ok" ] || { echo "      FAIL: $(basename "$decoy") matched the ground truth"; exit 1; }
  printf '      ok: %-26s fails: %s\n' "$(basename "$decoy")" "$result"
done
echo "check_offline: incident-timeline-forensics ok"
