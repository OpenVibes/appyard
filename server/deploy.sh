#!/bin/bash
# Copy the project to a server over SSH, build, run the tests in the image, then (re)start it.
# Usage: server/deploy.sh [ssh-host]   (default: $APKYARD_HOST or "pc")
set -euo pipefail
cd "$(dirname "$0")/.."
HOST="${1:-${APKYARD_HOST:-pc}}"
DIR="${APKYARD_DIR:-Desktop/apkyard}"
rsync -az --delete --exclude .git --exclude .venv --exclude __pycache__ --exclude '*.egg-info' --exclude .pytest_cache \
  --exclude .superpowers --exclude server/.env --exclude android --exclude brand --exclude docs ./ "$HOST:$DIR/"
ssh "$HOST" "cd ~/$DIR/server && docker compose build -q && {
  docker run --rm --network none --entrypoint python apkyard-api -m pytest -q -p no:cacheprovider /src/tests > /tmp/apkyard-tests.log 2>&1; rc=\$?
  tail -1 /tmp/apkyard-tests.log
  [ \$rc -eq 0 ] || { echo 'Tests failed, not restarting. See /tmp/apkyard-tests.log on the server.'; exit 1; }
} && docker compose up -d && sleep 4 && curl -s http://127.0.0.1:\${APKYARD_PORT:-8850}/api/v1/health; echo"
