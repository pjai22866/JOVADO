#!/bin/zsh
# One short, local Telegram command pass.  This deliberately does not start
# Docker or the web server: when JOVADO is stopped it exits quietly, keeping
# the background footprint close to zero.
set -euo pipefail

runtime_scripts_dir="${0:A:h}"
runtime_root="${runtime_scripts_dir:h}"
runtime_backend="${runtime_root}/backend"
python_bin="/Users/jaimin/Downloads/JAIMIN PYTHON/quantora/backend/.venv/bin/python"
poll_script="${runtime_scripts_dir}/poll_telegram_commands.py"
poll_log="/tmp/jovado-telegram-commands.log"
lock_dir="/tmp/jovado-telegram-commands.lock"

if ! mkdir "$lock_dir" 2>/dev/null; then
  exit 0
fi
trap 'rmdir "$lock_dir" 2>/dev/null || true' EXIT

if [[ ! -x "$python_bin" || ! -f "$poll_script" || ! -f "$runtime_backend/app/main.py" ]]; then
  exit 0
fi

# The command service needs the existing local database.  Do not wake Docker
# solely for a Telegram check; the next normal JOVADO launch resumes polling.
if ! "$python_bin" -c 'import psycopg; psycopg.connect("postgresql://jovado:jovado_dev@127.0.0.1:5440/jovado", connect_timeout=2).close()' >/dev/null 2>&1; then
  exit 0
fi

cd /tmp
PYTHONPATH="$runtime_backend" "$python_bin" "$poll_script" >> "$poll_log" 2>&1
