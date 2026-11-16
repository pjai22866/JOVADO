#!/bin/zsh
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin"
map_root="${0:A:h:h}"
map_python="/Users/jaimin/Downloads/JAIMIN PYTHON/quantora/backend/.venv/bin/python"
[[ -x "$map_python" && -f "$map_root/backend/app/services/home_market_map.py" ]] || exit 0
[[ "$(docker inspect --format='{{.State.Health.Status}}' jovado_postgres 2>/dev/null || true)" == healthy ]] || exit 0
cd /tmp
PGCONNECT_TIMEOUT=3 PYTHONPATH="$map_root/backend" "$map_python" -m app.services.scheduled_worker home-market-map --send
