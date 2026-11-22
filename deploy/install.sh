#!/usr/bin/env bash
# Installation / mise à jour de netManager dans /opt/netmanager
# Cible : Ubuntu/Debian avec Apache + mod_php, MariaDB et Python 3 déjà installés.
# Usage : sudo bash /opt/netmanager/deploy/install.sh   (idempotent : relancer pour mettre à jour)
set -euo pipefail

APP=/opt/netmanager
ETC=/etc/netmanager
PORT=${NM_HTTP_PORT:-8090}
API_PORT=${NM_API_PORT:-8765}
ADMIN_EMAIL=${NM_ADMIN_EMAIL:-admin@netmanager.local}

[ "$(id -u)" = 0 ] || { echo "Lancer avec sudo." >&2; exit 1; }
step() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }

step "Utilisateur système et répertoires"
id netmanager >/dev/null 2>&1 || useradd --system --home-dir "$APP" --shell /usr/sbin/nologin netmanager
mkdir -p "$APP"/web/storage/{app,logs} "$APP"/web/storage/framework/{cache/data,sessions,views} "$APP"/web/bootstrap/cache
install -d -m 750 -o root -g netmanager "$ETC"

step "Secrets"
if [ ! -f "$ETC/secrets" ]; then
    umask 077
    cat > "$ETC/secrets" <<EOF
DB_PASSWORD=$(openssl rand -hex 16)
NM_SECRET_KEY=$(openssl rand -base64 32)
ADMIN_PASSWORD=$(openssl rand -base64 18 | tr -dc 'A-Za-z0-9' | cut -c1-14)
EOF
    umask 022
fi
# shellcheck disable=SC1091
. "$ETC/secrets"

step "Base MariaDB"
mysql <<SQL
CREATE DATABASE IF NOT EXISTS netmanager CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS 'netmanager'@'localhost' IDENTIFIED BY '${DB_PASSWORD}';
ALTER USER 'netmanager'@'localhost' IDENTIFIED BY '${DB_PASSWORD}';
GRANT ALL PRIVILEGES ON netmanager.* TO 'netmanager'@'localhost';
FLUSH PRIVILEGES;
SQL

step "Configuration Laravel (.env)"
ENVF="$APP/web/.env"
[ -f "$ENVF" ] || cp "$APP/web/.env.example" "$ENVF"
setenv() {
    if grep -q "^$1=" "$ENVF"; then sed -i "s|^$1=.*|$1=$2|" "$ENVF"; else echo "$1=$2" >> "$ENVF"; fi
}
IP=$(hostname -I | awk '{print $1}')
setenv APP_URL "http://${IP}:${PORT}"
setenv DB_PASSWORD "$DB_PASSWORD"
setenv NM_SECRET_KEY "$NM_SECRET_KEY"
setenv NM_ENGINE_URL "http://127.0.0.1:${API_PORT}"
setenv NM_ADMIN_EMAIL "$ADMIN_EMAIL"
setenv NM_ADMIN_PASSWORD "$ADMIN_PASSWORD"

step "Dépendances PHP (Composer)"
if command -v composer >/dev/null 2>&1; then
    COMPOSER=(composer)
else
    [ -f "$ETC/composer.phar" ] || php -r "copy('https://getcomposer.org/download/latest-stable/composer.phar', '$ETC/composer.phar');"
    COMPOSER=(php "$ETC/composer.phar")
fi
cd "$APP/web"
COMPOSER_ALLOW_SUPERUSER=1 "${COMPOSER[@]}" install --no-dev --optimize-autoloader --no-interaction --no-progress
grep -q '^APP_KEY=base64:' .env || php artisan key:generate --force
php artisan migrate --force
php artisan db:seed --force
php artisan optimize
chown -R www-data:www-data storage bootstrap/cache
chown root:www-data .env && chmod 640 .env

step "Moteur Python (venv)"
cd "$APP/engine"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q .
rm -rf build ./*.egg-info
cat > "$ETC/engine.env" <<EOF
NM_DB_HOST=127.0.0.1
NM_DB_PORT=3306
NM_DB_NAME=netmanager
NM_DB_USER=netmanager
NM_DB_PASSWORD=${DB_PASSWORD}
NM_SECRET_KEY=${NM_SECRET_KEY}
NM_PLUGINS_DIR=${APP}/engine/plugins
EOF
chown root:netmanager "$ETC/engine.env" && chmod 640 "$ETC/engine.env"

step "Services systemd"
for unit in api worker scheduler; do
    sed "s|@APP@|$APP|g; s|@API_PORT@|$API_PORT|g" "$APP/deploy/systemd/netmanager-$unit.service" \
        > "/etc/systemd/system/netmanager-$unit.service"
done
systemctl daemon-reload
systemctl enable -q netmanager-api netmanager-worker netmanager-scheduler
systemctl restart netmanager-api netmanager-worker netmanager-scheduler

step "Apache (port $PORT)"
a2enmod -q rewrite
sed "s|@APP@|$APP|g; s|@PORT@|$PORT|g" "$APP/deploy/apache-netmanager.conf" > /etc/apache2/sites-available/netmanager.conf
a2ensite -q netmanager
apachectl configtest
systemctl reload apache2

step "Terminé"
echo "  URL            : http://${IP}:${PORT}"
echo "  Administrateur : ${ADMIN_EMAIL}"
echo "  Mot de passe   : voir ADMIN_PASSWORD dans ${ETC}/secrets (sudo)"
