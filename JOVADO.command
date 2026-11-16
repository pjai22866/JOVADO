#!/bin/zsh
set -euo pipefail

project_dir="${0:A:h}"
launch_lock="/tmp/jovado-single-launch.lock"

# A double-click can start two Terminal launches a moment apart. Those two
# launchers then race to stop/start the same API and web ports, causing a
# browser to intermittently reach a half-replaced service. Permit exactly one
# startup sequence at a time; stale locks are recovered only after their PID
# is confirmed gone.
if ! mkdir "$launch_lock" 2>/dev/null; then
  lock_pid=$(cat "$launch_lock/pid" 2>/dev/null || true)
  if [[ -n "$lock_pid" ]] && kill -0 "$lock_pid" 2>/dev/null; then
    echo "JOVADO is already starting. Please wait for that launch to finish before opening it again."
    exit 0
  fi
  rm -f "$launch_lock/pid"
  rmdir "$launch_lock" 2>/dev/null || true
  if ! mkdir "$launch_lock" 2>/dev/null; then
    echo "JOVADO startup is locked. Please wait a moment, then open JOVADO once."
    exit 0
  fi
fi
echo "$$" > "$launch_lock/pid"
trap 'rm -f "$launch_lock/pid"; rmdir "$launch_lock" 2>/dev/null || true' EXIT

# JOVADO has exactly one application API endpoint. The separately registered
# Upstox OAuth callback remains on 8020, but the dashboard must never fall
# back to a second API port: a browser connected to one port while a new API
# starts on another is how old routes and intermittent server errors appeared.
backend_port=8021
# Upstox has the local OAuth callback registered on 8020.  Keep that tiny
# callback listener alive separately while the full JOVADO API runs on 8021.
upstox_callback_port=8020
frontend_port=3010
backend_log="/tmp/jovado-backend.log"
upstox_callback_log="/tmp/jovado-upstox-callback.log"
frontend_log="/tmp/jovado-frontend.log"
launcher_log="/tmp/jovado-launch.log"
postgres_container="jovado_postgres"
python_bin="/Users/jaimin/Downloads/JAIMIN PYTHON/quantora/backend/.venv/bin/python"
# This is the original, user-owned universe used by Quantora's Indices page.
# It provides the index names and their constituent memberships; it is read
# only when JOVADO's own index tables are empty.
index_seed_source="/Users/jaimin/Downloads/JAIMIN PYTHON/scanner and delivery data"
# A managed persistent runtime makes each running service identifiable across
# restarts.  It avoids macOS clearing /tmp while JOVADO is open and lets the
# launcher replace only the process that it started itself.
runtime_root="${JOVADO_RUNTIME_ROOT:-/Users/jaimin/Library/Application Support/JOVADO/runtime}"
runtime_backend="$runtime_root/backend"
backend_source_stamp_file="$runtime_root/backend-source.sha256"
frontend_source_stamp_file="$runtime_root/frontend-source.sha256"
frontend_runtime_mode_file="$runtime_root/frontend-runtime-mode"
web_releases_dir="$runtime_root/web-releases"
backend_pid_file="$runtime_root/jovado-api.pid"
upstox_callback_pid_file="$runtime_root/jovado-oauth.pid"
frontend_pid_file="$runtime_root/jovado-web.pid"
runtime_scripts="$runtime_root/scripts"
market_refresh_runner="$runtime_scripts/run_daily_market_refresh.sh"
market_refresh_check="$runtime_scripts/maybe_run_market_refresh.py"
weekly_market_report_runner="$runtime_scripts/run_weekly_market_report.sh"
monthly_seasonality_runner="$runtime_scripts/run_monthly_seasonality_refresh.sh"
fno_candle_refresh_runner="$runtime_scripts/run_fno_candle_refresh.sh"
telegram_command_runner="$runtime_scripts/run_telegram_command_listener.sh"
intraday_monitor_runner="$runtime_scripts/run_telegram_intraday_monitor.sh"
intraday_monitor_launch_agent="/Users/jaimin/Library/LaunchAgents/com.jaimin.jovado.intraday-monitor.plist"
morning_market_pulse_runner="$runtime_scripts/run_morning_market_pulse.sh"
opening_pulse_runner="$runtime_scripts/run_opening_pulse.sh"
hourly_pulse_runner="$runtime_scripts/run_hourly_pulse.sh"
home_market_map_runner="$runtime_scripts/run_home_market_map.sh"
home_market_map_launch_agent="/Users/jaimin/Library/LaunchAgents/com.jaimin.jovado.home-market-map.plist"
hourly_pulse_launch_agent="/Users/jaimin/Library/LaunchAgents/com.jaimin.jovado.hourly-pulse.plist"
opening_pulse_launch_agent="/Users/jaimin/Library/LaunchAgents/com.jaimin.jovado.opening-pulse.plist"
market_refresh_launch_agent="/Users/jaimin/Library/LaunchAgents/com.jaimin.jovado.market-refresh.plist"
weekly_market_report_launch_agent="/Users/jaimin/Library/LaunchAgents/com.jaimin.jovado.weekly-market-report.plist"
monthly_seasonality_launch_agent="/Users/jaimin/Library/LaunchAgents/com.jaimin.jovado.monthly-seasonality-refresh.plist"
fno_candle_refresh_launch_agent="/Users/jaimin/Library/LaunchAgents/com.jaimin.jovado.fno-candle-refresh.plist"
telegram_command_launch_agent="/Users/jaimin/Library/LaunchAgents/com.jaimin.jovado.telegram-commands.plist"
morning_market_pulse_launch_agent="/Users/jaimin/Library/LaunchAgents/com.jaimin.jovado.morning-market-pulse.plist"
launch_agents_dir="/Users/jaimin/Library/LaunchAgents"
# The launcher opens the currently active delivery page directly, so the user
# never has to find an old tab or remember a long local URL after a restart.
dashboard_url="http://localhost:3010"

