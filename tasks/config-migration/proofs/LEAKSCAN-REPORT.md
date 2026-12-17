# Leak scan: indian-boult/config-migration

**Overall: PASS** (0 problems, 3 notes).

Task folder `config-migration`, image built from environment/Dockerfile, scanned on 2026-12-17 with `vpk leakscan`. The agent runs as root (image default) in /app. Scanned 6249 files; compared against 13 files from tests/ and solution/ and 0 secret strings. This file is rendered from `proofs/leakscan-results.json`.

## Problems

None found.

## Notes

| Kind | Where | Detail |
|---|---|---|
| agent-root | `/app/docs/legacy-format.md` | the agent runs as root, so it can modify these files the verifier reads; the verifier should compare them against pristine copies in tests/ or known hashes |
| agent-root-programs | `/bin/bash, /usr/local/bin/python3, /usr/sbin/nologin` | the verifier runs these programs from the agent's filesystem and a root agent can replace them; only a separate verifier environment rules that out |
| allowed-copy | `/app/schema/service-config.schema.json` | same bytes as tests/service-config.schema.json (allowed: pristine copy of the JSON Schema the agent is given in /app/schema; the verifier validates against this copy so an edited /app/schema cannot loosen validation) |

## Files the verifier reads that exist in the image

Data files: `/app/docs/legacy-format.md`.

Programs: `/bin/bash`, `/usr/local/bin/python3`, `/usr/sbin/nologin`.

Absolute paths found in tests/ (verifier-only locations such as /tests and /logs are left out): `/app/docs/legacy-format.md`, `/app/legacy`, `/app/migrated`, `/bin/bash`, `/tmp/verifier.XXXXXXXX`, `/usr/local/bin`, `/usr/local/bin/python3`, `/usr/sbin/nologin`.
