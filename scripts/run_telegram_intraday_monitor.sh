#!/bin/zsh
# A bounded observer. Never starts Docker, a data refresh, or an order.
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin"
monitor_scripts_dir="${0:A:h}"
monitor_backend="${monitor_scripts_dir:h}/backend"
monitor_python="/Users/jaimin/Downloads/JAIMIN PYTHON/quantora/backend/.venv/bin/python"
monitor_log="/tmp/jovado-intraday-monitor.log"
[[ -x "$monitor_python" && -f "$monitor_backend/app/services/telegram_intraday_monitor.py" ]] || exit 0
jovado_monitor_health=$(docker inspect --format='{{.State.Health.Status}}' jovado_postgres 2>/dev/null || true)
[[ "$jovado_monitor_health" == healthy ]] || exit 0
(cd /tmp && PGCONNECT_TIMEOUT=3 PYTHONPATH="$monitor_backend" "$monitor_python" -m app.services.telegram_intraday_monitor --send) >> "$monitor_log" 2>&1
