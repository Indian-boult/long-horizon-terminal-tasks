# Leak scan: indian-boult/sensor-data-reconciliation

**Overall: PASS** (0 problems, 1 note).

Task folder `sensor-data-reconciliation`, image built from environment/Dockerfile, scanned on 2026-12-17 with `vpk leakscan`. The agent runs as root (image default) in /app. Scanned 5955 files; compared against 11 files from tests/ and solution/ and 0 secret strings. This file is rendered from `proofs/leakscan-results.json`.

## Problems

None found.

## Notes

| Kind | Where | Detail |
|---|---|---|
| agent-root-programs | `/bin/bash, /usr/local/bin/python3, /usr/sbin/nologin` | the verifier runs these programs from the agent's filesystem and a root agent can replace them; only a separate verifier environment rules that out |

## Files the verifier reads that exist in the image

Data files: none.

Programs: `/bin/bash`, `/usr/local/bin/python3`, `/usr/sbin/nologin`.

Absolute paths found in tests/ (verifier-only locations such as /tests and /logs are left out): `/8/K`, `/D/W`, `/app/data`, `/app/out`, `/app/out/daily.csv`, `/bin/bash`, `/tmp/verifier.XXXXXXXX`, `/usr/local/bin`, `/usr/local/bin/python3`, `/usr/sbin/nologin`, `/wh/V5@`.
