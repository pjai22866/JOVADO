#!/bin/zsh
# Local after-market worker. It is launched by macOS at 6:45 PM on NSE
# weekdays. It first refreshes the trusted source itself, so it never depends
# on a separately remembered legacy task. It never opens a browser, and the
# mkdir lock prevents an overlapping refresh.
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
source_refresh_runner="${runtime_scripts_dir}/refresh_legacy_market_source.py"
python_bin="/Users/jaimin/Downloads/JAIMIN PYTHON/quantora/backend/.venv/bin/python"
postgres_container="jovado_postgres"
refresh_log="/tmp/jovado-market-refresh.log"
lock_dir="/tmp/jovado-market-refresh.lock"

if ! mkdir "$lock_dir" 2>/dev/null; then
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') refresh skipped: another run is active" >> "$refresh_log"
  exit 0
fi
trap 'rmdir "$lock_dir" 2>/dev/null || true' EXIT

if [[ ! -x "$python_bin" || ! -f "$runtime_backend/app/engines/data/jobs/daily_pipeline.py" || ! -f "$source_refresh_runner" ]]; then
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') refresh skipped: JOVADO runtime is not ready" >> "$refresh_log"
  exit 0
fi

# Docker may have been quit since the user last opened JOVADO.  Wake it and
# wait briefly; a failure is written to the log and will be visible as a
# missing refresh rather than creating a misleading report.
if ! docker info >/dev/null 2>&1; then
  start_docker_desktop
  for attempt in {1..60}; do
    docker info >/dev/null 2>&1 && break
    sleep 2
  done
fi

if ! docker info >/dev/null 2>&1; then
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') refresh failed: Docker Desktop is not ready" >> "$refresh_log"
  exit 1
fi

if docker ps -a --format '{{.Names}}' | grep -qx "$postgres_container"; then
  docker start "$postgres_container" >/dev/null 2>&1 || true
fi

for attempt in {1..60}; do
  container_health=$(docker inspect --format='{{.State.Health.Status}}' "$postgres_container" 2>/dev/null || true)
  [[ "$container_health" == "healthy" ]] && break
  sleep 1
done

if [[ "${container_health:-}" != "healthy" ]]; then
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') refresh failed: JOVADO database is not ready" >> "$refresh_log"
  exit 1
fi

print -r -- "$(date '+%Y-%m-%d %H:%M:%S') source refresh started" >> "$refresh_log"
# Source first, then import/recompute. A source failure is logged, but does
# not discard the existing confirmed database. daily_pipeline will mark its
# freshness stale and will not generate a new 'fresh' report from old data.
if ! "$python_bin" "$source_refresh_runner" >> "$refresh_log" 2>&1; then
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') source refresh failed; retaining prior confirmed data" >> "$refresh_log"
else
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') source refresh finished" >> "$refresh_log"
fi
print -r -- "$(date '+%Y-%m-%d %H:%M:%S') JOVADO import and analysis started" >> "$refresh_log"
cd /tmp
PYTHONPATH="$runtime_backend" "$python_bin" -m app.engines.data.jobs.daily_pipeline >> "$refresh_log" 2>&1
print -r -- "$(date '+%Y-%m-%d %H:%M:%S') JOVADO import and analysis finished" >> "$refresh_log"
