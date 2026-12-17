#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
docker compose up -d --wait db
(cd apps/api && .venv/bin/alembic upgrade head)
for image in aisc-local:1 aisc-check:1; do
  docker image inspect "$image" >/dev/null || { echo 'Run sh scripts/build-local.sh first.'; exit 1; }
done
children=''
stop_children() {
  for pid in $children; do kill -TERM "$pid" 2>/dev/null || true; done
  wait || true
}
trap stop_children EXIT
trap 'exit 0' INT TERM
(cd apps/api && exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --no-access-log) &
children="$!"
(cd apps/web && exec ./node_modules/.bin/vite) &
children="$children $!"
sleep 2
for pid in $children; do kill -0 "$pid"; done
(cd apps/api && exec .venv/bin/python -m app.worker) &
children="$children $!"
while true; do
  sleep 3
  for pid in $children; do kill -0 "$pid"; done
done
