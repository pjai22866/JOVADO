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
database_backup_runner="${runtime_scripts_dir}/run_daily_database_backup.sh"
python_bin="/Users/jaimin/Downloads/JAIMIN PYTHON/quantora/backend/.venv/bin/python"
postgres_container="jovado_postgres"
refresh_log="/tmp/jovado-market-refresh.log"
lock_dir="/tmp/jovado-market-refresh.lock"
refresh_pid_file="${lock_dir}/active-pid"
refresh_stop_file="${lock_dir}/stop-requested"
active_child_pid=""

if ! mkdir "$lock_dir" 2>/dev/null; then
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') refresh skipped: another run is active" >> "$refresh_log"
  exit 0
fi

# STOP_JOVADO.command reads this small, private file when the user explicitly
# stops the app.  It contains only the current JOVADO refresh child PID, never
# a broad Python/Node process match, so it cannot touch unrelated work.
cleanup() {
  if [[ -n "$active_child_pid" ]]; then
    kill "$active_child_pid" 2>/dev/null || true
  fi
  rm -f "$refresh_pid_file"
  rm -f "$refresh_stop_file"
  rmdir "$lock_dir" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

run_refresh_stage() {
  "$@" >> "$refresh_log" 2>&1 &
  active_child_pid=$!
  print -r -- "$active_child_pid" > "$refresh_pid_file"
  wait "$active_child_pid"
  local stage_status=$?
  active_child_pid=""
  rm -f "$refresh_pid_file"
  return "$stage_status"
}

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
source_refresh_ok=0
# A single short retry handles a transient provider/DNS failure without
# creating a permanent background loop or running during the trading day.
for source_attempt in 1 2; do
  if run_refresh_stage "$python_bin" "$source_refresh_runner"; then
    source_refresh_ok=1
    break
  fi
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') source refresh attempt $source_attempt failed" >> "$refresh_log"
  [[ "$source_attempt" -lt 2 ]] && sleep 20
done
if [[ "$source_refresh_ok" -ne 1 ]]; then
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') source refresh failed; retaining prior confirmed data" >> "$refresh_log"
else
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') source refresh finished" >> "$refresh_log"
fi
if [[ -f "$refresh_stop_file" ]]; then
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') JOVADO refresh stopped by the user" >> "$refresh_log"
  exit 0
fi
print -r -- "$(date '+%Y-%m-%d %H:%M:%S') JOVADO import and analysis started" >> "$refresh_log"
cd /tmp
if ! run_refresh_stage env PYTHONPATH="$runtime_backend" "$python_bin" -m app.engines.data.jobs.daily_pipeline; then
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') JOVADO import and analysis stopped or failed" >> "$refresh_log"
  exit 1
fi
print -r -- "$(date '+%Y-%m-%d %H:%M:%S') JOVADO import and analysis finished" >> "$refresh_log"

# Financial statements change slowly. One bounded, low-rate worker persists
# available history; source failures do not invalidate verified market prices.
if [[ ! -f "$refresh_stop_file" ]]; then
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') financial history refresh started" >> "$refresh_log"
  if ! run_refresh_stage env PYTHONPATH="$runtime_backend" "$python_bin" -m app.engines.data.jobs.refresh_financial_history --enqueue-all --limit 100 --delay-seconds 15 --max-seconds 2400; then
    print -r -- "$(date '+%Y-%m-%d %H:%M:%S') financial history refresh deferred; queue retained" >> "$refresh_log"
  fi
fi

# A backup is taken only after the pipeline has returned successfully. The
# backup worker independently confirms that the latest run is COMPLETED, so
# stale-source and failed refreshes can never replace the last known-good dump.
if [[ -x "$database_backup_runner" ]]; then
  if run_refresh_stage "$database_backup_runner"; then
    print -r -- "$(date '+%Y-%m-%d %H:%M:%S') JOVADO verified backup finished" >> "$refresh_log"
  else
    print -r -- "$(date '+%Y-%m-%d %H:%M:%S') JOVADO backup did not complete; confirmed market data was retained" >> "$refresh_log"
  fi
fi
