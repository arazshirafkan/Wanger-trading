#!/bin/sh
# Backup, verification and restore. Needs pg_dump/pg_restore/psql of the server's version or newer.
#   DATABASE_URL=postgresql://... UPLOAD_DIR=var/uploads BACKUP_DIR=backups sh scripts/ops.sh <command>
#     backup            write <time>.dump, <time>.uploads.tar.gz, <time>.counts and <time>.sha256
#     verify  <prefix>  check the checksums, restore into a temporary database and compare row counts
#     restore <prefix>  restore into DATABASE_URL, which must be empty; it never overwrites data
# Backups hold personal data in plain form: store them encrypted and off this machine.
set -eu
umask 077
: "${DATABASE_URL:?set DATABASE_URL (postgresql://...)}"
BACKUP_DIR=${BACKUP_DIR:-backups}
UPLOAD_DIR=${UPLOAD_DIR:-var/uploads}
fail() { echo "error: $*" >&2; exit 1; }
sql() { psql "$1" -X -q -v ON_ERROR_STOP=1 -At -c "$2"; }

# Exact rows per table, plus the sums, hashes and triggers that must survive a restore.
# $2 is an optional exported snapshot, so a backup and its counts describe the same instant.
counts() {
  tables=$(sql "$1" "SELECT string_agg(format('SELECT %L, count(*) FROM %I;', tablename, tablename), ' ' ORDER BY tablename) FROM pg_tables WHERE schemaname='public'")
  psql "$1" -X -q -At -v ON_ERROR_STOP=1 <<SQL
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
${2:+SET TRANSACTION SNAPSHOT '$2';}
$tables
SELECT 'ledger_sum', coalesce(sum(amount),0) FROM ledger_entries;
SELECT 'snapshot_hashes', coalesce(md5(string_agg(content_hash, ',' ORDER BY id)),'') FROM decision_snapshots;
SELECT 'triggers', count(*) FROM pg_trigger WHERE NOT tgisinternal;
COMMIT;
SQL
}

check_files() {
  p=$1
  for f in dump uploads.tar.gz counts sha256; do [ -f "$p.$f" ] || fail "missing $p.$f"; done
  (cd "$(dirname "$p")" && sha256sum -c "$(basename "$p").sha256") >&2 || fail "checksum mismatch"
}

case ${1:-} in
backup)
  mkdir -p "$BACKUP_DIR" "$UPLOAD_DIR"
  name=$(date -u +%Y%m%dT%H%M%SZ)
  p=$BACKUP_DIR/$name
  [ ! -e "$p.dump" ] || fail "$p.dump exists"
  # The dump and the counts read one snapshot, so writes during the backup cannot make them differ.
  fifo=$(mktemp -d)
  mkfifo "$fifo/in"
  psql "$DATABASE_URL" -X -q -At -v ON_ERROR_STOP=1 < "$fifo/in" > "$fifo/out" &
  holder=$!
  exec 3> "$fifo/in"
  trap 'exec 3>&-; kill $holder 2>/dev/null || true; rm -rf "$fifo"' EXIT
  echo "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; SELECT pg_export_snapshot();" >&3
  i=0
  until [ -s "$fifo/out" ]; do i=$((i + 1)); [ $i -le 100 ] || fail "no snapshot"; sleep 0.1; done
  snapshot=$(cat "$fifo/out")
  pg_dump "$DATABASE_URL" -Fc --no-owner --no-privileges --snapshot="$snapshot" -f "$p.dump"
  counts "$DATABASE_URL" "$snapshot" > "$p.counts"
  # Uploaded files are only added or removed whole, and are copied after the rows that name them.
  tar -C "$UPLOAD_DIR" -czf "$p.uploads.tar.gz" .
  (cd "$BACKUP_DIR" && sha256sum "$name.dump" "$name.uploads.tar.gz" "$name.counts" > "$name.sha256")
  echo "$p"
  ;;
verify)
  p=${2:?give the backup prefix}
  check_files "$p"
  tmp=wanger_verify_$$
  base=${DATABASE_URL%/*}
  sql "$DATABASE_URL" "CREATE DATABASE $tmp"
  trap 'sql "$DATABASE_URL" "DROP DATABASE $tmp"' EXIT
  pg_restore --no-owner --no-privileges --exit-on-error -d "$base/$tmp" "$p.dump"
  counts "$base/$tmp" | diff "$p.counts" - || fail "the restored data differs from the backup"
  tar -tzf "$p.uploads.tar.gz" > /dev/null
  echo "verified: $(wc -l < "$p.counts") checks match"
  ;;
restore)
  p=${2:?give the backup prefix}
  check_files "$p"
  [ "$(sql "$DATABASE_URL" "SELECT count(*) FROM pg_tables WHERE schemaname='public'")" = 0 ] ||
    fail "the target database is not empty; restore into a new one"
  mkdir -p "$UPLOAD_DIR"
  [ -z "$(ls -A "$UPLOAD_DIR")" ] || fail "$UPLOAD_DIR is not empty"
  pg_restore --no-owner --no-privileges --exit-on-error --single-transaction -d "$DATABASE_URL" "$p.dump"
  tar -C "$UPLOAD_DIR" -xzf "$p.uploads.tar.gz"
  counts "$DATABASE_URL" | diff "$p.counts" - || fail "the restored data differs from the backup"
  echo "restored and checked"
  ;;
*) sed -n '2,8p' "$0"; exit 2 ;;
esac
