#!/bin/bash
# Verifier entry point, shared by every task in this suite (scripts/check.sh
# enforces that each tasks/*/tests/test.sh is a byte-for-byte copy).
#
# Layers of defence against an agent that tries to fake the reward:
#   1. task.toml sets verifier.environment_mode = "separate": this runs as root
#      in a FRESH container, so the agent's processes, edited system files and
#      anything it planted under /tests, /logs or / are not present. Only the
#      paths in task.toml `artifacts` are copied over, and the checks treat
#      them as untrusted input.
#   2. Even so, this script assumes nothing about the state it finds:
#      planted reward files are removed first; the checks run from a fresh
#      mktemp folder holding only the files named in /tests/verifier_files.txt
#      plus the shared harness (a planted __init__.py, conftest.py, ini file,
#      test_*.py or json.py next to them is never seen); python runs isolated
#      (-I); pytest ignores conftest.py and ini files, auto-loads no plugins
#      and imports test modules without touching sys.path.
#   3. Agent-written code runs only through sandbox.run_untrusted(): another
#      process, another user, /tests and the run folder unreadable, all its
#      processes killed before the reward is written.
#   4. verdict.py writes reward.txt last and deletes every other file in
#      /logs/verifier (Harbor prefers reward.json over reward.txt).
set -u

VDIR=/logs/verifier
mkdir -p "$VDIR"
rm -rf "$VDIR/reward.txt" "$VDIR/reward.json" "$VDIR/checks.json"
echo 0 > "$VDIR/reward.txt"
chown -R root:root /tests && chmod 700 /tests

RUN_DIR=$(mktemp -d /tmp/verifier.XXXXXXXX)
chmod 700 "$RUN_DIR"
for name in run_pytest.py breakdown.py verdict.py sandbox.py \
            $(grep -v '^[[:space:]]*#' /tests/verifier_files.txt); do
    case "$name" in
        */*|.*) echo "verifier_files.txt: refusing path '$name'"; exit 1 ;;
    esac
    cp "/tests/$name" "$RUN_DIR/$name" || { echo "missing /tests/$name"; exit 1; }
done

unset PYTHONPATH PYTHONSTARTUP PYTHONHOME PYTEST_ADDOPTS PYTEST_PLUGINS
export PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1

# Every test function must run; parametrized tests only add to this floor.
MIN_CHECKS=$(cat "$RUN_DIR"/test_*.py | grep -c '^def test_')

cd /
/usr/local/bin/python3 -I "$RUN_DIR/run_pytest.py"
STATUS=$?
if ! /usr/local/bin/python3 -I "$RUN_DIR/verdict.py" "$STATUS" "$MIN_CHECKS"; then
    rm -rf "$VDIR/reward.json" "$VDIR/reward.txt"
    echo 0 > "$VDIR/reward.txt"
    echo "verdict failed; reward forced to 0"
fi
