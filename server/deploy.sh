#!/bin/bash
# Copy the project to a server over SSH, build, run the tests in the image, then (re)start it.
# Usage: server/deploy.sh [ssh-host]   (default: $APKYARD_HOST or "pc")
set -euo pipefail
cd "$(dirname "$0")/.."
HOST="${1:-${APKYARD_HOST:-pc}}"
DIR="${APKYARD_DIR:-Desktop/apkyard}"
rsync -az --delete --exclude .git --exclude .venv --exclude __pycache__ --exclude '*.egg-info' --exclude .pytest_cache \
  --exclude .superpowers --exclude server/.env --exclude android --exclude brand --exclude docs ./ "$HOST:$DIR/"
ssh "$HOST" bash -s -- "$DIR" "${APKYARD_PORT:-8860}" <<'REMOTE'
set -euo pipefail
cd ~/"$1/server"; PORT="$2"
docker compose build -q
if ! docker run --rm --network none --entrypoint python apkyard-api -m pytest -q -p no:cacheprovider /src/tests > /tmp/apkyard-tests.log 2>&1; then
  tail -5 /tmp/apkyard-tests.log; echo "Tests failed, not restarting. See /tmp/apkyard-tests.log on the server."; exit 1
fi
tail -1 /tmp/apkyard-tests.log
docker compose up -d 2>&1 | tail -1
want=$(docker image inspect -f '{{.Id}}' apkyard-api); got=$(docker inspect -f '{{.Image}}' apkyard-api-1)
[ "$want" = "$got" ] || { echo "The running container isn't the new build."; exit 1; }
for _ in $(seq 1 20); do
  h=$(curl -fsS -m 3 "http://127.0.0.1:$PORT/api/v1/health" 2>/dev/null || true)
  case "$h" in *apkyard*) echo "$h"; exit 0;; esac
  sleep 2
done
echo "Apkyard isn't answering on port $PORT (got: $h). Is another app using it? See: docker logs apkyard-api-1"; exit 1
REMOTE
