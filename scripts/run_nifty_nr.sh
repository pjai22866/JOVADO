#!/bin/zsh
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin"
read nr_hour nr_minute <<< "$(TZ=Asia/Kolkata date '+%H %M')"
nr_day=$((10#$nr_hour * 60 + 10#$nr_minute))
(( nr_day >= 560 && nr_day < 934 )) || exit 0
nr_offset=$(((nr_day - 555) % 5))
(( nr_offset >= 1 && nr_offset < 4 )) || exit 0
nr_root="${0:A:h:h}"
nr_python="/Users/jaimin/Downloads/JAIMIN PYTHON/quantora/backend/.venv/bin/python"
[[ -x "$nr_python" && -f "$nr_root/backend/app/services/nifty_nr_alerts.py" ]] || exit 0
[[ "$(docker inspect --format='{{.State.Health.Status}}' jovado_postgres 2>/dev/null || true)" == healthy ]] || exit 0
cd /tmp
PGCONNECT_TIMEOUT=3 PYTHONPATH="$nr_root/backend" "$nr_python" -m app.services.scheduled_worker nifty-nr --send
