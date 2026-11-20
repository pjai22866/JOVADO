#!/bin/zsh
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin"
# A periodic LaunchAgent is independent of the Mac's local timezone.
# Avoid starting Python between capture/report windows.
read ist_hour ist_minute <<< "$(TZ=Asia/Kolkata date '+%H %M')"
minute_of_day=$(( 10#$ist_hour * 60 + 10#$ist_minute ))
if (( minute_of_day != 555 && minute_of_day != 570 )); then
  (( minute_of_day >= 615 && minute_of_day <= 929 )) || exit 0
  offset=$(( (minute_of_day - 615) % 60 ))
  (( offset == 0 || (offset >= 3 && offset < 15) )) || exit 0
fi
hourly_root="${0:A:h:h}"
hourly_python="/Users/jaimin/Downloads/JAIMIN PYTHON/quantora/backend/.venv/bin/python"
[[ -x "$hourly_python" && -f "$hourly_root/backend/app/services/hourly_pulse.py" ]] || exit 0
[[ "$(docker inspect --format='{{.State.Health.Status}}' jovado_postgres 2>/dev/null || true)" == healthy ]] || exit 0
cd /tmp
PGCONNECT_TIMEOUT=3 PYTHONPATH="$hourly_root/backend" "$hourly_python" -m app.services.scheduled_worker hourly-pulse --send
