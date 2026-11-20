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
refresh_pid_file="/tmp/jovado-market-refresh.lock/active-pid"
refresh_stop_file="/tmp/jovado-market-refresh.lock/stop-requested"
telegram_command_launch_agent="/Users/jaimin/Library/LaunchAgents/com.jaimin.jovado.telegram-commands.plist"
intraday_monitor_launch_agent="/Users/jaimin/Library/LaunchAgents/com.jaimin.jovado.intraday-monitor.plist"
home_market_map_launch_agent="/Users/jaimin/Library/LaunchAgents/com.jaimin.jovado.home-market-map.plist"
hourly_pulse_launch_agent="/Users/jaimin/Library/LaunchAgents/com.jaimin.jovado.hourly-pulse.plist"
runtime_root="${JOVADO_RUNTIME_ROOT:-/Users/jaimin/Library/Application Support/JOVADO/runtime}"
project_dir="${0:A:h}"

stop_port() {
  local port="$1"
  local name="$2"
  local -a process_ids
  local pid process_cwd attempt
  process_ids=("${(@f)$(lsof -nP -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)}")
  if [[ -z "${process_ids[*]}" ]]; then
    echo "$name is not running."
    return 0
  fi
  echo "Stopping $name..."
  for pid in "${process_ids[@]}"; do
    process_cwd=$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p')
    case "$process_cwd" in
      "$project_dir/frontend"|"$project_dir/backend"|"$runtime_root/backend") ;;
      "$runtime_root"/web-releases/*)
        local release_stamp="${process_cwd##*/}"
        if [[ "$process_cwd" != "$runtime_root/web-releases/$release_stamp" || ! "$release_stamp" =~ ^[0-9a-f]{40}$ ]]; then
          echo "Refusing to stop unverified process $pid on port $port ($process_cwd)."
          return 1
        fi
        ;;
      *) echo "Refusing to stop unverified process $pid on port $port ($process_cwd)."; return 1 ;;
    esac
    kill "$pid" 2>/dev/null || true
    for attempt in {1..40}; do
      if ! lsof -a -p "$pid" -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then break; fi
      sleep 0.25
    done
    if lsof -a -p "$pid" -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
      echo "$name has not stopped; keeping its identity record."
      return 1
    fi
  done
}

stop_port "$frontend_port" "JOVADO web"
stop_port "$backend_port" "JOVADO API"
stop_port "$fallback_backend_port" "JOVADO fallback API"
stop_port "$upstox_callback_port" "JOVADO Upstox callback"
rm -f "$runtime_root/jovado-api.pid" "$runtime_root/jovado-oauth.pid" "$runtime_root/jovado-web.pid"

# The Telegram helper is a short local check while JOVADO is active.  Unload
# it here, so it cannot wake the Mac or reach the database after the user has
# intentionally stopped the application.
launchctl bootout "gui/$(id -u)" "$telegram_command_launch_agent" >/dev/null 2>&1 || true
launchctl bootout "gui/$(id -u)" "$intraday_monitor_launch_agent" >/dev/null 2>&1 || true
launchctl bootout "gui/$(id -u)" "$home_market_map_launch_agent" >/dev/null 2>&1 || true
launchctl bootout "gui/$(id -u)" "$hourly_pulse_launch_agent" >/dev/null 2>&1 || true

# A scheduled/catch-up refresh has no listening port.  Its PID is written by
# JOVADO's own refresh runner, which lets this shortcut stop only that exact
# job without accidentally interrupting another Python program on the Mac.
if [[ -f "$refresh_pid_file" ]]; then
  refresh_pid=$(<"$refresh_pid_file")
  if [[ "$refresh_pid" == <-> ]] && kill -0 "$refresh_pid" 2>/dev/null; then
    echo "Stopping active TradON data refresh..."
    : > "$refresh_stop_file"
    kill "$refresh_pid" 2>/dev/null || true
  else
    rm -f "$refresh_pid_file"
  fi
else
  echo "JOVADO data refresh is not running."
fi

if docker ps --format '{{.Names}}' | grep -qx "$postgres_container"; then
  docker stop "$postgres_container" >/dev/null
  echo "JOVADO PostgreSQL stopped; saved data was preserved."
else
  echo "JOVADO PostgreSQL is not running."
fi

echo "TradON stopped."
