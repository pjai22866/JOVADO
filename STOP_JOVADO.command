#!/bin/zsh
set -euo pipefail

# JOVADO's main API uses 8021; 8020 is reserved for the small Upstox OAuth
# return listener. Stop both so the next double-click launch cannot reuse a
# stale backend process from an earlier app version.
backend_port=8021
fallback_backend_port=8022
upstox_callback_port=8020
frontend_port=3010
postgres_container="jovado_postgres"

stop_port() {
  local port="$1"
  local name="$2"
  local process_ids
  process_ids=$(lsof -ti:"$port" 2>/dev/null || true)
  if [[ -z "$process_ids" ]]; then
    echo "$name is not running."
    return 0
  fi
  echo "Stopping $name..."
  kill $process_ids 2>/dev/null || true
}

stop_port "$frontend_port" "JOVADO web"
stop_port "$backend_port" "JOVADO API"
stop_port "$fallback_backend_port" "JOVADO fallback API"
stop_port "$upstox_callback_port" "JOVADO Upstox callback"

if docker ps --format '{{.Names}}' | grep -qx "$postgres_container"; then
  docker stop "$postgres_container" >/dev/null
  echo "JOVADO PostgreSQL stopped; saved data was preserved."
else
  echo "JOVADO PostgreSQL is not running."
fi

echo "JOVADO stopped."