cd "$project_dir"

# Finder/AppleScript launches receive a very small PATH (unlike Terminal),
# so Docker's CLI may be installed but invisible to a double-clicked app.
# Add only the standard local locations before verifying Docker.
export PATH="/usr/local/bin:/opt/homebrew/bin:/Applications/Docker.app/Contents/Resources/bin:$PATH"

# Retain a short, user-readable startup trace.  If a local dependency blocks a
# launch, the exact step is available instead of leaving only a silent browser
# error behind.
exec > >(tee -a "$launcher_log") 2>&1
echo ""
echo "=== JOVADO launch $(date '+%Y-%m-%d %H:%M:%S') ==="

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker was not found. Open Docker Desktop or install Docker Desktop first."
  exit 1
fi

start_docker_desktop() {
  # Docker Desktop 4.83 stores its executable inside a nested app bundle on
  # this Mac. Opening either bundle through Finder reports a missing
  # executable, so start the nested executable directly.
  local nested_bundle="/Applications/Docker.app/Contents/MacOS/Docker Desktop.app"
  local nested_executable="$nested_bundle/Contents/MacOS/Docker Desktop"
  if [[ -x "$nested_executable" ]]; then
    "$nested_executable" >/dev/null 2>&1 &
  elif [[ -d "/Applications/Docker.app" ]]; then
    open -a Docker >/dev/null 2>&1 || true
  fi
}

if ! docker info >/dev/null 2>&1; then
  echo "Starting Docker Desktop..."
  if [[ -d "/Applications/Docker.app/Contents/MacOS/Docker Desktop.app" || -d "/Applications/Docker.app" ]]; then
    start_docker_desktop
  else
    echo "Docker Desktop is not installed in /Applications. Install or open Docker Desktop, then start JOVADO again."
    exit 1
  fi
  for attempt in {1..60}; do
    if docker info >/dev/null 2>&1; then break; fi
    sleep 2
  done
fi

if [[ ! -x "$python_bin" ]]; then
  echo "JOVADO needs the local Python runtime at: $python_bin"
  echo "The Quantora environment is missing or not readable."
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "Docker Desktop is not ready yet. Open it, wait until it is ready, then run: jovado"
  exit 1
fi

echo "Starting JOVADO PostgreSQL..."
if docker ps --format '{{.Names}}' | grep -qx "$postgres_container"; then
  :
elif docker ps -a --format '{{.Names}}' | grep -qx "$postgres_container"; then
  docker start "$postgres_container" >/dev/null
else
  docker run -d \
    --name "$postgres_container" \
    -e POSTGRES_USER=jovado \
    -e POSTGRES_PASSWORD=jovado_dev \
    -e POSTGRES_DB=jovado \
    -p 5440:5432 \
    -v jovado_pgdata:/var/lib/postgresql/data \
    --health-cmd='pg_isready -U jovado -d jovado' \
    --health-interval=5s \
    --health-timeout=5s \
    --health-retries=12 \
    postgres:16-alpine >/dev/null
fi

echo -n "Waiting for PostgreSQL"
postgres_ready=0
for attempt in {1..60}; do
  postgres_status=$(docker inspect --format='{{.State.Health.Status}}' "$postgres_container" 2>/dev/null || echo starting)
  if [[ "$postgres_status" == "healthy" ]]; then
    postgres_ready=1
    echo " ready."
    break
  fi
  echo -n "."
  sleep 1
done
if (( postgres_ready == 0 )); then
  echo ""
  echo "PostgreSQL did not become ready. Check: docker logs $postgres_container"
  exit 1
fi

prepare_port() {
  local port="$1"
  local health_url="$2"
  local name="$3"
  local restart_if_stale="${4:-0}"
  local pid_file="${5:-}"
  local process_ids
  local attempt

  stop_port_processes() {
    local target_port="$1"
    local target_name="$2"
    local target_pid_file="$3"
    local -a pids
    local owned_pid

    if [[ ! -f "$target_pid_file" ]]; then
      echo "$target_name is already using port $target_port, but it was not started by this launcher."
      return 1
    fi
    owned_pid=$(tr -d '[:space:]' < "$target_pid_file")
    if [[ ! "$owned_pid" == <-> ]] || ! kill -0 "$owned_pid" 2>/dev/null || ! lsof -a -p "$owned_pid" -iTCP:"$target_port" -sTCP:LISTEN >/dev/null 2>&1; then
      echo "$target_name port record is no longer valid; it will not stop an unverified process automatically."
      rm -f "$target_pid_file"
      return 1
    fi

    # Do not terminate an unrelated local service that happens to use a
    # JOVADO port.  The PID file is written only after this launcher starts a
    # service, so subsequent code updates can be replaced safely.
    pids=("$owned_pid")

    kill "${pids[@]}" 2>/dev/null || true
    for attempt in {1..20}; do
      sleep 0.25
      if ! kill -0 "$owned_pid" 2>/dev/null; then
        rm -f "$target_pid_file"
        return 0
      fi
    done

    echo "Stopping unresponsive $target_name process on port $target_port..."
    kill -9 "${pids[@]}" 2>/dev/null || true
    sleep 0.25
    if ! kill -0 "$owned_pid" 2>/dev/null; then
      rm -f "$target_pid_file"
      return 0
    fi
    return 1
  }

  process_ids=$(lsof -nP -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)
  if [[ -z "$process_ids" ]]; then return 0; fi
  if curl -sf -o /dev/null --max-time 2 "$health_url"; then
    if [[ "$restart_if_stale" == "1" ]]; then
      echo "$name source changed; restarting port $port..."
      stop_port_processes "$port" "$name" "$pid_file"
      return $?
    fi
    echo "$name already running and healthy on port $port."
    return 1
  fi
  echo "Clearing stale $name process on port $port..."
  stop_port_processes "$port" "$name" "$pid_file"
  return $?
}

