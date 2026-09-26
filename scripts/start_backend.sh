#!/usr/bin/env bash
# Start the Zephyr backend in the background and confirm it is healthy.
set -euo pipefail
cd "$(dirname "$0")/.."

pkill -f "uvicorn app.main" 2>/dev/null || true
sleep 1

setsid nohup .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 \
  > /tmp/zephyr-backend.log 2>&1 < /dev/null &
disown

for _ in $(seq 1 15); do
  if curl -fsS -m 2 http://127.0.0.1:8000/health > /dev/null; then
    echo "backend up -> http://127.0.0.1:8000"
    exit 0
  fi
  sleep 1
done

echo "backend failed to start; last log lines:" >&2
tail -n 30 /tmp/zephyr-backend.log >&2
exit 1
