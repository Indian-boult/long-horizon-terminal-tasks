#!/bin/bash
# Regenerate environment/data, tests/truth.csv.gz and tests/inputs.sha256.
# Runs inside the task's pinned base image so the time zone database is the
# one the agent and the verifier use.
set -euo pipefail
TASK="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"
docker run --rm -v "$TASK":/task -w /task "$IMAGE" python3 -I generator/generate.py
