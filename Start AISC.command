#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.docker/bin:$PATH"
if ! command -v docker >/dev/null; then
  echo "Install Docker Desktop and complete the README setup first."
  exit 1
fi
if ! docker info >/dev/null 2>&1; then
  echo "Waiting for Docker Desktop…"
  /usr/bin/open -a Docker
  tries=60
  until docker info >/dev/null 2>&1; do
    tries=$((tries-1))
    [ "$tries" -gt 0 ] || { echo "Check Docker Desktop, then try again."; exit 1; }
    sleep 2
  done
fi
export AISC_OPEN_BROWSER=1
exec sh scripts/start-local.sh
