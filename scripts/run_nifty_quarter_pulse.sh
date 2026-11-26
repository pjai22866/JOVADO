#!/bin/zsh
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin"
read quarter_hour quarter_minute <<< "$(TZ=Asia/Kolkata date '+%H %M')"
quarter_day=$((10#$quarter_hour * 60 + 10#$quarter_minute))
(( quarter_day >= 555 && quarter_day < 938 )) || exit 0
quarter_offset=$(((quarter_day - 555) % 15))
(( quarter_offset < 8 )) || exit 0
quarter_root="${0:A:h:h}"
quarter_python="/Users/jaimin/Downloads/JAIMIN PYTHON/quantora/backend/.venv/bin/python"
[[ -x "$quarter_python" && -f "$quarter_root/backend/app/services/nifty_quarter_pulse.py" ]] || exit 0
[[ "$(docker inspect --format='{{.State.Health.Status}}' jovado_postgres 2>/dev/null || true)" == healthy ]] || exit 0
cd /tmp
PGCONNECT_TIMEOUT=3 PYTHONPATH="$quarter_root/backend" "$quarter_python" -m app.services.scheduled_worker nifty-15m --send
