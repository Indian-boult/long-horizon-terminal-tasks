# Leak scan: lhtt/etl-pipeline-repair

**Overall: PASS** (0 problems, 2 notes).

Task folder `etl-pipeline-repair`, image built from environment/Dockerfile, scanned on 2026-12-17 with `vpk leakscan`. The agent runs as root (image default) in /app. Scanned 6603 files; compared against 12 files from tests/ and solution/ and 0 secret strings. This file is rendered from `proofs/leakscan-results.json`.

## Problems

None found.

## Notes

| Kind | Where | Detail |
|---|---|---|
| agent-root | `/app/etl/__main__.py` | the agent runs as root, so it can modify these files the verifier reads; the verifier should compare them against pristine copies in tests/ or known hashes |
| agent-root-programs | `/bin/bash, /usr/local/bin/python3, /usr/sbin/nologin` | the verifier runs these programs from the agent's filesystem and a root agent can replace them; only a separate verifier environment rules that out |

## Files the verifier reads that exist in the image

Data files: `/app/etl/__main__.py`.

Programs: `/bin/bash`, `/usr/local/bin/python3`, `/usr/sbin/nologin`.

Absolute paths found in tests/ (verifier-only locations such as /tests and /logs are left out): `/app/data`, `/app/etl`, `/app/etl/__main__.py`, `/bin/bash`, `/tmp/verifier.XXXXXXXX`, `/usr/local/bin`, `/usr/local/bin/python3`, `/usr/sbin/nologin`.
