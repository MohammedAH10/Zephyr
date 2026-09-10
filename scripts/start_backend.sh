#!/usr/bin/env bash
# Start the Zephyr FastAPI backend detached from the terminal.
cd "$(dirname "$0")/.." || exit 1
pkill -f "uvicorn app.main" 2>/dev/null
sleep 1
setsid nohup .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 \
  > /tmp/zephyr-backend.log 2>&1 < /dev/null &
disown
sleep 3
curl -fsS -m 5 http://127.0.0.1:8000/health && echo " <- backend is up"
