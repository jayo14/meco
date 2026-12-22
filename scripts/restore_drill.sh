#!/bin/sh
# Prove the newest backup (or the one given) restores: load it into a scratch database, count, drop.
set -eu

dir=${BACKUP_DIR:-backups}
file=${1:-$(ls -1 "$dir"/miko_*.sql.gz | tail -1)}
drill=miko_restore_drill

dropdb --if-exists "$drill"
createdb "$drill"
trap 'dropdb --if-exists "$drill"' EXIT

# A newer pg_dump than the server writes one setting the server does not know.
gzip -dc "$file" | sed '/^SET transaction_timeout = /d' | psql --quiet --set ON_ERROR_STOP=1 --dbname "$drill" >/dev/null

echo "restored $file"
psql --dbname "$drill" --set ON_ERROR_STOP=1 --tuples-only --no-align --field-separator=': ' <<'SQL'
SELECT 'schema version', version_num FROM alembic_version;
SELECT 'positions', count(*) FROM paper_positions;
SELECT 'calls recorded for learning', count(*) FROM learning_samples;
SELECT 'audit entries', count(*) FROM audit_log;
SQL
echo "RESTORE DRILL PASSED"
