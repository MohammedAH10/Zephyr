#!/usr/bin/env bash
# Start the Zephyr FastAPI backend detached from the terminal.
cd "$(dirname "$0")/.." || exit 1
pkill -f "uvicorn app.main" 2>/dev/null
sleep 1
setsid nohup .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 \
  > /tmp/opencode/zephyr-backend.log 2>&1 < /dev/null &
disown
sleep 3
curl -s -m 5 http://127.0.0.1:8000/health && echo " <- backend is up"
