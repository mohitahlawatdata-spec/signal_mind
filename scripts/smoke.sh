#!/usr/bin/env bash
# Starts the whole stack in its own Compose project and proves that the API, sign-in,
# the worker and the web app work. It then removes that project and its database, so
# it never touches the data of a stack started with `docker compose up`.
set -euo pipefail
cd "$(dirname "$0")/.."

export COMPOSE_PROJECT_NAME=signalmind-smoke
export DB_PORT="${SMOKE_DB_PORT:-55432}" API_PORT="${SMOKE_API_PORT:-58000}" WEB_PORT="${SMOKE_WEB_PORT:-53000}"
export AUTH_PORT="${SMOKE_AUTH_PORT:-59999}" MAIL_PORT="${SMOKE_MAIL_PORT:-58025}"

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

echo "Sign-in:"
docker compose exec -T api python -m signalmind.invite smoke@example.com >/dev/null
python3 scripts/sign_in_check.py "$AUTH_PORT" "$API_PORT" "$MAIL_PORT" smoke@example.com

echo "Worker:"
for _ in $(seq 1 20); do
  workers=$(docker compose exec -T db psql -U signalmind -tAc \
    "SELECT count(*) FROM jobs.procrastinate_workers WHERE last_heartbeat > now() - interval '30 seconds'")
  [ "$workers" -ge 1 ] && break
  sleep 1
done
[ "$workers" -ge 1 ] || { echo "no worker has reported to the database" >&2; exit 1; }
echo "$workers reporting"

echo "Worker stopped:"
docker compose stop worker >/dev/null 2>&1
status=$(curl --silent --noproxy localhost --write-out '\n%{http_code}' "http://localhost:$API_PORT/health")
echo "$status"
[ "${status##*$'\n'}" = 503 ] || { echo "the health report did not notice" >&2; exit 1; }

echo "Smoke test passed."
