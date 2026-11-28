#!/usr/bin/env bash
# Hope's landing script: once the deploy key is authorized on the repo,
#   ./push-to-github.sh <owner>/<repo>
# adds the remote (idempotent), pushes main, prints the clone URL.
set -euo pipefail
SLUG="${1:?usage: push-to-github.sh <owner>/<repo>}"
export GIT_SSH_COMMAND="ssh -i $HOME/.ssh/cluttergoblin_deploy -o StrictHostKeyChecking=accept-new"
git remote remove origin 2>/dev/null || true
git remote add origin "git@github.com:${SLUG}.git"
git push -u origin main
echo "clone: https://github.com/${SLUG}.git"
