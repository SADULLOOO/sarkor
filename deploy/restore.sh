#!/bin/sh
# Replace the database with a backup: restore.sh sarkor-2026-12-25_02-00-00.dump
set -eu

FILE=/backups/${1:?Give the backup file name}
[ -f "$FILE" ] || { echo "No such file: $FILE" >&2; exit 1; }

pg_restore --clean --if-exists --no-owner --single-transaction --dbname="$PGDATABASE" "$FILE"
echo "Restored from $FILE"
