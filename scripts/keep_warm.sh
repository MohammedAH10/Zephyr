#!/usr/bin/env bash
# Ping the backend health endpoint every 10 minutes.
#
# Render's free web services spin down after inactivity, and the first
# request after a spin-down can take 30-60 seconds. Run this from a machine
# that stays on, or use an uptime monitor such as UptimeRobot.
#
# Usage:
#   ./scripts/keep_warm.sh https://your-service.onrender.com/health

set -u

URL="${1:-http://127.0.0.1:8000/health}"
INTERVAL_SECONDS="${KEEP_WARM_INTERVAL_SECONDS:-600}"

while true; do
  if curl -fsS -m 15 "$URL" >/dev/null 2>&1; then
    echo "$(date -Is) ok $URL"
  else
    echo "$(date -Is) failed $URL"
  fi
  sleep "$INTERVAL_SECONDS"
done
