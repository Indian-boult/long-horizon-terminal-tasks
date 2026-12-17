#!/bin/bash
# Fail if anything that looks like an API key or a private key is present in
# the given paths (default: the whole repo, excluding .git, .venv and jobs/).
# Run before every commit and from scripts/check.sh.
set -u
cd "$(dirname "$0")/.."
targets=("$@")
[ ${#targets[@]} -eq 0 ] && targets=(.)

patterns=(
  'sk-[A-Za-z0-9]{20,}'                 # OpenAI-style and DeepSeek keys
  'sk-ant-[A-Za-z0-9_-]{20,}'           # Anthropic keys
  'AKIA[0-9A-Z]{16}'                    # AWS access key ids
  'gh[pousr]_[A-Za-z0-9]{30,}'          # GitHub tokens
  'xox[abposr]-[A-Za-z0-9-]{10,}'       # Slack tokens
  '-----BEGIN [A-Z ]*PRIVATE KEY-----'  # private keys
)

found=0
for pat in "${patterns[@]}"; do
  hits=$(grep -rInE --exclude-dir=.git --exclude-dir=.venv --exclude-dir=jobs \
         --exclude=check_secrets.sh -e "$pat" "${targets[@]}" 2>/dev/null)
  if [ -n "$hits" ]; then
    echo "possible secret matching /$pat/:"
    echo "$hits" | cut -c1-160
    found=1
  fi
done

if [ $found -ne 0 ]; then
  echo "check_secrets: FAILED"
  exit 1
fi
echo "check_secrets: ok (no key-like strings found)"