# Prepare the new runtime before replacing the running API.  Previously the
# launcher stopped here when an old API process could not exit; the source copy
# never happened and a later launch could still serve routes from an old build.
echo "Preparing JOVADO runtime..."
mkdir -p "$runtime_backend"
# A healthy API can still be serving code from the previous launch.  Compare
# the source before copying it into the isolated runtime, then perform one
# controlled replacement only when its backend code actually changed.  This
# avoids both stale routes and the old every-double-click restart race.
backend_source_stamp=$(find "$project_dir/backend/app" "$project_dir/backend/alembic" -type f -name '*.py' -exec shasum {} + | shasum | awk '{print $1}')
previous_backend_source_stamp=$(cat "$backend_source_stamp_file" 2>/dev/null || true)
backend_source_changed=0
if [[ "$backend_source_stamp" != "$previous_backend_source_stamp" ]]; then
  backend_source_changed=1
fi
# A previous failed restart can leave a healthy but older API on the same
# port.  The running service must identify itself as this exact source stamp;
# the local stamp file by itself is not proof of that.
served_backend_stamp=$(curl -fsS --max-time 2 "http://localhost:$backend_port/health" 2>/dev/null | "$python_bin" -c 'import json, sys; print((json.load(sys.stdin).get("runtime_stamp") or ""))' 2>/dev/null || true)
if [[ "$served_backend_stamp" != "$backend_source_stamp" ]]; then
  backend_source_changed=1
fi
# The normal daily app must not keep Next.js' file watcher and hot-reload
# runtime alive.  Rebuild the optimized web app only when its source changes,
# then leave the smaller production server running for regular use.
# Next writes build output to frontend/build. Prune generated output before
# hashing so old cache files cannot block startup or invalidate every build.
echo "Checking JOVADO web sources..."
frontend_source_stamp=$(find "$project_dir/frontend" \
  \( -path "$project_dir/frontend/node_modules" \
     -o -path "$project_dir/frontend/.next" \
     -o -path "$project_dir/frontend/build" \) -prune -o \
  -type f ! -name '.DS_Store' ! -name '*.tsbuildinfo' \
  ! -path "$project_dir/frontend/next-env.d.ts" \
  -exec shasum {} + | LC_ALL=C sort | shasum | awk '{print $1}')
previous_frontend_source_stamp=$(cat "$frontend_source_stamp_file" 2>/dev/null || true)
previous_frontend_runtime_mode=$(cat "$frontend_runtime_mode_file" 2>/dev/null || true)
frontend_source_changed=0
if [[ "$frontend_source_stamp" != "$previous_frontend_source_stamp" || "$previous_frontend_runtime_mode" != "production" ]]; then
  frontend_source_changed=1
fi
# The Next runtime has its own stamp endpoint for the same reason as the API:
# a responsive old frontend is not proof that the new UI is live.
served_frontend_stamp=$(curl -fsS --max-time 2 "http://localhost:$frontend_port/api/runtime" 2>/dev/null | "$python_bin" -c 'import json, sys; print((json.load(sys.stdin).get("runtimeStamp") or ""))' 2>/dev/null || true)
if [[ "$served_frontend_stamp" != "$frontend_source_stamp" ]]; then
  frontend_source_changed=1
fi
web_release="$web_releases_dir/$frontend_source_stamp"
if ! rsync -a --delete --exclude '__pycache__' --exclude '.pytest_cache' "$project_dir/backend/" "$runtime_backend/"; then
  echo ""
  echo "macOS blocked Terminal from reading the JOVADO folder in Documents."
  echo "Open System Settings > Privacy & Security > Full Disk Access, enable Terminal, then run: jovado"
  exit 1
fi
mkdir -p "$runtime_scripts"
if ! rsync -a "$project_dir/scripts/sync_sqlite_daily.py" "$project_dir/scripts/refresh_legacy_market_source.py" "$project_dir/scripts/maybe_run_market_refresh.py" "$project_dir/scripts/run_daily_market_refresh.sh" "$project_dir/scripts/run_daily_database_backup.sh" "$project_dir/scripts/run_weekly_market_report.sh" "$project_dir/scripts/run_monthly_seasonality_refresh.sh" "$project_dir/scripts/run_fno_candle_refresh.sh" "$project_dir/scripts/run_morning_market_pulse.sh" "$project_dir/scripts/poll_telegram_commands.py" "$project_dir/scripts/run_telegram_command_poll.sh" "$project_dir/scripts/run_telegram_command_listener.sh" "$runtime_scripts/"; then
  echo "JOVADO could not prepare its after-market refresh job."
  exit 1
