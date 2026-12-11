#!/bin/bash
# A throwaway AppYard on http://127.0.0.1:8851 with made-up apps, for screenshots and for trying the
# phone app in an emulator (http://10.0.2.2:8851). Everything lives in a temp folder and goes when it stops.
# Sign in as demo@example.com with the password it prints. Usage: PYTHON=path/to/python scripts/demo-server.sh
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}" PORT="${PORT:-8851}" BASE="http://127.0.0.1:${PORT:-8851}"
D="$(mktemp -d)"; trap 'kill $SRV 2>/dev/null; rm -rf "$D"' EXIT
PASS="${DEMO_PASSWORD:-demo-$RANDOM-$RANDOM}"
APPYARD_DATA="$D" "$PY" -m appyard.cli serve --host 127.0.0.1 --port "$PORT" >"$D/log" 2>&1 & SRV=$!
for _ in $(seq 1 50); do curl -fs "$BASE/api/v1/health" >/dev/null 2>&1 && break; sleep .2; done
json() { "$PY" -c "import sys,json;print(json.load(sys.stdin)['$1'])"; }
TOK=$(curl -fsS "$BASE/api/v1/auth/register" -H 'Content-Type: application/json' -d "{\"email\":\"demo@example.com\",\"password\":\"$PASS\",\"name\":\"Sam\"}" | json token)
A=(-H "Authorization: Bearer $TOK")
KEY=$(curl -fsS "${A[@]}" "$BASE/api/v1/keys" -H 'Content-Type: application/json' -d '{"name":"Claude Code"}' | json token)
up() { curl -fsS "${A[@]}" -F "file=@tests/fixtures/$1" --form-string "notes=$2" --form-string "channel=${3:-stable}" "$BASE/api/v1/upload" >/dev/null; }
edit() { curl -fsS -X PATCH "${A[@]}" -H 'Content-Type: application/json' "$BASE/api/v1/apps/$1" -d "$2" >/dev/null; }
up alpha-1.apk $'First version.\n\n- Write notes\n- Search them'
up alpha-2.apk $'- **Tables** you edit cell by cell\n- Faster search\n- Fixed the keyboard hiding the last line'
up alpha-3.apk 'Trying out a new editor.' beta
up beta-1.apk 'Every station, one tap.'
up gamma-1.apk $'- World clock\n- Alarms'
edit com.example.alpha '{"summary":"Notes that work offline","developer":"Sam Rivers","category":"Productivity","featured":true,"site_url":"https://example.com/notes","description":"Plain notes that **sync** through your own server.\n\n- Works offline\n- Search by words or by meaning\n- No account needed"}'
edit com.example.beta '{"summary":"Internet radio, no ads","developer":"Sam Rivers","category":"Entertainment"}'
edit com.example.gamma '{"summary":"Clocks and alarms","developer":"Sam Rivers","category":"Tools"}'
curl -fsS -X PUT "${A[@]}" -H 'Content-Type: application/json' "$BASE/api/v1/apps/com.example.alpha/review" -d '{"stars":5,"text":"Opens instantly."}' >/dev/null
curl -fsS -X PUT "${A[@]}" -H 'Content-Type: application/json' "$BASE/api/v1/apps/com.example.gamma/access" -d '{"visibility":"admins"}' >/dev/null
echo "ready $BASE  email=demo@example.com  password=$PASS  key=$KEY"
wait $SRV
