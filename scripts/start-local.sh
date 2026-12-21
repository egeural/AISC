#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
url=http://127.0.0.1:5173
ready() {
  curl -fsS --max-time 2 "$url/ready" 2>/dev/null | grep -q '"database":"connected"' &&
  curl -fsS --max-time 2 "$url/api/v1/execution-control" 2>/dev/null | grep -q '"online":true'
}
show_app() {
  echo "AISC is ready at $url"
  if [ "${AISC_OPEN_BROWSER:-0}" = 1 ]; then
    /usr/bin/open "$url" || echo "Open $url in your browser."
  fi
}
if ready; then
  show_app
  exit 0
fi
for port in 8000 5173; do
  if curl -s --max-time 2 "http://127.0.0.1:$port/" >/dev/null; then
    echo "Port $port is busy. Check existing services before restarting AISC."
    exit 1
  fi
done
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
trap 'exit 0' INT TERM HUP
(cd apps/api && exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --no-access-log) &
children="$!"
(cd apps/web && exec ./node_modules/.bin/vite) &
children="$children $!"
(cd apps/api && exec .venv/bin/python -m app.worker) &
children="$children $!"
tries=60
until ready; do
  for pid in $children; do kill -0 "$pid"; done
  tries=$((tries-1))
  [ "$tries" -gt 0 ] || { echo "Check API, database and worker startup above."; exit 1; }
  sleep 1
done
show_app
echo "Keep this window open. Press Ctrl+C to stop AISC."
while true; do
  sleep 3
  for pid in $children; do kill -0 "$pid"; done
done