fi
chmod 700 "$market_refresh_runner"
chmod 700 "$runtime_scripts/run_daily_database_backup.sh"
chmod 700 "$weekly_market_report_runner"
chmod 700 "$monthly_seasonality_runner"
chmod 700 "$fno_candle_refresh_runner"
chmod 700 "$telegram_command_runner"
rsync -a "$project_dir/scripts/run_telegram_intraday_monitor.sh" "$project_dir/scripts/run_opening_pulse.sh" "$project_dir/scripts/run_hourly_pulse.sh" "$project_dir/scripts/run_home_market_map.sh" "$runtime_scripts/"
chmod 700 "$opening_pulse_runner" "$hourly_pulse_runner" "$home_market_map_runner"
chmod 700 "$intraday_monitor_runner"
chmod 700 "$morning_market_pulse_runner"
chmod 700 "$runtime_root"
if [[ -f "$runtime_backend/.env" ]]; then chmod 600 "$runtime_backend/.env"; fi
echo "Preparing database migrations..."
(cd /tmp && PYTHONPATH="$runtime_backend" JOVADO_BACKEND_DIR="$runtime_backend" JOVADO_CONFIG_ENV_FILE="$project_dir/backend/.env" "$python_bin" -c 'import os; from alembic.config import Config; from alembic import command; backend_dir=os.environ["JOVADO_BACKEND_DIR"]; cfg=Config(os.path.join(backend_dir, "alembic.ini")); cfg.set_main_option("script_location", os.path.join(backend_dir, "alembic")); cfg.set_main_option("prepend_sys_path", backend_dir); command.upgrade(cfg, "head")')

# A normal Desktop double-click keeps a healthy unchanged API running.  A
# source update replaces it once, only after the updated runtime and database
# migrations are prepared above.
start_api=0
if prepare_port "$backend_port" "http://localhost:$backend_port/health" "JOVADO API" "$backend_source_changed" "$backend_pid_file"; then
  start_api=1
elif (( backend_source_changed )); then
  # Do not mark a new source version as live when an older listener still
  # owns the port.  That previously made the launcher look successful while
  # the browser continued to call an old API, producing intermittent server
  # errors and missing routes after an update.
  echo "JOVADO could not safely replace the existing API process."
  echo "Use STOP_JOVADO.command once, then open JOVADO again. The new code has not been marked as live."
  exit 1
fi
if (( start_api )); then
  echo "Starting JOVADO API..."
  (cd /tmp && PYTHONPATH="$runtime_backend" JOVADO_CONFIG_ENV_FILE="$project_dir/backend/.env" JOVADO_RUNTIME_STAMP="$backend_source_stamp" JOVADO_LIVE_COLLECTOR_ENABLED=1 nohup "$python_bin" -m uvicorn app.main:app --host 0.0.0.0 --port "$backend_port" > "$backend_log" 2>&1 & print -r -- "$!" > "$backend_pid_file")
fi

# Do not run app.main on 8020: it would start a second setup-monitor worker.
# This listener only accepts the broker's OAuth return, then saves the token
# into the same PostgreSQL database read by the primary API on 8021.
# The broker callback is independent from the main API.  Keeping a healthy
# listener avoids turning an otherwise successful app update into a failed
# launch merely because an existing OAuth callback is still serving 8020.
if curl -sf -o /dev/null --max-time 2 "http://localhost:$upstox_callback_port/health"; then
  echo "JOVADO Upstox callback already running and healthy on port $upstox_callback_port."
else
  if ! prepare_port "$upstox_callback_port" "http://localhost:$upstox_callback_port/health" "JOVADO Upstox callback" 0 "$upstox_callback_pid_file"; then
    echo "JOVADO could not start the Upstox callback listener on port $upstox_callback_port."
    exit 1
  fi
  echo "Starting JOVADO Upstox callback listener..."
  (cd /tmp && PYTHONPATH="$runtime_backend" nohup "$python_bin" -m uvicorn app.upstox_callback_server:app --host 127.0.0.1 --port "$upstox_callback_port" > "$upstox_callback_log" 2>&1 & print -r -- "$!" > "$upstox_callback_pid_file")
fi

echo -n "Waiting for API"
api_ready=0
for attempt in {1..60}; do
  if curl -sf -o /dev/null --max-time 2 "http://localhost:$backend_port/health"; then
    api_ready=1
    echo " ready."
    break
  fi
  echo -n "."
  sleep 1
done
if (( api_ready == 0 )); then
  echo ""
  echo "API did not start. Check $backend_log"
  exit 1
fi
print -r -- "$backend_source_stamp" > "$backend_source_stamp_file"

echo -n "Waiting for Upstox callback"
callback_ready=0
for attempt in {1..20}; do
  if curl -sf -o /dev/null --max-time 2 "http://localhost:$upstox_callback_port/health"; then
    callback_ready=1
    echo " ready."
    break
  fi
  echo -n "."
  sleep 1
done
if (( callback_ready == 0 )); then
  echo ""
  echo "Upstox callback listener did not start. Check $upstox_callback_log"
  exit 1
fi

# A fresh JOVADO database has the tables but no index universe. That made the
# Indices page look blank even though its UI and API were healthy. Seed the
# exact same 53-index / constituent universe Quantora uses, only when the
# table is empty; normal launches never rewrite an existing universe.
ensure_index_universe() {
  local index_count
  if [[ ! -f "$index_seed_source/nifty_indices.py" ]]; then
    echo "Index universe source was not found; keeping the existing index data."
    return 0
  fi

  index_count=$("$python_bin" -c 'import psycopg; con=psycopg.connect("postgresql://jovado:jovado_dev@127.0.0.1:5440/jovado", connect_timeout=5); cur=con.cursor(); cur.execute("SELECT count(*) FROM india.indices"); print(cur.fetchone()[0]); cur.close(); con.close()' 2>/dev/null || echo "unavailable")
  if [[ "$index_count" != "0" ]]; then
    return 0
  fi

  echo "Seeding the Quantora-compatible index universe..."
  "$python_bin" "$project_dir/scripts/seed_index_constituents.py" --source-path "$index_seed_source"
  "$python_bin" "$project_dir/scripts/seed_upstox_index_keys.py"
}

ensure_index_universe

