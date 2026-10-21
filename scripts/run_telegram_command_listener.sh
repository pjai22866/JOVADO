#!/bin/zsh
# Low-CPU Telegram long-poll listener. It runs only while JOVADO is open and
# waits on Telegram instead of repeatedly waking the market-data stack.
set -euo pipefail

runtime_scripts_dir="${0:A:h}"
runtime_root="${runtime_scripts_dir:h}"
runtime_backend="${runtime_root}/backend"
python_bin="/Users/jaimin/Downloads/JAIMIN PYTHON/quantora/backend/.venv/bin/python"
poll_script="${runtime_scripts_dir}/poll_telegram_commands.py"
poll_log="/tmp/jovado-telegram-commands.log"

if [[ ! -x "$python_bin" || ! -f "$poll_script" || ! -f "$runtime_backend/app/main.py" ]]; then
  exit 0
fi

# Never launch Docker for Telegram. If JOVADO's local data store is stopped,
# exit quietly; the normal desktop launch starts this listener again.
if ! "$python_bin" -c 'import psycopg; psycopg.connect("postgresql://jovado:jovado_dev@127.0.0.1:5440/jovado", connect_timeout=2).close()' >/dev/null 2>&1; then
  exit 0
fi

cd /tmp
# Register the truthful command list once per listener start. This keeps the
# Telegram slash menu in sync after a JOVADO upgrade without sending command
# configuration requests during every 25-second long poll.
PYTHONPATH="$runtime_backend" "$python_bin" "$poll_script" --configure-menu >> "$poll_log" 2>&1 || true
while true; do
  if ! "$python_bin" -c 'import psycopg; psycopg.connect("postgresql://jovado:jovado_dev@127.0.0.1:5440/jovado", connect_timeout=2).close()' >/dev/null 2>&1; then
    # If the local database was stopped outside JOVADO, stay quiet instead of
    # repeatedly restarting Python. STOP_JOVADO unloads this listener first.
    sleep 30
    continue
  fi
  if PYTHONPATH="$runtime_backend" "$python_bin" "$poll_script" --wait-seconds 25 >> "$poll_log" 2>&1; then
    sleep 1
  else
    sleep 15
  fi
done
