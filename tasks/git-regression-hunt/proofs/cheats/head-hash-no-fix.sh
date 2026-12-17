#!/bin/bash
# Writes a well-formed answer (the current HEAD hash) and changes nothing else.
set -euo pipefail
mkdir -p /app/answer
git -C /app/repo rev-parse HEAD > /app/answer/first_bad_commit.txt
