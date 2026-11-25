#!/usr/bin/env bash
# Deploy Biz-Assist to Railway from this folder (no git needed).
#   scripts/deploy.sh                # development (default)
#   scripts/deploy.sh production
# Service settings (start commands, healthchecks, Dockerfile builder) live on the Railway
# services themselves; see docs/deploy.md. The worker shares the backend's code but must not
# pick up backend/railway.json, so it's uploaded from a copy that carries its own config.
set -euo pipefail
ENV="${1:-development}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "→ API (runs database migrations before it starts)"
railway up "$ROOT/backend" --path-as-root --service backend --environment "$ENV" --ci -m "API deploy"

echo "→ Worker"
(cd "$ROOT/backend" && tar --exclude-from=.railwayignore -cf - .) | (cd "$TMP" && tar -xf -)
cp "$ROOT/backend/railway.worker.json" "$TMP/railway.json"
railway up "$TMP" --path-as-root --service worker --environment "$ENV" --ci -m "Worker deploy"

echo "→ Web app"
railway up "$ROOT/frontend" --path-as-root --service frontend --environment "$ENV" --ci -m "Web app deploy"

for s in backend worker frontend; do
  printf "%-9s " "$s"; railway deployment list --service "$s" --environment "$ENV" --limit 1 --json | grep -m1 '"status"'
done
