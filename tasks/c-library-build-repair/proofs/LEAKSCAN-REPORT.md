# Leak scan: indian-boult/c-library-build-repair

**Overall: PASS** (0 problems, 5 notes).

Task folder `c-library-build-repair`, image built from environment/Dockerfile, scanned on 2026-12-17 with `vpk leakscan`. The agent runs as root (image default) in /app/rbcsv. Scanned 8622 files; compared against 16 files from tests/ and solution/ and 0 secret strings. This file is rendered from `proofs/leakscan-results.json`.

## Problems

None found.

## Notes

| Kind | Where | Detail |
|---|---|---|
| agent-root-programs | `/bin/bash, /usr/local/bin/python3, /usr/sbin/nologin` | the verifier runs these programs from the agent's filesystem and a root agent can replace them; only a separate verifier environment rules that out |
| allowed-copy | `/app/rbcsv/tests/test_csvtok.c` | same bytes as tests/pristine/tests/test_csvtok.c (allowed: pristine copy of a visible test file, restored before grading) |
| allowed-copy | `/app/rbcsv/tests/test_main.c` | same bytes as tests/pristine/tests/test_main.c (allowed: pristine copy of the visible test the agent already has; the verifier restores tests/ from it before running the Makefile) |
| allowed-copy | `/app/rbcsv/tests/test_ringbuf.c` | same bytes as tests/pristine/tests/test_ringbuf.c (allowed: pristine copy of a visible test file, restored before grading) |
| allowed-copy | `/app/rbcsv/tests/testlib.h` | same bytes as tests/pristine/tests/testlib.h (allowed: pristine copy of the visible test helper header, restored before grading) |

## Files the verifier reads that exist in the image

Data files: none.

Programs: `/bin/bash`, `/usr/local/bin/python3`, `/usr/sbin/nologin`.

Absolute paths found in tests/ (verifier-only locations such as /tests and /logs are left out): `/app/rbcsv`, `/bin/bash`, `/tmp/verifier.XXXXXXXX`, `/usr/local/bin`, `/usr/local/bin/python3`, `/usr/sbin/nologin`, `/var/tmp/rbcsv-make`, `/var/tmp/rbcsv-verify`.
