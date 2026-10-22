#!/bin/zsh
# Local market-day morning Telegram worker. It never fetches prices or starts
# a scan: it only reads the last verified master and sends either the concise
# Market Pulse+ plan or a truthful stale-data status.
set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin"

start_docker_desktop() {
  local nested_bundle="/Applications/Docker.app/Contents/MacOS/Docker Desktop.app"
  local nested_executable="$nested_bundle/Contents/MacOS/Docker Desktop"
  if [[ -x "$nested_executable" ]]; then
    "$nested_executable" >/dev/null 2>&1 &
  elif [[ -d "/Applications/Docker.app" ]]; then
    open -a Docker >/dev/null 2>&1 || true
  fi
}

runtime_scripts_dir="${0:A:h}"
runtime_root="${runtime_scripts_dir:h}"
runtime_backend="${runtime_root}/backend"
python_bin="/Users/jaimin/Downloads/JAIMIN PYTHON/quantora/backend/.venv/bin/python"
postgres_container="jovado_postgres"
pulse_log="/tmp/jovado-morning-market-pulse.log"
lock_dir="/tmp/jovado-morning-market-pulse.lock"

if ! mkdir "$lock_dir" 2>/dev/null; then
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') morning pulse skipped: another run is active" >> "$pulse_log"
  exit 0
fi
trap 'rmdir "$lock_dir" 2>/dev/null || true' EXIT

if [[ ! -x "$python_bin" || ! -f "$runtime_backend/app/services/market_pulse_morning.py" ]]; then
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') morning pulse skipped: JOVADO runtime is not ready" >> "$pulse_log"
  exit 0
fi

if ! docker info >/dev/null 2>&1; then
  start_docker_desktop
  for attempt in {1..60}; do
    docker info >/dev/null 2>&1 && break
    sleep 2
  done
fi

if ! docker info >/dev/null 2>&1; then
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') morning pulse failed: Docker Desktop is not ready" >> "$pulse_log"
  exit 1
fi

if docker ps -a --format '{{.Names}}' | grep -qx "$postgres_container"; then
  docker start "$postgres_container" >/dev/null 2>&1 || true
fi

for attempt in {1..60}; do
  jovado_db_health=$(docker inspect --format='{{.State.Health.Status}}' "$postgres_container" 2>/dev/null || true)
  [[ "$jovado_db_health" == "healthy" ]] && break
  sleep 1
done

if [[ "${jovado_db_health:-}" != "healthy" ]]; then
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') morning pulse failed: JOVADO database is not ready" >> "$pulse_log"
  exit 1
fi

print -r -- "$(date '+%Y-%m-%d %H:%M:%S') morning pulse started" >> "$pulse_log"
(cd /tmp && PYTHONPATH="$runtime_backend" "$python_bin" -m app.services.market_pulse_morning) >> "$pulse_log" 2>&1
print -r -- "$(date '+%Y-%m-%d %H:%M:%S') morning pulse finished" >> "$pulse_log"
