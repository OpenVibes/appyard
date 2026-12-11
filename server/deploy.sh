#!/bin/bash
# Copy the project to a server over SSH, build, run the tests in the image, then (re)start it.
# Usage: server/deploy.sh [ssh-host]   (default: $APPYARD_HOST or "pc")
set -euo pipefail
cd "$(dirname "$0")/.."
HOST="${1:-${APPYARD_HOST:-pc}}"
DIR="${APPYARD_DIR:-Desktop/appyard}"
rsync -az --delete --exclude .git --exclude .venv --exclude __pycache__ --exclude '*.egg-info' --exclude .pytest_cache \
  --exclude .superpowers --exclude server/.env --exclude android --exclude brand --exclude docs --exclude /site ./ "$HOST:$DIR/"
ssh "$HOST" bash -s -- "$DIR" "${APPYARD_PORT:-8860}" <<'REMOTE'
set -euo pipefail
cd ~/"$1/server"; PORT="$2"
docker compose build -q
if ! docker run --rm --network none --entrypoint python appyard-api -m pytest -q -p no:cacheprovider /src/tests > /tmp/appyard-tests.log 2>&1; then
  tail -5 /tmp/appyard-tests.log; echo "Tests failed, not restarting. See /tmp/appyard-tests.log on the server."; exit 1
fi
tail -1 /tmp/appyard-tests.log
docker compose up -d 2>&1 | tail -1
want=$(docker image inspect -f '{{.Id}}' appyard-api); got=$(docker inspect -f '{{.Image}}' appyard-api-1)
[ "$want" = "$got" ] || { echo "The running container isn't the new build."; exit 1; }
for _ in $(seq 1 20); do
  h=$(curl -fsS -m 3 "http://127.0.0.1:$PORT/api/v1/health" 2>/dev/null || true)
  case "$h" in *appyard*) echo "$h"; exit 0;; esac
  sleep 2
done
echo "AppYard isn't answering on port $PORT (got: $h). Is another app using it? See: docker logs appyard-api-1"; exit 1
REMOTE
