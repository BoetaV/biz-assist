#!/usr/bin/env bash
# Manually deploy this folder to Railway, without going through GitHub.
#   scripts/deploy.sh                # development (default)
#   scripts/deploy.sh production
# Normally a push to main deploys both environments. The services build from the repo root
# with their own root directory (/backend or /frontend), so upload the whole repo; the
# start commands and healthchecks are service settings (see docs/deploy.md).
set -euo pipefail
ENV="${1:-development}"
cd "$(dirname "$0")/.."

for s in backend worker frontend; do
  echo "→ $s"
  railway up --service "$s" --environment "$ENV" --ci -m "Manual deploy: $s"
done

for s in backend worker frontend; do
  printf "%-9s " "$s"; railway deployment list --service "$s" --environment "$ENV" --limit 1 --json | grep -m1 '"status"'
done