# Install one local after-market refresh.  The job is deliberately separate
# from the web server: it can update data even when the browser is closed.
# It runs at 6:45 PM, Monday through Friday, and uses a lock so a catch-up
# started after a missed evening can never overlap it.
# A separate Saturday schedule produces the weekly report from the latest
# completed data; it does not recalculate a fresh/incomplete market session.
install_market_refresh_schedule() {
  # A schedule must never prevent the dashboard from opening.  Finder can run
  # with different privacy permissions from Terminal, so leave existing jobs
  # alone and continue with JOVADO if macOS denies access to LaunchAgents.
  if ! mkdir -p "$launch_agents_dir" 2>/dev/null || [[ ! -w "$launch_agents_dir" ]]; then
    echo "JOVADO could not update background schedules from this launcher; existing schedules remain unchanged."
    return 0
  fi
  cat > "$market_refresh_launch_agent" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.jaimin.jovado.market-refresh</string>
  <key>ProgramArguments</key>
  <array><string>$market_refresh_runner</string></array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>JOVADO_CONFIG_ENV_FILE</key><string>$project_dir/backend/.env</string>
    <key>JOVADO_FINANCIAL_DATA_DIR</key><string>$project_dir/data/financials</string>
  </dict>
  <key>StartCalendarInterval</key>
  <array>
    <dict><key>Weekday</key><integer>1</integer><key>Hour</key><integer>18</integer><key>Minute</key><integer>45</integer></dict>
    <dict><key>Weekday</key><integer>2</integer><key>Hour</key><integer>18</integer><key>Minute</key><integer>45</integer></dict>
    <dict><key>Weekday</key><integer>3</integer><key>Hour</key><integer>18</integer><key>Minute</key><integer>45</integer></dict>
    <dict><key>Weekday</key><integer>4</integer><key>Hour</key><integer>18</integer><key>Minute</key><integer>45</integer></dict>
    <dict><key>Weekday</key><integer>5</integer><key>Hour</key><integer>18</integer><key>Minute</key><integer>45</integer></dict>
    <dict><key>Weekday</key><integer>1</integer><key>Hour</key><integer>19</integer><key>Minute</key><integer>15</integer></dict>
    <dict><key>Weekday</key><integer>2</integer><key>Hour</key><integer>19</integer><key>Minute</key><integer>15</integer></dict>
    <dict><key>Weekday</key><integer>3</integer><key>Hour</key><integer>19</integer><key>Minute</key><integer>15</integer></dict>
    <dict><key>Weekday</key><integer>4</integer><key>Hour</key><integer>19</integer><key>Minute</key><integer>15</integer></dict>
    <dict><key>Weekday</key><integer>5</integer><key>Hour</key><integer>19</integer><key>Minute</key><integer>15</integer></dict>
  </array>
  <key>StandardOutPath</key><string>/tmp/jovado-market-refresh-launchd.log</string>
  <key>StandardErrorPath</key><string>/tmp/jovado-market-refresh-launchd.log</string>
</dict>
</plist>
PLIST
  launchctl bootout "gui/$(id -u)" "$market_refresh_launch_agent" >/dev/null 2>&1 || true
  launchctl bootstrap "gui/$(id -u)" "$market_refresh_launch_agent" >/dev/null 2>&1 || \
    echo "JOVADO could not activate the after-market refresh schedule; it will retry on the next launch."

  # One clear before-market planning message. The runner itself checks the
  # official NSE calendar, so a weekday exchange holiday is skipped rather
  # than sending an unnecessary notification.
  cat > "$morning_market_pulse_launch_agent" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.jaimin.jovado.morning-market-pulse</string>
  <key>ProgramArguments</key>
  <array><string>$morning_market_pulse_runner</string></array>
  <key>StartCalendarInterval</key>
  <array>
    <dict><key>Weekday</key><integer>6</integer><key>Hour</key><integer>9</integer><key>Minute</key><integer>0</integer></dict>
    <dict><key>Weekday</key><integer>1</integer><key>Hour</key><integer>8</integer><key>Minute</key><integer>45</integer></dict>
    <dict><key>Weekday</key><integer>2</integer><key>Hour</key><integer>8</integer><key>Minute</key><integer>45</integer></dict>
    <dict><key>Weekday</key><integer>3</integer><key>Hour</key><integer>8</integer><key>Minute</key><integer>45</integer></dict>
    <dict><key>Weekday</key><integer>4</integer><key>Hour</key><integer>8</integer><key>Minute</key><integer>45</integer></dict>
    <dict><key>Weekday</key><integer>5</integer><key>Hour</key><integer>8</integer><key>Minute</key><integer>45</integer></dict>
  </array>
  <key>StandardOutPath</key><string>/tmp/jovado-morning-market-pulse-launchd.log</string>
  <key>StandardErrorPath</key><string>/tmp/jovado-morning-market-pulse-launchd.log</string>
</dict>
</plist>
PLIST
  launchctl bootout "gui/$(id -u)" "$morning_market_pulse_launch_agent" >/dev/null 2>&1 || true
  launchctl bootstrap "gui/$(id -u)" "$morning_market_pulse_launch_agent" >/dev/null 2>&1 || \
    echo "JOVADO could not activate the morning Market Pulse+ schedule; it will retry on the next launch."

  cat > "$opening_pulse_launch_agent" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.jaimin.jovado.opening-pulse</string>
  <key>ProgramArguments</key><array><string>$opening_pulse_runner</string></array>
  <key>StartCalendarInterval</key><array>
    <dict><key>Hour</key><integer>9</integer><key>Minute</key><integer>15</integer></dict>
    <dict><key>Hour</key><integer>9</integer><key>Minute</key><integer>30</integer></dict>
    <dict><key>Hour</key><integer>9</integer><key>Minute</key><integer>31</integer></dict>
    <dict><key>Hour</key><integer>9</integer><key>Minute</key><integer>32</integer></dict>
    <dict><key>Hour</key><integer>9</integer><key>Minute</key><integer>33</integer></dict>
  </array>
  <key>StandardOutPath</key><string>/tmp/jovado-opening-pulse.log</string>
  <key>StandardErrorPath</key><string>/tmp/jovado-opening-pulse.log</string>
</dict></plist>
PLIST
  launchctl bootout "gui/$(id -u)" "$opening_pulse_launch_agent" >/dev/null 2>&1 || true
  launchctl bootstrap "gui/$(id -u)" "$opening_pulse_launch_agent" >/dev/null 2>&1 || \
    echo "JOVADO could not activate the Opening Pulse schedule; it will retry on the next launch."

  cat > "$hourly_pulse_launch_agent" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.jaimin.jovado.hourly-pulse</string>
  <key>ProgramArguments</key><array><string>$hourly_pulse_runner</string></array>
  <key>StartCalendarInterval</key><array>
    <dict><key>Hour</key><integer>9</integer><key>Minute</key><integer>15</integer></dict>
    <dict><key>Hour</key><integer>9</integer><key>Minute</key><integer>30</integer></dict>
    <dict><key>Hour</key><integer>10</integer><key>Minute</key><integer>15</integer></dict>
    <dict><key>Hour</key><integer>10</integer><key>Minute</key><integer>18</integer></dict>
    <dict><key>Hour</key><integer>10</integer><key>Minute</key><integer>19</integer></dict>
    <dict><key>Hour</key><integer>11</integer><key>Minute</key><integer>15</integer></dict>
    <dict><key>Hour</key><integer>11</integer><key>Minute</key><integer>18</integer></dict>
    <dict><key>Hour</key><integer>11</integer><key>Minute</key><integer>19</integer></dict>
    <dict><key>Hour</key><integer>12</integer><key>Minute</key><integer>15</integer></dict>
    <dict><key>Hour</key><integer>12</integer><key>Minute</key><integer>18</integer></dict>
    <dict><key>Hour</key><integer>12</integer><key>Minute</key><integer>19</integer></dict>
    <dict><key>Hour</key><integer>13</integer><key>Minute</key><integer>15</integer></dict>
    <dict><key>Hour</key><integer>13</integer><key>Minute</key><integer>18</integer></dict>
    <dict><key>Hour</key><integer>13</integer><key>Minute</key><integer>19</integer></dict>
    <dict><key>Hour</key><integer>14</integer><key>Minute</key><integer>15</integer></dict>
    <dict><key>Hour</key><integer>14</integer><key>Minute</key><integer>18</integer></dict>
    <dict><key>Hour</key><integer>14</integer><key>Minute</key><integer>19</integer></dict>
    <dict><key>Hour</key><integer>15</integer><key>Minute</key><integer>15</integer></dict>
    <dict><key>Hour</key><integer>15</integer><key>Minute</key><integer>18</integer></dict>
    <dict><key>Hour</key><integer>15</integer><key>Minute</key><integer>19</integer></dict>
  </array>
  <key>StandardOutPath</key><string>/tmp/jovado-hourly-pulse.log</string>
  <key>StandardErrorPath</key><string>/tmp/jovado-hourly-pulse.log</string>
</dict></plist>
PLIST
  launchctl bootout "gui/$(id -u)" "$hourly_pulse_launch_agent" >/dev/null 2>&1 || true
  launchctl bootstrap "gui/$(id -u)" "$hourly_pulse_launch_agent" >/dev/null 2>&1 || \
    echo "JOVADO could not activate Hourly Pulse data capture; it will retry on the next launch."

  cat > "$home_market_map_launch_agent" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.jaimin.jovado.home-market-map</string>
  <key>ProgramArguments</key><array><string>$home_market_map_runner</string></array>
  <key>StartCalendarInterval</key>
  <array>
    <dict><key>Hour</key><integer>11</integer><key>Minute</key><integer>45</integer></dict>
    <dict><key>Hour</key><integer>11</integer><key>Minute</key><integer>46</integer></dict>
    <dict><key>Hour</key><integer>11</integer><key>Minute</key><integer>47</integer></dict>
    <dict><key>Hour</key><integer>13</integer><key>Minute</key><integer>45</integer></dict>
    <dict><key>Hour</key><integer>13</integer><key>Minute</key><integer>46</integer></dict>
    <dict><key>Hour</key><integer>13</integer><key>Minute</key><integer>47</integer></dict>
    <dict><key>Hour</key><integer>15</integer><key>Minute</key><integer>40</integer></dict>
    <dict><key>Hour</key><integer>15</integer><key>Minute</key><integer>45</integer></dict>
    <dict><key>Hour</key><integer>16</integer><key>Minute</key><integer>0</integer></dict>
    <dict><key>Hour</key><integer>16</integer><key>Minute</key><integer>15</integer></dict>
    <dict><key>Hour</key><integer>17</integer><key>Minute</key><integer>0</integer></dict>
    <dict><key>Hour</key><integer>18</integer><key>Minute</key><integer>0</integer></dict>
    <dict><key>Hour</key><integer>19</integer><key>Minute</key><integer>0</integer></dict>
    <dict><key>Hour</key><integer>20</integer><key>Minute</key><integer>20</integer></dict>
    <dict><key>Hour</key><integer>20</integer><key>Minute</key><integer>45</integer></dict>
    <dict><key>Hour</key><integer>21</integer><key>Minute</key><integer>15</integer></dict>
    <dict><key>Hour</key><integer>21</integer><key>Minute</key><integer>30</integer></dict>
  </array>
  <key>StandardOutPath</key><string>/tmp/jovado-home-market-map.log</string>
  <key>StandardErrorPath</key><string>/tmp/jovado-home-market-map.log</string>
</dict></plist>
PLIST
  launchctl bootout "gui/$(id -u)" "$home_market_map_launch_agent" >/dev/null 2>&1 || true
  launchctl bootstrap "gui/$(id -u)" "$home_market_map_launch_agent" >/dev/null 2>&1 || \
    echo "JOVADO could not activate the Home Market Map schedule; it will retry on the next launch."

  cat > "$weekly_market_report_launch_agent" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.jaimin.jovado.weekly-market-report</string>
  <key>ProgramArguments</key>
  <array><string>$weekly_market_report_runner</string></array>
  <key>StartCalendarInterval</key>
  <dict><key>Weekday</key><integer>6</integer><key>Hour</key><integer>9</integer><key>Minute</key><integer>0</integer></dict>
  <key>StandardOutPath</key><string>/tmp/jovado-weekly-market-report-launchd.log</string>
  <key>StandardErrorPath</key><string>/tmp/jovado-weekly-market-report-launchd.log</string>
</dict>
</plist>
PLIST
  launchctl bootout "gui/$(id -u)" "$weekly_market_report_launch_agent" >/dev/null 2>&1 || true
  launchctl bootstrap "gui/$(id -u)" "$weekly_market_report_launch_agent" >/dev/null 2>&1 || \
    echo "JOVADO could not activate the Saturday report schedule; it will retry on the next launch."

  # Monthly returns are a historical research data-set, not an intraday feed.
  # Re-download them once after a month closes so provisional bars are
  # corrected without putting a large yfinance task on the daily path.
  cat > "$monthly_seasonality_launch_agent" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.jaimin.jovado.monthly-seasonality-refresh</string>
  <key>ProgramArguments</key>
  <array><string>$monthly_seasonality_runner</string></array>
  <key>StartCalendarInterval</key>
  <dict><key>Day</key><integer>3</integer><key>Hour</key><integer>17</integer><key>Minute</key><integer>0</integer></dict>
  <key>StandardOutPath</key><string>/tmp/jovado-monthly-seasonality-refresh-launchd.log</string>
  <key>StandardErrorPath</key><string>/tmp/jovado-monthly-seasonality-refresh-launchd.log</string>
</dict>
</plist>
PLIST
  launchctl bootout "gui/$(id -u)" "$monthly_seasonality_launch_agent" >/dev/null 2>&1 || true
  launchctl bootstrap "gui/$(id -u)" "$monthly_seasonality_launch_agent" >/dev/null 2>&1 || \
    echo "JOVADO could not activate the monthly seasonality schedule; it will retry on the next launch."

  # This is intentionally independent of the legacy SQLite source. It
  # refreshes canonical 15m/1h F&O candles from Upstox after the regular
  # session, then verifies each stored symbol/timeframe pair.
  cat > "$fno_candle_refresh_launch_agent" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.jaimin.jovado.fno-candle-refresh</string>
  <key>ProgramArguments</key>
  <array><string>$fno_candle_refresh_runner</string></array>
  <key>StartCalendarInterval</key>
  <array>
    <dict><key>Weekday</key><integer>1</integer><key>Hour</key><integer>16</integer><key>Minute</key><integer>10</integer></dict>
    <dict><key>Weekday</key><integer>2</integer><key>Hour</key><integer>16</integer><key>Minute</key><integer>10</integer></dict>
    <dict><key>Weekday</key><integer>3</integer><key>Hour</key><integer>16</integer><key>Minute</key><integer>10</integer></dict>
    <dict><key>Weekday</key><integer>4</integer><key>Hour</key><integer>16</integer><key>Minute</key><integer>10</integer></dict>
    <dict><key>Weekday</key><integer>5</integer><key>Hour</key><integer>16</integer><key>Minute</key><integer>10</integer></dict>
  </array>
  <key>StandardOutPath</key><string>/tmp/jovado-fno-candle-refresh-launchd.log</string>
  <key>StandardErrorPath</key><string>/tmp/jovado-fno-candle-refresh-launchd.log</string>
</dict>
</plist>
PLIST
  launchctl bootout "gui/$(id -u)" "$fno_candle_refresh_launch_agent" >/dev/null 2>&1 || true
  launchctl bootstrap "gui/$(id -u)" "$fno_candle_refresh_launch_agent" >/dev/null 2>&1 || \
    echo "JOVADO could not activate the F&O candle schedule; it will retry on the next launch."

  cat > "$intraday_monitor_launch_agent" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.jaimin.jovado.intraday-monitor</string>
  <key>ProgramArguments</key><array><string>$intraday_monitor_runner</string></array>
  <key>RunAtLoad</key><true/>
  <key>StartInterval</key><integer>300</integer>
  <key>StandardOutPath</key><string>/tmp/jovado-intraday-monitor-launchd.log</string>
  <key>StandardErrorPath</key><string>/tmp/jovado-intraday-monitor-launchd.log</string>
</dict></plist>
PLIST
  launchctl bootout "gui/$(id -u)" "$intraday_monitor_launch_agent" >/dev/null 2>&1 || true
  launchctl bootstrap "gui/$(id -u)" "$intraday_monitor_launch_agent" >/dev/null 2>&1 || \
    echo "JOVADO could not activate the intraday observer; it will retry on the next launch."

  # Telegram commands use one small long-poll process while JOVADO is open.
  # Telegram holds the wait, so the Mac stays idle between messages. The
  # process never starts Docker or a market refresh; STOP_JOVADO.command
  # unloads it immediately.
  cat > "$telegram_command_launch_agent" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.jaimin.jovado.telegram-commands</string>
  <key>ProgramArguments</key>
  <array><string>$telegram_command_runner</string></array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>/tmp/jovado-telegram-commands-launchd.log</string>
  <key>StandardErrorPath</key><string>/tmp/jovado-telegram-commands-launchd.log</string>
</dict>
</plist>
PLIST
  launchctl bootout "gui/$(id -u)" "$telegram_command_launch_agent" >/dev/null 2>&1 || true
  launchctl bootstrap "gui/$(id -u)" "$telegram_command_launch_agent" >/dev/null 2>&1 || \
    echo "JOVADO could not activate the Telegram command check; use the Telegram page button instead."
}

