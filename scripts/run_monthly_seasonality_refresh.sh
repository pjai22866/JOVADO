#!/bin/zsh
# Refresh completed monthly seasonality directly from JOVADO's canonical
# daily-price master.  This must not re-import the old dashboard/yfinance
# monthly table: when official NSE EOD won the daily source, legacy monthly
# values could otherwise overwrite the same seasonality record later.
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
refresh_log="/tmp/jovado-monthly-seasonality-refresh.log"
lock_dir="/tmp/jovado-monthly-seasonality-refresh.lock"

if ! mkdir "$lock_dir" 2>/dev/null; then
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') monthly seasonality skipped: another run is active" >> "$refresh_log"
  exit 0
fi
trap 'rmdir "$lock_dir" 2>/dev/null || true' EXIT

if [[ ! -x "$python_bin" || ! -f "$runtime_backend/app/engines/data/jobs/refresh_monthly_returns.py" ]]; then
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') monthly seasonality skipped: JOVADO source/runtime is not ready" >> "$refresh_log"
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  start_docker_desktop
  for attempt in {1..60}; do
    docker info >/dev/null 2>&1 && break
    sleep 2
  done
fi

if ! docker info >/dev/null 2>&1; then
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') monthly seasonality sync failed: Docker Desktop is not ready" >> "$refresh_log"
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
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') monthly seasonality sync failed: JOVADO database is not ready" >> "$refresh_log"
  exit 1
fi

print -r -- "$(date '+%Y-%m-%d %H:%M:%S') canonical monthly seasonality refresh started" >> "$refresh_log"
cd /tmp
PYTHONPATH="$runtime_backend" "$python_bin" -m app.engines.data.jobs.refresh_monthly_returns >> "$refresh_log" 2>&1
print -r -- "$(date '+%Y-%m-%d %H:%M:%S') canonical monthly seasonality refresh finished" >> "$refresh_log"
