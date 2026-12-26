#!/usr/bin/env bash
# Runs ON THE VPS (from GitHub Actions, after the code is copied to /opt/school-vist). Puts up or updates one
# school_vist site, completely apart from vist_lms:
#
#   bash scripts/server/school_site.sh deploy <name> <domain> "<School name>" [--demo]
#       <domain> may be "<label>.auto" for a free address <label>.<server-ip>.sslip.io
#       the first administrator's password comes from SV_ADMIN_PASSWORD (first time only)
#
#   first time   checks memory and picks a free port, makes /opt/school-sites/<name>/ with new random secrets, its own
#                PostgreSQL + Redis containers, tables, the first administrator (password from SV_ADMIN_PASSWORD),
#                sample data when --demo, an nginx site "school-<name>" and an HTTPS certificate (certbot)
#   every time   builds the image school-vist:<commit>, backs the database up, runs the migrations, restarts, checks
#                /health/ready; if the new version is not healthy the previous image and database come back by themselves
#   once (4.0)   a DEMO site still holding school_vist 3 tables is rebuilt empty for school_vist 4: its old database and
#                files are MOVED aside (pgdata-v3-<time>, storage-v3-<time>), never deleted, and come back if the new
#                version does not start. A site that is not a demo is never rebuilt: the deploy stops instead.
#
#   bash scripts/server/school_site.sh console-link <name>    the address and key for the owner console (asks before a restart)
#   bash scripts/server/school_site.sh seed-sample <name>     the sample school on a demo site (adds what is missing)
#   bash scripts/server/school_site.sh reset-2fa <name> <username>
#
# Never touches: /opt/vist-lms, /opt/lms-*, vist_lms's containers, images, database, nginx sites or scheduled jobs.
# Never prints a password or key.
set -uo pipefail

CODE_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
SITES_DIR="${SV_SITES_DIR:-/opt/school-sites}"
FIRST_PORT=8300
NEED_MB=600                       # app (2 web workers) + PostgreSQL + Redis
GEN=4                             # school_vist 4 (rebuilt from scratch, December 2026): its own tables from migration 0001
SUDO=""; [ "$(id -u)" = "0" ] || SUDO="sudo -n"

