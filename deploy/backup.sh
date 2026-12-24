#!/bin/sh
# Dump the database, prove the dump can be restored, then drop old copies.
set -eu
umask 077

DIR=/backups
KEEP_DAYS=${BACKUP_KEEP_DAYS:-14}
CHECK_DB=${PGDATABASE}_backup_check
FILE=$DIR/$PGDATABASE-$(date +%Y-%m-%d_%H-%M-%S).dump

cleanup() {
    rm -f "$FILE.tmp"
    dropdb --if-exists "$CHECK_DB"
}
trap cleanup EXIT

pg_dump --format=custom --file="$FILE.tmp"

dropdb --if-exists "$CHECK_DB"
createdb "$CHECK_DB"
pg_restore --exit-on-error --no-owner --dbname="$CHECK_DB" "$FILE.tmp"
psql --dbname="$CHECK_DB" --quiet --tuples-only --set=ON_ERROR_STOP=1 \
    --command="SELECT count(*) FROM users_user" >/dev/null

mv "$FILE.tmp" "$FILE"
find "$DIR" -name "$PGDATABASE-*.dump" -mtime "+$KEEP_DAYS" -delete
echo "Backup is ready: $FILE"