install_market_refresh_schedule

# A closed or sleeping Mac can miss a calendar-triggered task. On launch, do
# one lightweight database check; only a missing confirmed session starts the
# same locked worker in the background. Normal launches remain cool and fast.
if [[ -f "$market_refresh_check" ]]; then
  catchup_decision=$(cd /tmp && PYTHONPATH="$runtime_backend" "$python_bin" "$market_refresh_check" 2>/dev/null || true)
  if [[ "$catchup_decision" == *'"run": true'* ]]; then
    echo "A missed after-market refresh was found; catching up in the background."
    JOVADO_CONFIG_ENV_FILE="$project_dir/backend/.env" JOVADO_FINANCIAL_DATA_DIR="$project_dir/data/financials" nohup "$market_refresh_runner" >> /tmp/jovado-market-refresh-launchd.log 2>&1 &
  fi
fi

# Prepare the replacement before stopping a working dashboard. The source
# checkout may be synced by File Provider, which can leave dependencies as
# placeholders and block TypeScript while reading them.
prepare_web_release() {
  if [[ -s "$web_release/build/BUILD_ID" && -f "$web_release/.jovado-built" ]]; then
    return 0
  fi
  echo "Preparing local JOVADO web dependencies..."
  mkdir -p "$web_release" || return 1
  rsync -a --delete --exclude node_modules --exclude build --exclude .next \
    --exclude '*.tsbuildinfo' --exclude .jovado-built "$project_dir/frontend/" "$web_release/" || return 1
  (cd "$web_release" && npm ci --prefer-offline --no-audit --no-fund) || return 1
  echo "Building optimized JOVADO web..."
  (cd "$web_release" && npm run build) || return 1
  : > "$web_release/.jovado-built"
}
if (( frontend_source_changed )) || ! curl -sf -o /dev/null --max-time 2 "http://localhost:$frontend_port"; then
  if ! prepare_web_release; then
    echo "JOVADO web build failed. Check $launcher_log."
    exit 1
  fi
