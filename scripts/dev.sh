#!/usr/bin/env bash
# Run the Zephyr backend and the Next.js UI together.
#
#   ./scripts/dev.sh
#
# Ctrl-C stops both. Logs are tagged so you can tell them apart.
set -uo pipefail
cd "$(dirname "$0")/.."

BACKEND_PORT=8000
WEB_PORT=3000
pids=()

cleanup() {
  trap - INT TERM EXIT
  for pid in "${pids[@]:-}"; do
    kill "$pid" 2>/dev/null || true
  done
  wait 2>/dev/null || true
  echo
  echo "stopped"
}
trap cleanup INT TERM EXIT

if [ ! -f .env ]; then
  echo "no .env found; create one from .env.example and fill in the API keys" >&2
  exit 1
fi

if [ ! -d .venv ]; then
  echo "installing backend dependencies"
  uv sync || exit 1
fi

if [ ! -d web/node_modules ]; then
  echo "installing web dependencies"
  (cd web && npm install) || exit 1
fi

echo "starting backend on :$BACKEND_PORT"
uv run uvicorn app.main:app --host 0.0.0.0 --port "$BACKEND_PORT" --reload 2>&1 \
  | sed -u 's/^/[api] /' &
pids+=("$!")

for _ in $(seq 1 30); do
  if curl -fsS -m 1 "http://127.0.0.1:$BACKEND_PORT/health" >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done

if ! curl -fsS -m 2 "http://127.0.0.1:$BACKEND_PORT/health" >/dev/null 2>&1; then
  echo "backend did not come up; is the API key in .env valid?" >&2
  exit 1
fi

echo "starting web on :$WEB_PORT"
(cd web && npm run dev -- --port "$WEB_PORT") 2>&1 | sed -u 's/^/[web] /' &
pids+=("$!")

cat <<EOF

  Zephyr is starting up

    UI       http://localhost:$WEB_PORT
    API      http://127.0.0.1:$BACKEND_PORT
    health   http://127.0.0.1:$BACKEND_PORT/health

  Ctrl-C to stop both.

EOF

wait
