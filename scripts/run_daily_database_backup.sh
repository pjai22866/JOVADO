#!/bin/zsh
# Create a recoverable PostgreSQL backup only after a fully verified JOVADO
# daily refresh. The database stays the canonical store; dumps are recovery
# evidence kept separately from application code.
set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin"

postgres_container="jovado_postgres"
jovado_backup_dir="${JOVADO_BACKUP_DIR:-$HOME/Library/Application Support/JOVADO/backups}"
backup_log="/tmp/jovado-database-backup.log"

mkdir -p "$jovado_backup_dir"

if ! docker ps --format '{{.Names}}' | grep -qx "$postgres_container"; then
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') backup skipped: PostgreSQL is not running" >> "$backup_log"
  exit 0
fi

latest_status=$(docker exec "$postgres_container" psql -U jovado -d jovado -tAc \
  "SELECT status FROM india.market_refresh_runs WHERE pipeline_key='daily_market_refresh' ORDER BY started_at DESC LIMIT 1" 2>/dev/null || true)
if [[ "$latest_status" != "COMPLETED" ]]; then
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') backup skipped: latest daily refresh is ${latest_status:-unavailable}" >> "$backup_log"
  exit 0
fi

stamp=$(date '+%Y-%m-%d-%H%M%S')
final_file="$jovado_backup_dir/jovado-$stamp.dump"
temporary_file="$final_file.tmp"

if ! docker exec "$postgres_container" pg_dump -U jovado -d jovado --format=custom --no-owner --no-privileges > "$temporary_file"; then
  rm -f "$temporary_file"
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') backup failed: pg_dump did not complete" >> "$backup_log"
  exit 1
fi
if [[ ! -s "$temporary_file" ]]; then
  rm -f "$temporary_file"
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') backup failed: empty dump" >> "$backup_log"
  exit 1
fi

# Validate the archive directory before promoting it. This is NOT a full
# restore test; scripts/verify_database_restore.sh performs that separately.
if ! docker exec -i "$postgres_container" pg_restore --list < "$temporary_file" >/dev/null; then
  rm -f "$temporary_file"
  print -r -- "$(date '+%Y-%m-%d %H:%M:%S') backup failed: invalid PostgreSQL archive" >> "$backup_log"
  exit 1
fi

mv "$temporary_file" "$final_file"
ln -sfn "${final_file:t}" "$jovado_backup_dir/last-known-good.dump"

# Keep the newest seven automatic recovery points. The symlink above points
# to the newest one and does not duplicate its storage.
old_files=("$jovado_backup_dir"/jovado-*.dump(N.om[8,-1]))
if (( ${#old_files[@]} )); then
  rm -f -- "${old_files[@]}"
fi

print -r -- "$(date '+%Y-%m-%d %H:%M:%S') backup complete: ${final_file:t}" >> "$backup_log"
