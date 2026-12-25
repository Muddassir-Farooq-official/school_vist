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
#
# Never touches: /opt/vist-lms, /opt/lms-*, vist_lms's containers, images, database, nginx sites or scheduled jobs.
# Never prints a password or key.
set -uo pipefail

CODE_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
SITES_DIR="${SV_SITES_DIR:-/opt/school-sites}"
FIRST_PORT=8300
NEED_MB=700                       # app (2 workers) + worker + PostgreSQL + Redis
SUDO=""; [ "$(id -u)" = "0" ] || SUDO="sudo -n"

say()  { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
ok()   { printf '\033[1;32mOK\033[0m  %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m  %s\n' "$*"; }
die()  { printf '\n\033[1;31mSTOPPED: %s\033[0m\n' "$*" >&2; exit 1; }
rnd()  { openssl rand -base64 48 | tr -d '/+=\n' | cut -c1-"$1"; }
val()  { grep -E "^$1=" "$2" 2>/dev/null | tail -1 | cut -d= -f2-; }

[ "${1:-}" = deploy ] || die 'Use: school_site.sh deploy <name> <domain> "<School name>" [--demo]'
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
    echo "ENABLE_STUDENT_PAYMENT_SIMULATION=false"
    echo "COOKIE_SECURE=true"
    echo "SCHOOL_MODE=1"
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

  out="$(compose run --rm --no-deps app python scripts/push_keys.py 2>/dev/null)" || die "Could not make push-notification keys."
  printf '%s\n' "$out" | grep -E '^VAPID_(PUBLIC|PRIVATE)_KEY=' >> "$DIR/.env"; unset out
fi
PORT="$(val SV_PORT "$DIR/compose.env")"
PREV_IMAGE="$(val SV_IMAGE "$DIR/compose.env")"

# ---------------------------------------------------------------------------------------------------- 3. database up, backup
say "3. Database"
compose up -d db redis >/dev/null 2>&1 || die "Could not start the database."
for _ in $(seq 1 60); do compose exec -T db pg_isready -U school -d school >/dev/null 2>&1 && break; sleep 2; done
compose exec -T db pg_isready -U school -d school >/dev/null 2>&1 || die "The database did not start."
DUMP=""
if [ "$NEW" = 0 ]; then
  DUMP="$DIR/backups/before-$COMMIT-$(date +%Y%m%d-%H%M%S).sql.gz"
  compose exec -T db pg_dump -U school -d school --clean --if-exists | gzip > "$DUMP" || die "The backup failed: nothing was changed."
  ls -1t "$DIR"/backups/before-*.sql.gz 2>/dev/null | tail -n +6 | xargs -r rm -f     # keep the newest 5
  ok "backup $(basename "$DUMP")"
fi

rollback() {   # put the previous image and the backed-up database back
  warn "$1 - putting the previous version back"
  [ -n "$PREV_IMAGE" ] && [ "$PREV_IMAGE" != "$IMAGE" ] && setc SV_IMAGE "$PREV_IMAGE"
  if [ -n "$DUMP" ]; then
    compose stop app worker >/dev/null 2>&1
    gunzip -c "$DUMP" | compose exec -T db psql -q -U school -d school >/dev/null 2>&1 && ok "database restored from $(basename "$DUMP")"
  fi
  compose up -d app worker >/dev/null 2>&1
  die "$1. The site runs the previous version again; nothing else on the server was touched."
}

# ---------------------------------------------------------------------------------------------------- 4. migrations
say "4. Tables (migrations)"
setc SV_IMAGE "$IMAGE"
compose --profile tools run --rm migrate > "$DIR/backups/migrate.log" 2>&1 || { tail -n 20 "$DIR/backups/migrate.log"; [ "$NEW" = 1 ] && die "Migrations failed on the new database."; rollback "Migrations failed"; }
ok "up to date"
if [ "$NEW" = 1 ]; then
  compose run --rm --no-deps -e SV_ADMIN_PASSWORD app python scripts/seed_permissions.py --with-admin --admin-username admin --admin-password-env SV_ADMIN_PASSWORD >/dev/null \
    || die "Could not create the roles and the first administrator."
  ok "roles and the administrator 'admin'"
else
  compose run --rm --no-deps app python scripts/seed_permissions.py >/dev/null 2>&1 || warn "roles could not be refreshed"
fi

# ---------------------------------------------------------------------------------------------------- 5. start and check
say "5. Starting"
compose up -d --no-build app worker >/dev/null 2>&1 || rollback "Could not start"
for _ in $(seq 1 60); do curl -fsS "http://127.0.0.1:$PORT/health/ready" >/dev/null 2>&1 && break; sleep 2; done
if ! curl -fsS "http://127.0.0.1:$PORT/health/ready" >/dev/null 2>&1; then
  compose logs --tail=40 app
  [ "$NEW" = 1 ] && die "The new site did not become healthy (log above)."
  rollback "The new version did not become healthy"
fi
ok "healthy on port $PORT"

if [ "$NEW" = 1 ] && [ "$DEMO" = 1 ]; then
  say "Sample school data"
  compose exec -T app python scripts/seed_school_demo.py > "$DIR/backups/demo-seed.log" 2>&1 \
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

# old images of this site's own (never vist-lms): keep the newest 3
docker images --format '{{.Repository}}:{{.Tag}} {{.CreatedAt}}' school-vist 2>/dev/null | grep -v ':latest ' | sort -k2 -r | tail -n +4 | awk '{print $1}' \
  | while read -r img; do [ "$img" = "$IMAGE" ] || docker rmi "$img" >/dev/null 2>&1 || true; done

printf '\n\033[1;32m%s is up: https://%s (version %s)\033[0m\n' "$TITLE" "$DOMAIN" "$COMMIT"
[ "$NEW" = 1 ] && printf 'Administrator: username admin, with the password you saved as the GitHub secret SCHOOL_ADMIN_PASSWORD (change it after first sign-in).\n'
exit 0