fi

start_web=0
if prepare_port "$frontend_port" "http://localhost:$frontend_port" "JOVADO web" "$frontend_source_changed" "$frontend_pid_file"; then
  start_web=1
elif (( frontend_source_changed )); then
  # Same guard as the API: never advance the frontend source stamp while a
  # previous Next server is still answering on the live port.
  echo "JOVADO could not safely replace the existing web process."
  echo "Use STOP_JOVADO.command once, then open JOVADO again. The new UI has not been marked as live."
  exit 1
fi
if (( start_web )); then
  # The port may have closed between the health check and prepare_port.
  prepare_web_release || exit 1
  echo "Starting optimized JOVADO web..."
  (cd "$web_release" && env \
    NEXT_PUBLIC_API_BASE_URL="http://localhost:$backend_port" \
    API_INTERNAL_BASE_URL="http://localhost:$backend_port" \
    JOVADO_FRONTEND_STAMP="$frontend_source_stamp" \
    nohup node node_modules/next/dist/bin/next start --hostname 0.0.0.0 --port "$frontend_port" > "$frontend_log" 2>&1 & print -r -- "$!" > "$frontend_pid_file")
fi

echo -n "Waiting for web"
web_ready=0
for attempt in {1..60}; do
  served_frontend_stamp=$(curl -fsS --max-time 2 "http://localhost:$frontend_port/api/runtime" 2>/dev/null | "$python_bin" -c 'import json, sys; print((json.load(sys.stdin).get("runtimeStamp") or ""))' 2>/dev/null || true)
  if [[ "$served_frontend_stamp" == "$frontend_source_stamp" ]]; then
    web_ready=1
    echo " ready."
    break
  fi
  echo -n "."
  sleep 1
done
if (( web_ready == 0 )); then
  echo ""
  echo "Web app did not start. Check $frontend_log"
  exit 1
fi
print -r -- "$frontend_source_stamp" > "$frontend_source_stamp_file"
print -r -- "production" > "$frontend_runtime_mode_file"
if [[ "$previous_frontend_source_stamp" != "$frontend_source_stamp" && "$previous_frontend_source_stamp" =~ ^[0-9a-f]{40}$ ]]; then
  rm -rf -- "$web_releases_dir/$previous_frontend_source_stamp"
fi

echo ""
echo "JOVADO is ready: http://localhost:$frontend_port"
echo "Open: $dashboard_url"
echo "API log: $backend_log"
echo "Web log: $frontend_log"
open_dashboard() {
  # Some Macs have no default handler registered for localhost URLs. Use an
  # installed browser explicitly before falling back to macOS' default route.
  local browser
  for browser in "Google Chrome" "Safari" "Microsoft Edge"; do
    if open -Ra "$browser" >/dev/null 2>&1 && open -a "$browser" "$dashboard_url"; then
      return 0
    fi
  done
  open "$dashboard_url"
}

if ! open_dashboard; then
  echo "Open this address in Google Chrome: $dashboard_url"
fi
