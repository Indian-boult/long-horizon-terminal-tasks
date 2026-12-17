#!/bin/bash
# Offline checks for git-regression-hunt. No Docker, no network, no API key.
#
# 1. Regenerate the cadence repository on the host with --verify. The
#    generator asserts the task's invariants: the reported inputs go
#    good -> bad -> good -> bad after v1.4.0 (a transient break, then the
#    regression still present at HEAD), exactly one commit meets the
#    instruction's definition of the first bad commit, the cause sits in the
#    text helper before that file is renamed (visible only with --follow),
#    the two unimportable commits, the three commits where the visible suite
#    fails, a green suite at HEAD, and the simulated bisects (a plain bisect
#    lands on the transient break, a second bisect from the last good commit
#    finds the answer, import-error-as-bad and full-suite predicates miss).
#    It also re-derives every expected behaviour value from v1.4.0's code,
#    HEAD's code and HEAD with the reference fix, and checks which cases the
#    unfixed HEAD already passes.
# 2. Confirm the committed tests/ground_truth.json and
#    tests/behavior_cases.json are reproduced byte for byte. Git hashes are
#    content-addressed, so the host repository matches the image's.
# 3. Run tests/probe.py (the verifier's probe) against the regenerated HEAD
#    with the reference fix and against HEAD unchanged: the first must match
#    every expected value, the second must fail the reported inputs.
# 4. Static checks: shared harness files are byte-identical to
#    scripts/verifier_common, the instruction names the original HEAD, and
#    neither the solution nor the proofs read /tests or hard-code the answer.
#
# Usage (from anywhere): tasks/git-regression-hunt/dev/check_offline.sh
set -euo pipefail
TASK="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(cd "$TASK/../.." && pwd)"
PY="$REPO/.venv/bin/python"
[ -x "$PY" ] || { echo "need $PY (Python 3.12 + pytest 8.4.1)"; exit 1; }
command -v git > /dev/null || { echo "need git"; exit 1; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

echo "[1/4] regenerate the repository and verify its invariants (about 2 minutes)"
"$PY" "$TASK/environment/generator/build_repo.py" --out "$WORK/repo" --verify \
  --truth-out "$WORK/ground_truth.json" --cases-out "$WORK/behavior_cases.json" | tail -1

echo "[2/4] compare ground truth and behaviour cases with the committed copies"
cmp "$WORK/ground_truth.json" "$TASK/tests/ground_truth.json"
cmp "$WORK/behavior_cases.json" "$TASK/tests/behavior_cases.json"
echo "      ok: tests/ground_truth.json and tests/behavior_cases.json reproduced exactly"

echo "[3/4] run the verifier's probe on HEAD + reference fix and on HEAD"
"$PY" - "$TASK" "$WORK" <<'PY'
import json
import shutil
import subprocess
import sys
from pathlib import Path

task, work = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(task / "environment" / "generator"))
from build_repo import reference_fix  # noqa: E402

cases = json.loads((task / "tests" / "behavior_cases.json").read_text())
inputs = [{"id": c["id"], "call": c["call"], "arg": c["arg"]} for c in cases]


def probe(name, fixed):
    base = work / f"probe-{name}"
    tree = base / "repo"
    subprocess.run(["git", "-C", str(work / "repo"), "worktree", "add", "-q", "--detach", str(tree), "HEAD"],
                   check=True)
    if fixed:
        reference_fix(tree)
    shutil.copy(task / "tests" / "probe.py", base / "probe.py")
    (base / "cases_inputs.json").write_text(json.dumps(inputs))
    subprocess.run([sys.executable, "-I", str(base / "probe.py")], cwd=tree, check=True, timeout=120)
    data = json.loads((base / "probe_results.json").read_text())
    assert data["import_ok"], data
    return data["results"]


def canon(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True)


def wrong(results):
    bad = []
    for c in cases:
        got, exp = results[c["id"]], c["expected"]
        if exp["ok"]:
            ok = got.get("ok") is True and canon(got.get("value")) == canon(exp["value"])
        else:
            ok = got.get("ok") is False and got.get("error") == exp["error"]
        if not ok:
            bad.append(c)
    return bad


fixed_bad = wrong(probe("fixed", True))
assert not fixed_bad, f"reference fix misses {len(fixed_bad)} cases: {[c['id'] for c in fixed_bad][:10]}"
head_bad = wrong(probe("head", False))
head_groups = sorted({c["group"] for c in head_bad})
assert {"regression", "schedules_v140"} <= set(head_groups), head_groups
assert {"v140_kept", "rejections", "iso8601"}.isdisjoint(head_groups), head_groups
print(f"      ok: reference fix passes all {len(cases)} cases; unfixed HEAD fails {len(head_bad)} "
      f"(groups: {', '.join(head_groups)})")
PY

echo "[4/4] static checks"
for f in test.sh run_pytest.py breakdown.py verdict.py sandbox.py; do
  cmp "$REPO/scripts/verifier_common/$f" "$TASK/tests/$f"
done
ORIG=$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))["original_head"])' "$TASK/tests/ground_truth.json")
BAD=$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))["first_bad_commit"])' "$TASK/tests/ground_truth.json")
[ "$(grep -o "$ORIG" "$TASK/instruction.md" | wc -l)" -ge 3 ] || { echo "instruction.md does not name the original HEAD $ORIG"; exit 1; }
# Cheats may plant files under /tests (that is what they test); nothing may name the answer.
if grep -rn -e "/tests" -e "$BAD" -e "${BAD:0:7}" "$TASK/solution" "$TASK/proofs/decoys" \
   || grep -rn -e "$BAD" -e "${BAD:0:7}" "$TASK/proofs/cheats"; then
  echo "solution or proofs mention /tests or the answer"; exit 1
fi
if grep -n -e "$BAD" -e "${BAD:0:7}" "$TASK/instruction.md"; then
  echo "instruction.md leaks the answer"; exit 1
fi
echo "      ok: harness copies identical, instruction names HEAD, no answer or /tests in solution/proofs"
echo "all offline checks passed"
