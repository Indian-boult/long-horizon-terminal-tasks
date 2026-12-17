#!/bin/bash
# Run a model agent on one task with Harbor and collect the per-trial records.
#
# Usage: scripts/run_llm.sh <task> <model> <attempts> <max_turns>
#   scripts/run_llm.sh incident-timeline-forensics deepseek/deepseek-flash 3 30
#
# Needs DEEPSEEK_API_KEY in the environment (load it from a local .env file
# that is never committed; this script does not read or print it). Job folders
# go to jobs/llm/ (git-ignored); scripts/collect_llm.py turns them into lines
# of results/llm_runs.jsonl, which is what gets committed.
set -eu
cd "$(dirname "$0")/.."
task=$1 model=$2 attempts=$3 turns=$4
: "${DEEPSEEK_API_KEY:?set DEEPSEEK_API_KEY first}"
short=${model##*/}
job="${task}__${short}__k${attempts}__t${turns}__$(date +%Y%m%d-%H%M%S)"
mkdir -p jobs/llm
harbor run -p "tasks/$task" -a terminus-2 -m "$model" -k "$attempts" -n "${N_CONCURRENT:-2}" \
  --ak "max_turns=$turns" -o "$PWD/jobs/llm" --job-name "$job" -q -y
.venv/bin/python scripts/collect_llm.py "jobs/llm/$job"
scripts/check_secrets.sh results >/dev/null || { echo "secret scan failed on results/"; exit 1; }
echo "job: jobs/llm/$job"
