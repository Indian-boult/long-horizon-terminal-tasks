#!/bin/bash
# Verifier entry point, shared by every task in this suite (scripts/check.sh
# enforces that each tasks/*/tests/test.sh is a byte-for-byte copy).
#
# It runs as root in a fresh verifier container (task.toml sets
# verifier.environment_mode = "separate"), so the agent's processes, edited
# system files and any files it planted under /logs are not present. Only the
# paths listed in task.toml `artifacts` are copied over from the agent's
# container, and the tests treat them as untrusted input.
set -u

VDIR=/logs/verifier
mkdir -p "$VDIR"
rm -f "$VDIR/reward.txt" "$VDIR/reward.json" "$VDIR/checks.json"
echo 0 > "$VDIR/reward.txt"
# Hidden test data stays unreadable while agent code runs as the sandbox user.
# (/logs/verifier is a host bind mount where chmod has no effect; verdict.py
# cleans it instead.)
chown -R root:root /tests && chmod 700 /tests

unset PYTHONPATH PYTHONSTARTUP PYTHONHOME PYTEST_ADDOPTS PYTEST_PLUGINS
export PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1

# Every test function must run; parametrized tests only add to this floor.
MIN_CHECKS=$(cat /tests/test_*.py | grep -c '^def test_')

cd /tests
/usr/local/bin/python3 -I -m pytest -c /tests/pytest.ini --rootdir=/tests \
    -p no:cacheprovider -rA /tests/test_*.py
STATUS=$?
if ! /usr/local/bin/python3 -I /tests/verdict.py "$STATUS" "$MIN_CHECKS"; then
    rm -rf "$VDIR/reward.json" "$VDIR/reward.txt"
    echo 0 > "$VDIR/reward.txt"
    echo "verdict failed; reward forced to 0"
fi
