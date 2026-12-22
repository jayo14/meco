#!/bin/sh
# Back up the database now, or every day with `backup.sh daily`.
# Connection comes from the usual PG* variables.
set -eu
umask 077  # backups hold saved (encrypted) keys and your whole trading record

dir=${BACKUP_DIR:-backups}
keep_days=${KEEP_DAYS:-14}

backup() {
    mkdir -p "$dir"
    file="$dir/miko_$(date -u +%Y%m%d_%H%M%S).sql"
    pg_dump --no-owner --no-privileges --file="$file" && gzip "$file" || { rm -f "$file"; return 1; }
    # Old copies go only after a new one has been written.
    find "$dir" -name 'miko_*.sql.gz' -mtime +"$keep_days" -delete
    echo "backup written: $file.gz"
}

if [ "${1:-}" != daily ]; then
    backup
    exit
fi
while true; do
    backup || echo "BACKUP FAILED" >&2
    sleep 86400
done
