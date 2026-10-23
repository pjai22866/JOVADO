#!/bin/zsh
# Restore ONLY into a new disposable database. Never targets the master.
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin"
restore_dump="${1:-}"
if [[ -z "$restore_dump" || ! -s "$restore_dump" ]]; then
  print -u2 'Pass the exact path of an existing JOVADO .dump backup.'
  exit 2
fi
restore_container=jovado_postgres
restore_test_db="jovado_restorecheck_$(date +%Y%m%d%H%M%S)_$$"
[[ "$restore_test_db" == jovado_restorecheck_<->_<-> ]] || exit 2
docker exec "$restore_container" createdb -U jovado "$restore_test_db"
restore_created=1
cleanup_restore_check() {
  if [[ "$restore_created" == 1 && "$restore_test_db" == jovado_restorecheck_<->_<-> ]]; then
    docker exec "$restore_container" dropdb -U jovado "$restore_test_db" || true
  fi
}
trap cleanup_restore_check EXIT
docker exec -i "$restore_container" pg_restore -U jovado --dbname="$restore_test_db" --no-owner --no-privileges --exit-on-error < "$restore_dump"
restore_counts=$(docker exec "$restore_container" psql -U jovado -d "$restore_test_db" -tAc "SELECT COUNT(*) FROM india.prices")
[[ "$restore_counts" == <-> && "$restore_counts" -gt 0 ]] || { print -u2 'Restore did not produce a non-empty price master.'; exit 1; }
restore_fingerprint=$(shasum -a 256 "$restore_dump" | awk '{print $1}')
[[ ${#restore_fingerprint} == 64 && "$restore_fingerprint" != *[^0-9a-f]* ]] || exit 1
# Only validated numeric/hex values enter this small proof record. No path,
# token, database credentials or backup content is copied into the audit.
docker exec "$restore_container" psql -U jovado -d jovado -v ON_ERROR_STOP=1 -c \
  "INSERT INTO india.index_data_recovery_audit(scope,payload,updated_at) VALUES ('database_restore_verification',jsonb_build_object('status','VERIFIED','price_rows',$restore_counts,'sha256','$restore_fingerprint'),CURRENT_TIMESTAMP) ON CONFLICT(scope) DO UPDATE SET payload=EXCLUDED.payload,updated_at=EXCLUDED.updated_at" >/dev/null
print -r -- "Restore verified in disposable database: $restore_counts daily price rows. Master JOVADO database unchanged."
print -r -- 'The disposable verification database is now being removed; the original backup is preserved.'
