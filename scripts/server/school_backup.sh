#!/usr/bin/env bash
# Backup of ONE school_vist site: its database and uploaded files, copied to its own ENCRYPTED folder on the backup
# account (the same Backblaze account as vist_lms, folder <bucket>/school-<name>, set up by school_site.sh backups-setup).
# Runs ON THE VPS, as root, from school_site.sh (nightly at 3:15 AM Pakistan time, restore test at 4:00 AM on the 1st,
# and when the owner console asks). Never prints a password or key.
#
#   bash scripts/server/school_backup.sh <name> run       make a backup now and copy it to the backup account
#   bash scripts/server/school_backup.sh <name> verify    download the newest copy and restore it into a throw-away database
#   bash scripts/server/school_backup.sh <name> list      show what is in the school's backup folder
#
# Keeps (owner's choice, December 2026: as vist_lms):
#   database        the last 3 copies on the server (backups/nightly), 14 daily + 8 weekly (Sunday) copies on the account
#   uploaded files  one up-to-date copy (files/current); each night only new or changed files go up; a file changed or
#                   deleted here is kept for 30 days in files/changed/<date>/
# Every result is written to the school's backup_runs table, so the owner console shows it (and a failure as a problem).
# Never touches vist_lms: its sites, databases, rclone entries and backups are only ever read, never changed.
set -uo pipefail

NAME="${1:-}"; ACTION="${2:-run}"
CODE_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
SITES_DIR="${SV_SITES_DIR:-/opt/school-sites}"
DIR="$SITES_DIR/$NAME"
RCLONE_DIR="${SV_RCLONE_DIR:-/root/.config/rclone}"
RCLONE_IMAGE="rclone/rclone:1.68"
PG_IMAGE="postgres:18-alpine"
LOCAL_DIR="$DIR/backups/nightly"
LOG="$DIR/backups/backup.log"
KEEP_LOCAL=3
KEEP_DAILY_DAYS=15
KEEP_WEEKLY_DAYS=57
KEEP_CHANGED_DAYS=31

grep -Eq '^[a-z][a-z0-9]{1,19}$' <<<"$NAME" || { echo "Use: school_backup.sh <site short name> run|verify|list"; exit 2; }
[ -f "$DIR/.ready" ] || { echo "There is no school site '$NAME' here."; exit 1; }
mkdir -p "$LOCAL_DIR"; chmod 700 "$DIR/backups" 2>/dev/null || true
if [ -f "$LOG" ] && [ "$(stat -c %s "$LOG" 2>/dev/null || echo 0)" -gt 5000000 ]; then tail -n 5000 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"; fi
exec > >(tee -a "$LOG") 2>&1

