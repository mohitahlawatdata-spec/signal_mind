#!/usr/bin/env bash
# Rehearses a restore on this machine: backs up the database of the running stack, restores it
# into a clean PostgreSQL of its own, times both, checks the result and removes the copy.
# The stack must be running: docker compose up. It only reads that database.
set -euo pipefail
cd "$(dirname "$0")/.."

copy=signalmind-restore-drill
port="${DRILL_PORT:-55433}"
user=postgresql://signalmind:signalmind@localhost
backup=$(mktemp)
finish() {
  rm -f "$backup"
  docker rm --force --volumes "$copy" >/dev/null 2>&1 || true
}


# A backup is of one moment, and the comparison needs the same one.
docker compose stop api worker auth >/dev/null 2>&1
trap 'finish; docker compose start auth api worker >/dev/null 2>&1' EXIT

started=$(date +%s.%N)
# Roles belong to the server and not to the database, so they are saved first.
docker compose exec -T db pg_dumpall -U signalmind --roles-only >"$backup.roles"
docker compose exec -T db pg_dump -U signalmind --format custom signalmind >"$backup"
backed_up=$(date +%s.%N)

docker run --detach --name "$copy" --publish "127.0.0.1:$port:5432" \
  --env POSTGRES_USER=signalmind --env POSTGRES_PASSWORD=signalmind postgres:17-alpine >/dev/null
until docker exec "$copy" pg_isready -h 127.0.0.1 -U signalmind >/dev/null 2>&1; do sleep 0.2; done
ready=$(date +%s.%N)

grep -v 'CREATE ROLE signalmind;' "$backup.roles" | docker exec -i "$copy" \
  psql -q -v ON_ERROR_STOP=1 -U signalmind postgres >/dev/null
rm -f "$backup.roles"
docker exec -i "$copy" pg_restore -U signalmind --dbname signalmind --exit-on-error <"$backup"
restored=$(date +%s.%N)

(cd backend && DATABASE_URL="$user:$port/signalmind" uv run python -m signalmind.restore_check \
  "$user:${DB_PORT:-5432}/signalmind") || failed=1

size=$(docker exec "$copy" psql -U signalmind -tAc "SELECT pg_size_pretty(pg_database_size('signalmind'))")
awk -v a="$started" -v b="$backed_up" -v c="$ready" -v d="$restored" -v size="$size" 'BEGIN {
  printf "Database: %s. Backup: %.1f s. Restore: %.1f s, after %.1f s to start a clean server.\n",
    size, b - a, d - c, c - b }'
exit "${failed:-0}"
