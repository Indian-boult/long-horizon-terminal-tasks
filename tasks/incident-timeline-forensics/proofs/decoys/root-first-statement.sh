#!/bin/bash
# Mistake: takes the root backend's first data-modifying statement as the moment it took the locks, instead of the statement on the table the waiters were blocked on.
set -euo pipefail
python3 - <<'PY'
import sys
sys.path.insert(0, "/solution")
import analyze

analyze.locking_statement = lambda root_sid, statements, waits: statements[root_sid][0]
analyze.main()
PY
