#!/bin/zsh
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin"
hourly_root="${0:A:h:h}"
hourly_python="/Users/jaimin/Downloads/JAIMIN PYTHON/quantora/backend/.venv/bin/python"
[[ -x "$hourly_python" && -f "$hourly_root/backend/app/services/hourly_pulse.py" ]] || exit 0
[[ "$(docker inspect --format='{{.State.Health.Status}}' jovado_postgres 2>/dev/null || true)" == healthy ]] || exit 0
cd /tmp
PGCONNECT_TIMEOUT=3 PYTHONPATH="$hourly_root/backend" "$hourly_python" -m app.services.scheduled_worker hourly-pulse --send