say() { printf '%s  %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"; }
val() { grep -E "^$1=" "$2" 2>/dev/null | tail -1 | cut -d= -f2-; }
compose() { docker compose -p "school-$NAME" -f "$CODE_DIR/deploy/school-compose.yml" --env-file "$DIR/compose.env" "$@"; }
psql_run() { compose exec -T db psql -U school -d school -v ON_ERROR_STOP=1 -qtA; }
# The backup account is reached through rclone in a container; SV_RCLONE_MOUNT adds one more folder (the rehearsal's
# stand-in for Backblaze, a plain folder).
rclone() {
  local extra=(); [ -n "${SV_RCLONE_MOUNT:-}" ] && extra=(-v "$SV_RCLONE_MOUNT:$SV_RCLONE_MOUNT")
  docker run --rm -v "$RCLONE_DIR:/config/rclone" -v "$DIR/backups:/backups" -v "$DIR/var/storage:/storage:ro" "${extra[@]}" "$RCLONE_IMAGE" "$@" < /dev/null
}

REMOTE="$(val BACKUP_REMOTE "$DIR/.env")"
KIND="${BACKUP_KIND:-NIGHTLY}"; STARTED="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

# run_row true|false "detail" [db file]: one row in backup_runs for the owner console. Never fails the script.
run_row() {
  local ok="$1" detail="${2:-}" dbfile="${3:-}" dbb="" fb="" listing
  [ -n "$dbfile" ] && [ -f "$dbfile" ] && dbb="$(stat -c %s "$dbfile" 2>/dev/null)"
  [ -d "$DIR/var/storage" ] && fb="$(du -sb "$DIR/var/storage" 2>/dev/null | cut -f1)"
  listing="$(mktemp)"
  [ "$ok" = true ] && [ -n "$REMOTE" ] && { rclone lsjson -R --files-only "$REMOTE" > "$listing" 2>/dev/null || : > "$listing"; }
  OK="$ok" DETAIL="$detail" DBB="$dbb" FB="$fb" LISTING_FILE="$listing" KIND="$KIND" STARTED="$STARTED" python3 - <<'PY' | psql_run >/dev/null 2>&1 || say "(could not record this run for the owner console)"
import json, os
def q(v):
    return "NULL" if v in (None, "") else "$v$" + str(v).replace("$v$", "") + "$v$"
copies, total, count = [], None, None
try:
    text = open(os.environ["LISTING_FILE"], encoding="utf-8").read()
    items = json.loads(text) if text.strip() else None
except (OSError, ValueError):
    items = None
if items is not None:
    total, count = sum(i.get("Size", 0) for i in items), len(items)
    for i in items:
        path = i.get("Path", "")
        folder = path.split("/", 1)[0]
        if folder in ("daily", "weekly") and path.endswith(".dump"):
            copies.append({"folder": folder, "name": path.split("/")[-1], "bytes": i.get("Size"), "at": i.get("ModTime")})
    copies.sort(key=lambda c: c["at"] or "", reverse=True)
print("INSERT INTO backup_runs (id, kind, ok, started_at, finished_at, detail, db_bytes, files_bytes, remote_bytes, remote_objects, copies) "
      "VALUES (gen_random_uuid(), %s, %s, %s, now(), %s, %s, %s, %s, %s, %s);" % (
      q(os.environ["KIND"]), os.environ["OK"], q(os.environ["STARTED"]), q(os.environ["DETAIL"][:480]),
      os.environ["DBB"] or "NULL", os.environ["FB"] or "NULL", "NULL" if total is None else total, "NULL" if count is None else count,
      q(json.dumps(copies[:60])) + "::jsonb" if items is not None else "NULL"))
PY
  rm -f "$listing"
}
fail() { say "FAILED ($NAME): $*"; run_row false "$*"; exit 1; }

check_remote() {
  [ -n "$REMOTE" ] || fail "backups are not set up for this school yet (run: school_site.sh backups-setup $NAME)"
  [ -s "$RCLONE_DIR/rclone.conf" ] || fail "the server's backup connection is missing ($RCLONE_DIR/rclone.conf)"
  rclone mkdir "$REMOTE" >/dev/null 2>&1 || true
  rclone lsd "$REMOTE" >/dev/null 2>&1 || fail "cannot reach the backup folder '$REMOTE' (the backup account's key expired, or the folder's settings are missing)"
}

run_backup() {
  local stamp db
  stamp="$(date +%Y%m%d-%H%M)"; db="school-db-$stamp.dump"
  say "Backup of $NAME started"
  check_remote
  rm -f "$LOCAL_DIR"/*.part
  # Written as .part and renamed only once complete and readable, so a half-written copy never counts as the newest.
  compose exec -T db pg_dump -U school -d school --format=custom --no-owner < /dev/null > "$LOCAL_DIR/$db.part" 2>/dev/null \
    || { rm -f "$LOCAL_DIR/$db.part"; fail "the database copy could not be made (pg_dump)"; }
  docker run --rm -i "$PG_IMAGE" pg_restore --list < "$LOCAL_DIR/$db.part" >/dev/null 2>&1 \
    || { rm -f "$LOCAL_DIR/$db.part"; fail "the database copy is damaged (pg_restore cannot read it)"; }
  mv "$LOCAL_DIR/$db.part" "$LOCAL_DIR/$db" || fail "could not save the database copy"
  chmod 600 "$LOCAL_DIR"/* 2>/dev/null || true

  rclone copy "/backups/nightly/$db" "${REMOTE}daily/" || fail "upload of the database copy failed"
  # Sunday, or any day with no weekly copy from the last 7 days (a missed Sunday leaves no two-week gap)
  if [ "$(TZ=Asia/Karachi date +%u)" = 7 ] || [ -z "$(rclone lsf --files-only --max-age 7d "${REMOTE}weekly/" 2>/dev/null)" ]; then
    rclone copy "/backups/nightly/$db" "${REMOTE}weekly/" || fail "upload of the weekly copy failed"
  fi

  local files_note=""
  if [ -d "$DIR/var/storage" ]; then
    # --max-delete: a suddenly (nearly) empty files folder here (a bad disk, a mistake) must not empty the backup too
    local maxdel; maxdel="$(val BACKUP_MAX_DELETE "$DIR/.env")"; maxdel="${maxdel:-2000}"
    rclone sync /storage "${REMOTE}files/current" --backup-dir "${REMOTE}files/changed/$stamp" --transfers 4 --checkers 8 --max-delete "$maxdel" \
      || fail "upload of the uploaded files failed (or more than $maxdel files would be deleted from the backup: check var/storage)"
    files_note=" + files ($(du -sh "$DIR/var/storage" 2>/dev/null | cut -f1))"
  fi

  rclone delete --min-age "${KEEP_DAILY_DAYS}d" "${REMOTE}daily/" >/dev/null 2>&1 || say "(could not tidy old daily copies)"
  rclone delete --min-age "${KEEP_WEEKLY_DAYS}d" "${REMOTE}weekly/" >/dev/null 2>&1 || say "(could not tidy old weekly copies)"
  rclone delete --min-age "${KEEP_CHANGED_DAYS}d" "${REMOTE}files/changed/" >/dev/null 2>&1 || true
  rclone rmdirs --leave-root "${REMOTE}files/changed/" >/dev/null 2>&1 || true
  ls -1t "$LOCAL_DIR"/school-db-*.dump 2>/dev/null | tail -n +$((KEEP_LOCAL + 1)) | xargs -r rm -f

  local size; size="$(du -h "$LOCAL_DIR/$db" | cut -f1)"
  say "Backup OK ($NAME): database $size$files_note"
  run_row true "database $size$files_note" "$LOCAL_DIR/$db"
}

# restore_test <file in backups/verify>: prints "N people, schema <revision>" or why it failed.
restore_test() {
  local box="school-restore-test-$NAME-$$" out rc
  docker run -d --rm --name "$box" --network none -e POSTGRES_PASSWORD=restore-test -v "$DIR/backups/verify:/in:ro" "$PG_IMAGE" >/dev/null 2>&1 \
    || { echo "could not start a test database"; return 1; }
  for _ in $(seq 1 90); do docker exec "$box" pg_isready -q -h 127.0.0.1 -U postgres 2>/dev/null && break; sleep 2; done
  if ! out="$(docker exec "$box" pg_restore --no-owner --no-privileges --exit-on-error -h 127.0.0.1 -U postgres -d postgres "/in/$1" 2>&1)"; then
    docker rm -f "$box" >/dev/null 2>&1; echo "$out" | tail -2 | tr '\n' ' ' | cut -c1-300; return 1
  fi
  out="$(docker exec "$box" psql -h 127.0.0.1 -U postgres -d postgres -qtA -v ON_ERROR_STOP=1 \
        -c "SELECT (SELECT count(*) FROM users) || ' people, schema ' || (SELECT version_num FROM alembic_version LIMIT 1)" 2>&1)"; rc=$?
  docker rm -f "$box" >/dev/null 2>&1
  [ $rc -eq 0 ] || { echo "restored, but the data cannot be read: ${out:0:200}"; return 1; }
  echo "$out"
}

verify() {
  KIND=VERIFY
  say "Restore test of $NAME started"
  check_remote
  local newest restored files=""
  newest="$(rclone lsf --files-only --include 'school-db-*.dump' "${REMOTE}daily/" 2>/dev/null | sort | tail -1)"
  [ -n "$newest" ] || fail "no database copy found in the backup folder"
  mkdir -p "$DIR/backups/verify"
  rclone copy "${REMOTE}daily/$newest" /backups/verify/ || fail "download of $newest failed"
  restored="$(restore_test "$newest")" || { rm -f "$DIR/backups/verify/$newest"; fail "$newest could not be restored into an empty database: $restored"; }
  rm -f "$DIR/backups/verify/$newest"
  if [ -d "$DIR/var/storage" ]; then
    rclone check /storage "${REMOTE}files/current" --one-way --size-only >/dev/null 2>&1 \
      && files=" Uploaded files: the backup matches the server." \
      || files=" Uploaded files: the backup is behind the server (files added since the last backup are normal)."
  fi
  say "Restore test OK ($NAME): $newest restored into an empty database ($restored).$files"
  run_row true "$newest restored fine: $restored.$files"
}

case "$ACTION" in
  run)    exec 9>"$DIR/backups/.backup.lock"; flock -n 9 || { say "Another backup of $NAME is still running; skipped."; exit 0; }; run_backup ;;
  verify) exec 9>"$DIR/backups/.backup.lock"; flock -w 1800 9 || fail "a backup was still running after 30 minutes"; verify ;;
  list)   check_remote; rclone lsl "$REMOTE" ;;
  *)      echo "Use: school_backup.sh <name> run|verify|list"; exit 2 ;;
esac