say()  { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
ok()   { printf '\033[1;32mOK\033[0m  %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m  %s\n' "$*"; }
die()  { printf '\n\033[1;31mSTOPPED: %s\033[0m\n' "$*" >&2; exit 1; }
rnd()  { openssl rand -base64 48 | tr -d '/+=\n' | cut -c1-"$1"; }
val()  { grep -E "^$1=" "$2" 2>/dev/null | tail -1 | cut -d= -f2-; }

# reset-2fa <name> <username>: the owner resets someone's two-step sign-in (a lost phone). Changes nothing else.
if [ "${1:-}" = reset-2fa ]; then
  NAME="${2:-}"; WHO="${3:-}"
  grep -Eq '^[a-z][a-z0-9]{1,19}$' <<<"$NAME" || die "Use: school_site.sh reset-2fa <site short name> <username>"
  grep -Eq '^[A-Za-z0-9+ -]{1,40}$' <<<"$WHO" || die "Give the person's username, e.g. admin."
  DIR="$SITES_DIR/$NAME"; [ -f "$DIR/.ready" ] || die "There is no site '$NAME' here."
  docker compose -p "school-$NAME" -f "$CODE_DIR/deploy/school-compose.yml" --env-file "$DIR/compose.env" exec -T app \
    python scripts/reset_two_factor.py --username "$WHO"
  exit $?
fi
# console-link <name>: the internal address and key to paste into the owner console (Institutes -> Add with a key).
# Makes the key the first time (it goes in the site's .env) and then restarts the school's app once, after asking,
# so it reads the key: about 10 seconds in which the school's pages do not open. Afterwards it only prints the same key.
if [ "${1:-}" = console-link ]; then
  NAME="${2:-}"
  grep -Eq '^[a-z][a-z0-9]{1,19}$' <<<"$NAME" || die "Use: school_site.sh console-link <site short name>"
  DIR="$SITES_DIR/$NAME"; [ -f "$DIR/.ready" ] || die "There is no site '$NAME' here."
  PORT="$(val SV_PORT "$DIR/compose.env")"
  KEY="$(val CONSOLE_TOKEN "$DIR/.env")"
  if [ "${#KEY}" -lt 32 ]; then
    if [ -t 0 ]; then
      printf 'This makes a console key for %s and restarts its app (about 10 seconds offline). Type yes to go on: ' "$NAME"
      read -r answer; [ "$answer" = yes ] || die "Nothing was changed."
    elif [ "${3:-}" != "--yes" ]; then die "Run it in a terminal (it asks first), or add --yes. Nothing was changed."; fi
    KEY="$(rnd 48)"
    sed -i '/^CONSOLE_TOKEN=/d' "$DIR/.env" && echo "CONSOLE_TOKEN=$KEY" >> "$DIR/.env" && chmod 600 "$DIR/.env"
    docker compose -p "school-$NAME" -f "$CODE_DIR/deploy/school-compose.yml" --env-file "$DIR/compose.env" up -d --no-build app >/dev/null 2>&1 \
      || die "Could not restart the app; the key is saved, run this again."
    for _ in $(seq 1 45); do curl -fsS "http://127.0.0.1:$PORT/health/ready" >/dev/null 2>&1 && break; sleep 2; done
    curl -fsS "http://127.0.0.1:$PORT/health/ready" >/dev/null 2>&1 || die "The app did not come back healthy. Check: docker logs school-$NAME-app-1"
    ok "key made, app restarted and healthy"
  fi
  curl -fsS -H "X-Console-Token: $KEY" "http://127.0.0.1:$PORT/internal/console/status" >/dev/null 2>&1 \
    && ok "the school answers with this key" || warn "The school did not answer with this key yet (is it on version 4.3 or newer?)."
  printf '\nIn the owner console: Institutes -> Add with a key\n  Address:  http://127.0.0.1:%s\n  Key:      %s\n\nThe key is like a password: paste it only into the console, never into a chat or email.\n' "$PORT" "$KEY"
  exit 0
fi

# seed-sample <name>: loads the sample school (AMS School, 2 campuses, 15 classes...) on a DEMO site. Adds only what is
# missing; never removes anything. Refused on a site that is not a demo.
if [ "${1:-}" = seed-sample ]; then
  NAME="${2:-}"
  grep -Eq '^[a-z][a-z0-9]{1,19}$' <<<"$NAME" || die "Use: school_site.sh seed-sample <site short name>"
  DIR="$SITES_DIR/$NAME"; [ -f "$DIR/.ready" ] || die "There is no site '$NAME' here."
  [ "$(val DEMO "$DIR/compose.env")" = 1 ] || die "'$NAME' is not a demo site: sample data goes only on demo sites. Nothing was changed."
  docker compose -p "school-$NAME" -f "$CODE_DIR/deploy/school-compose.yml" --env-file "$DIR/compose.env" exec -T app python scripts/seed_demo.py
  exit $?
fi
[ "${1:-}" = deploy ] || die 'Use: school_site.sh deploy <name> <domain> "<School name>" [--demo]
     or   school_site.sh reset-2fa <name> <username>
     or   school_site.sh console-link <name>
     or   school_site.sh seed-sample <name>'
NAME="${2:-}"; DOMAIN="${3:-}"; TITLE="${4:-}"; DEMO=0; [ "${5:-}" = "--demo" ] && DEMO=1
grep -Eq '^[a-z][a-z0-9]{1,19}$' <<<"$NAME" || die "The short name must be 2-20 lower-case letters/digits."
grep -Eq '^([a-z0-9-]+\.)+[a-z]{2,}$' <<<"$DOMAIN" || die "That domain does not look right."
grep -Eq '^[A-Za-z0-9 .,&()/-]{3,120}$' <<<"$TITLE" || die "The school name may use letters, digits, spaces and . , & ( ) / - only."
command -v docker >/dev/null || die "docker is needed."
[ -z "$SUDO" ] || sudo -n true 2>/dev/null || die "The deploy user ($(id -un)) is not root and cannot use sudo without a password, which the nginx and HTTPS steps need. Nothing was changed."

DIR="$SITES_DIR/$NAME"
PROJECT="school-$NAME"
# "<label>.auto": a free address <label>.<this server's IP with dashes>.sslip.io (kept once the site is made)
if [[ "$DOMAIN" == *.auto ]]; then
  if [ -f "$DIR/compose.env" ] && [ -n "$(val DOMAIN "$DIR/compose.env")" ]; then DOMAIN="$(val DOMAIN "$DIR/compose.env")"
  else
    ip="$(curl -fsS -m 5 https://api.ipify.org 2>/dev/null || true)"
    grep -Eq '^[0-9]+(\.[0-9]+){3}$' <<<"$ip" || ip="$(hostname -I 2>/dev/null | tr ' ' '\n' | grep -E '^[0-9]+(\.[0-9]+){3}$' | grep -vE '^(10|127|172\.(1[6-9]|2[0-9]|3[01])|192\.168)\.' | head -1)"
    [ -n "$ip" ] || die "Could not work out this server's public IP address for the sslip.io address."
    DOMAIN="${DOMAIN%.auto}.${ip//./-}.sslip.io"
  fi
fi
compose() { docker compose -p "$PROJECT" -f "$CODE_DIR/deploy/school-compose.yml" --env-file "$DIR/compose.env" "$@"; }
setc() {   # setc KEY VALUE: set a line in compose.env (no secrets there)
  local f="$DIR/compose.env"
  grep -v -E "^$1=" "$f" > "$f.tmp" 2>/dev/null || true
  printf '%s=%s\n' "$1" "$2" >> "$f.tmp" && mv -f "$f.tmp" "$f"
}

# ---------------------------------------------------------------------------------------------------- 1. the image
say "1. Building the school_vist image"
COMMIT="$(python3 -c 'import json;print(json.load(open("'"$CODE_DIR"'/app/build_info.json"))["commit"][:7])' 2>/dev/null || date +%s)"
IMAGE="school-vist:$COMMIT"
BUILD_LOG="$(mktemp /tmp/school-vist-build.XXXXXX)"
docker build -t "$IMAGE" -t school-vist:latest "$CODE_DIR" > "$BUILD_LOG" 2>&1 || { tail -n 30 "$BUILD_LOG"; die "The build failed: nothing was changed."; }
rm -f "$BUILD_LOG"
ok "$IMAGE"

# ---------------------------------------------------------------------------------------------------- 2. first time
NEW=0
if [ -f "$DIR/compose.env" ] && [ ! -f "$DIR/.ready" ]; then        # a first try that stopped halfway: start it again cleanly
  warn "'$NAME' was only half made last time; clearing it (only $DIR and its own containers) and starting again"
  compose down -v --remove-orphans >/dev/null 2>&1 || true
  $SUDO rm -rf "$DIR"
fi
if [ ! -f "$DIR/compose.env" ]; then
  NEW=1
  say "2. New site '$NAME' at https://$DOMAIN"
  [ -n "${SV_ADMIN_PASSWORD:-}" ] || die "The first administrator's password is missing (GitHub secret SCHOOL_ADMIN_PASSWORD). Nothing was changed."
  [ ${#SV_ADMIN_PASSWORD} -ge 12 ] || die "SCHOOL_ADMIN_PASSWORD must have at least 12 characters. Nothing was changed."
  free_mb="$(free -m | awk '/^Mem:/ {print $7}')"
  [ "$free_mb" -ge $((NEED_MB + 300)) ] || die "Only $free_mb MB of memory is free; this site needs about $NEED_MB MB more and the live institutes must not slow down. Nothing was changed."
  ok "memory: $free_mb MB free"
  port=$FIRST_PORT
  while grep -qs "^SV_PORT=$port$" "$SITES_DIR"/*/compose.env || grep -q ":$port " <<<"$(ss -ltn 2>/dev/null)"; do port=$((port + 1)); done
  ok "port $port (on this server only)"

  $SUDO mkdir -p "$DIR/var/storage" "$DIR/pgdata" "$DIR/backups" || die "Could not make $DIR."
  $SUDO chown -R "$(id -u):$(id -g)" "$DIR"
  chmod 750 "$DIR"; chmod 700 "$DIR/backups"
  $SUDO chown -R 1000:1000 "$DIR/var" 2>/dev/null || true

  dbpw="$(rnd 32)"; jwt="$(rnd 64)"
  umask 077
  printf 'POSTGRES_USER=school\nPOSTGRES_PASSWORD=%s\nPOSTGRES_DB=school\n' "$dbpw" > "$DIR/db.env"
  {
    echo "APP_ENV=production"
    echo "DEBUG=false"
    echo "COOKIE_SECURE=true"
    echo "INSTITUTE_NAME=\"$TITLE\""
    echo "APP_NAME=\"$TITLE\""
    echo "INSTITUTE_TIMEZONE=Asia/Karachi"
    [ "$DEMO" = 1 ] && echo "DEMO_SITE=true"
    echo "PUBLIC_URL=https://$DOMAIN"
    echo "CORS_ORIGINS=https://$DOMAIN"
    echo "DATABASE_URL=postgresql+asyncpg://school:$dbpw@db:5432/school"
    echo "DATABASE_URL_SYNC=postgresql+psycopg://school:$dbpw@db:5432/school"
    echo "MIGRATION_DATABASE_URL=postgresql+psycopg://school:$dbpw@db:5432/school"
    echo "JWT_SECRET=$jwt"
    echo "STORAGE_BACKEND=local"
    echo "STORAGE_LOCAL_PATH=var/storage"
  } > "$DIR/.env"
  umask 022
  unset dbpw jwt
  cat > "$DIR/compose.env" <<EOF
# docker compose settings for school_vist site "$NAME" (scripts/server/school_site.sh). No secrets here.
SV_ENV_FILE=$DIR/.env
SV_DB_ENV=$DIR/db.env
SV_PGDATA=$DIR/pgdata
SV_STORAGE=$DIR/var/storage
SV_PORT=$port
SV_WEB_WORKERS=2
SV_IMAGE=$IMAGE
DOMAIN=$DOMAIN
DEMO=$DEMO
EOF
  ok "$DIR (secrets are new and random; nothing is copied from vist_lms)"
fi
PORT="$(val SV_PORT "$DIR/compose.env")"
PREV_IMAGE="$(val SV_IMAGE "$DIR/compose.env")"
FRESH=0; OLD_PG=""; OLD_FILES=""
[ "$NEW" = 1 ] && echo "$GEN" > "$DIR/generation"
HAVE_GEN="$(cat "$DIR/generation" 2>/dev/null || echo 3)"
if [ "$HAVE_GEN" != "$GEN" ]; then
  [ "$(val DEMO "$DIR/compose.env")" = 1 ] || die "'$NAME' holds school_vist $HAVE_GEN data and is not a demo site. Moving a real school's data to school_vist $GEN needs a data move, which this script does not do. Nothing was changed."
  say "2. Rebuilding the demo '$NAME' for school_vist $GEN (its sample data is replaced; the old database is kept aside)"
  stamp="$(date +%Y%m%d-%H%M%S)"
  compose up -d db >/dev/null 2>&1 || die "Could not start the old database to back it up. Nothing was changed."
  for _ in $(seq 1 60); do compose exec -T db pg_isready -U school -d school >/dev/null 2>&1 && break; sleep 2; done
  compose exec -T db pg_dump -U school -d school --clean --if-exists | gzip > "$DIR/backups/before-v$GEN-$stamp.sql.gz" || die "The backup of the old demo failed: nothing was changed."
  ok "old demo backed up: backups/before-v$GEN-$stamp.sql.gz"
  compose down --remove-orphans >/dev/null 2>&1 || true
  OLD_PG="$DIR/pgdata-v$HAVE_GEN-$stamp"; OLD_FILES="$DIR/var/storage-v$HAVE_GEN-$stamp"
  $SUDO mv "$DIR/pgdata" "$OLD_PG" && $SUDO mkdir -p "$DIR/pgdata" || die "Could not move the old database aside."
  $SUDO mv "$DIR/var/storage" "$OLD_FILES" && $SUDO mkdir -p "$DIR/var/storage" && $SUDO chown -R 1000:1000 "$DIR/var/storage" || die "Could not move the old files aside."
  FRESH=1
  ok "old database and files moved aside (kept, not deleted)"
fi

# ---------------------------------------------------------------------------------------------------- 3. database up, backup
say "3. Database"
compose up -d db redis >/dev/null 2>&1 || die "Could not start the database."
for _ in $(seq 1 60); do compose exec -T db pg_isready -U school -d school >/dev/null 2>&1 && break; sleep 2; done
compose exec -T db pg_isready -U school -d school >/dev/null 2>&1 || die "The database did not start."
DUMP=""
if [ "$NEW" = 0 ] && [ "$FRESH" = 0 ]; then
  DUMP="$DIR/backups/before-$COMMIT-$(date +%Y%m%d-%H%M%S).sql.gz"
  compose exec -T db pg_dump -U school -d school --clean --if-exists | gzip > "$DUMP" || die "The backup failed: nothing was changed."
  ls -1t "$DIR"/backups/before-*.sql.gz 2>/dev/null | tail -n +6 | xargs -r rm -f     # keep the newest 5
  ok "backup $(basename "$DUMP")"
fi

rollback() {   # put the previous image and the backed-up database back
  warn "$1 - putting the previous version back"
  [ -n "$PREV_IMAGE" ] && [ "$PREV_IMAGE" != "$IMAGE" ] && setc SV_IMAGE "$PREV_IMAGE"
  if [ "$FRESH" = 1 ]; then                     # the demo rebuild: the old database and files go back where they were
    compose down >/dev/null 2>&1
    $SUDO rm -rf "$DIR/pgdata" "$DIR/var/storage" && $SUDO mv "$OLD_PG" "$DIR/pgdata" && $SUDO mv "$OLD_FILES" "$DIR/var/storage" && ok "old demo database and files put back"
    compose up -d db redis >/dev/null 2>&1
  elif [ -n "$DUMP" ]; then
    compose stop app >/dev/null 2>&1
    gunzip -c "$DUMP" | compose exec -T db psql -q -U school -d school >/dev/null 2>&1 && ok "database restored from $(basename "$DUMP")"
  fi
  compose up -d app >/dev/null 2>&1
  die "$1. The site runs the previous version again; nothing else on the server was touched."
}

# ---------------------------------------------------------------------------------------------------- 4. migrations
say "4. Tables (migrations)"
setc SV_IMAGE "$IMAGE"
compose --profile tools run --rm migrate > "$DIR/backups/migrate.log" 2>&1 || { tail -n 20 "$DIR/backups/migrate.log"; [ "$NEW" = 1 ] && die "Migrations failed on the new database."; rollback "Migrations failed"; }
ok "up to date"
if [ "$NEW" = 1 ] || [ "$FRESH" = 1 ]; then
  [ -n "${SV_ADMIN_PASSWORD:-}" ] || rollback "The administrator's password is missing (GitHub secret SCHOOL_ADMIN_PASSWORD)"
  compose run --rm --no-deps -e SV_ADMIN_PASSWORD app python scripts/create_admin.py --username admin --password-env SV_ADMIN_PASSWORD >/dev/null \
    || { [ "$NEW" = 1 ] && die "Could not create the first administrator."; rollback "Could not create the first administrator"; }
  ok "the administrator 'admin'"
fi

# ---------------------------------------------------------------------------------------------------- 5. start and check
say "5. Starting"
compose up -d --no-build --remove-orphans app >/dev/null 2>&1 || rollback "Could not start"
for _ in $(seq 1 60); do curl -fsS "http://127.0.0.1:$PORT/health/ready" >/dev/null 2>&1 && break; sleep 2; done
if ! curl -fsS "http://127.0.0.1:$PORT/health/ready" >/dev/null 2>&1; then
  compose logs --tail=40 app
  [ "$NEW" = 1 ] && die "The new site did not become healthy (log above)."
  rollback "The new version did not become healthy"
fi
ok "healthy on port $PORT"

if { [ "$NEW" = 1 ] || [ "$FRESH" = 1 ]; } && [ "$(val DEMO "$DIR/compose.env")" = 1 ]; then
  say "Sample school data"
  compose exec -T app python scripts/seed_demo.py > "$DIR/backups/demo-seed.log" 2>&1 \
    || { tail -n 25 "$DIR/backups/demo-seed.log"; warn "The sample data did not finish (log above); the site itself is up."; }
  grep -E '^Sample data ready|^Sample logins|^    ' "$DIR/backups/demo-seed.log" || true
fi

# ---------------------------------------------------------------------------------------------------- 6. web address
say "6. Web address"
if [ -d /etc/nginx/sites-available ]; then CONF="/etc/nginx/sites-available/school-$NAME.conf"; LINK="/etc/nginx/sites-enabled/school-$NAME.conf"
else CONF="/etc/nginx/conf.d/school-$NAME.conf"; LINK=""; fi
if [ ! -f "$CONF" ]; then
  command -v nginx >/dev/null || die "nginx is not installed."
  $SUDO tee "$CONF" >/dev/null <<EOF
# $DOMAIN -> school_vist site "$NAME" (port $PORT). Made by school_vist scripts/server/school_site.sh; certbot adds HTTPS.
server {
    listen 80;
    server_name $DOMAIN;
    client_max_body_size 20m;

    location ^~ /internal/ { return 404; }

    location / {
        proxy_pass http://127.0.0.1:$PORT;
        proxy_set_header Host              \$host;
        proxy_set_header X-Real-IP         \$remote_addr;
        proxy_set_header X-Forwarded-For   \$remote_addr;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 120s;
        proxy_buffer_size 32k;
        proxy_buffers 8 32k;
        proxy_busy_buffers_size 64k;
    }
}
EOF
  [ -n "$LINK" ] && $SUDO ln -sf "$CONF" "$LINK"
  if $SUDO nginx -t >/dev/null 2>&1; then
    $SUDO systemctl reload nginx && ok "nginx: $DOMAIN -> port $PORT"
  else
    $SUDO rm -f "$CONF" ${LINK:+"$LINK"}
    die "nginx did not accept the new site, so it was removed again (the other sites were not affected)."
  fi
  if command -v certbot >/dev/null; then
    if [ -n "${SV_CERT_EMAIL:-}" ]; then mail=(-m "$SV_CERT_EMAIL"); else mail=(--register-unsafely-without-email); fi
    if $SUDO certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos "${mail[@]}" --redirect >/dev/null 2>&1; then ok "HTTPS (renews by itself)"
    else warn "No HTTPS certificate yet; the next deploy tries again. See /var/log/letsencrypt/letsencrypt.log"; touch "$DIR/https-pending"; fi
  else warn "certbot is not installed: no HTTPS yet."; touch "$DIR/https-pending"; fi
elif [ -f "$DIR/https-pending" ] && command -v certbot >/dev/null; then
  if [ -n "${SV_CERT_EMAIL:-}" ]; then mail=(-m "$SV_CERT_EMAIL"); else mail=(--register-unsafely-without-email); fi
  $SUDO certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos "${mail[@]}" --redirect >/dev/null 2>&1 && rm -f "$DIR/https-pending" && ok "HTTPS (renews by itself)"
else ok "https://$DOMAIN"; fi

touch "$DIR/.ready"
echo "$GEN" > "$DIR/generation"
[ "$FRESH" = 1 ] && ok "the old demo's database and files stay in $OLD_PG and $OLD_FILES until you delete them"

# old images of this site's own (never vist-lms): keep the newest 3
docker images --format '{{.Repository}}:{{.Tag}} {{.CreatedAt}}' school-vist 2>/dev/null | grep -v ':latest ' | sort -k2 -r | tail -n +4 | awk '{print $1}' \
  | while read -r img; do [ "$img" = "$IMAGE" ] || docker rmi "$img" >/dev/null 2>&1 || true; done

printf '\n\033[1;32m%s is up: https://%s (version %s)\033[0m\n' "$TITLE" "$DOMAIN" "$COMMIT"
{ [ "$NEW" = 1 ] || [ "$FRESH" = 1 ]; } && printf 'Administrator: username admin, with the password you saved as the GitHub secret SCHOOL_ADMIN_PASSWORD (change it after first sign-in).\n'
exit 0
