#!/usr/bin/env bash
# Starts the whole stack in its own Compose project and proves that the API, the
# worker and the web app work. It then removes that project and its database, so
# it never touches the data of a stack started with `docker compose up`.
set -euo pipefail
cd "$(dirname "$0")/.."

export COMPOSE_PROJECT_NAME=signalmind-smoke
export DB_PORT="${SMOKE_DB_PORT:-55432}" API_PORT="${SMOKE_API_PORT:-58000}" WEB_PORT="${SMOKE_WEB_PORT:-53000}"

finish() {
  status=$?
  if [ "$status" -ne 0 ]; then
    docker compose ps --all || true
    docker compose logs --tail 50 || true
  fi
  docker compose down --volumes --timeout 10 >/dev/null 2>&1 || true
  exit "$status"
}
trap finish EXIT

docker compose up --build --detach --wait --wait-timeout 180

echo "API, database and worker:"
curl --fail --silent --show-error --noproxy localhost "http://localhost:$API_PORT/health"
echo

echo "Web:"
curl --fail --silent --show-error --noproxy localhost "http://localhost:$WEB_PORT/" | grep -o "<title>[^<]*</title>"

echo "Worker stopped:"
docker compose stop worker >/dev/null 2>&1
status=$(curl --silent --noproxy localhost --write-out '\n%{http_code}' "http://localhost:$API_PORT/health")
echo "$status"
[ "${status##*$'\n'}" = 503 ] || { echo "the health report did not notice" >&2; exit 1; }

echo "Smoke test passed."
