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
# images de firmware : déposées par le site (www-data), lues par le worker (groupe netmanager)
install -d -m 755 /var/lib/netmanager
install -d -m 2750 -o www-data -g netmanager /var/lib/netmanager/firmware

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
grep -q '^RADIUS_SECRET=' "$ETC/secrets" || echo "RADIUS_SECRET=$(openssl rand -base64 24 | tr -dc 'A-Za-z0-9' | cut -c1-24)" >> "$ETC/secrets"
grep -q '^RADIUS_DB_PASSWORD=' "$ETC/secrets" || echo "RADIUS_DB_PASSWORD=$(openssl rand -hex 16)" >> "$ETC/secrets"
grep -q '^SNMP_COMMUNITY=' "$ETC/secrets" || echo "SNMP_COMMUNITY=nm$(openssl rand -hex 8)" >> "$ETC/secrets"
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
# BugTrack (facultatif) : BUGTRACK_URL, BUGTRACK_APP et BUGTRACK_SECRET, à écrire dans $ETC/secrets
setenv BUGTRACK_URL "${BUGTRACK_URL:-}"
setenv BUGTRACK_APP "${BUGTRACK_APP:-netmanager}"
setenv BUGTRACK_SECRET "${BUGTRACK_SECRET:-}"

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

step "Analyse des clients : base des fabricants (ieee-data) et nmap"
[ -f /usr/share/ieee-data/oui.txt ] || DEBIAN_FRONTEND=noninteractive apt-get install -y -q ieee-data >/dev/null || true
command -v nmap >/dev/null 2>&1 || DEBIAN_FRONTEND=noninteractive apt-get install -y -q nmap >/dev/null || true

step "Serveur RADIUS (FreeRADIUS, authentification MAC)"
if ! command -v freeradius >/dev/null 2>&1; then
    DEBIAN_FRONTEND=noninteractive apt-get install -y -q freeradius freeradius-mysql freeradius-utils >/dev/null
fi
RAD=/etc/freeradius/3.0
mysql <<SQL
CREATE USER IF NOT EXISTS 'radius'@'localhost' IDENTIFIED BY '${RADIUS_DB_PASSWORD}';
ALTER USER 'radius'@'localhost' IDENTIFIED BY '${RADIUS_DB_PASSWORD}';
GRANT SELECT ON netmanager.endpoints TO 'radius'@'localhost';
GRANT SELECT ON netmanager.network_users TO 'radius'@'localhost';
GRANT SELECT ON netmanager.\`groups\` TO 'radius'@'localhost';
GRANT SELECT ON netmanager.settings TO 'radius'@'localhost';
GRANT INSERT ON netmanager.radius_auth_log TO 'radius'@'localhost';
GRANT UPDATE (last_auth_at, last_nas_ip, last_port, last_result) ON netmanager.endpoints TO 'radius'@'localhost';
INSERT INTO netmanager.settings (\`key\`, \`value\`) VALUES ('radius_secret', JSON_QUOTE('${RADIUS_SECRET}'))
    ON DUPLICATE KEY UPDATE \`value\` = VALUES(\`value\`);
INSERT IGNORE INTO netmanager.settings (\`key\`, \`value\`) VALUES ('radius_server_ip', JSON_QUOTE('${IP}'));
-- supervision SNMP : communauté générée et traps vers ce serveur (modifiables dans les Paramètres)
INSERT IGNORE INTO netmanager.settings (\`key\`, \`value\`) VALUES ('snmp_community', JSON_QUOTE('${SNMP_COMMUNITY}'));
INSERT IGNORE INTO netmanager.settings (\`key\`, \`value\`) VALUES ('snmp_trap_host', JSON_QUOTE('${IP}'));
FLUSH PRIVILEGES;
SQL
sed "s|@RADIUS_DB_PASSWORD@|${RADIUS_DB_PASSWORD}|" "$APP/deploy/freeradius/nm_sql" > "$RAD/mods-available/nm_sql"
ln -sf ../mods-available/nm_sql "$RAD/mods-enabled/nm_sql"
cp "$APP/deploy/freeradius/netmanager-site" "$RAD/sites-available/netmanager"
ln -sf ../sites-available/netmanager "$RAD/sites-enabled/netmanager"
rm -f "$RAD/sites-enabled/default"   # le site par défaut écoute aussi sur 1812
[ -f "$RAD/clients.conf.orig" ] || cp "$RAD/clients.conf" "$RAD/clients.conf.orig"
sed "s|@RADIUS_SECRET@|${RADIUS_SECRET}|g" "$APP/deploy/freeradius/clients.conf" > "$RAD/clients.conf"
chown freerad:freerad "$RAD/mods-available/nm_sql" "$RAD/clients.conf" "$RAD/sites-available/netmanager"
chmod 640 "$RAD/mods-available/nm_sql" "$RAD/clients.conf"
if ! freeradius -C >/dev/null 2>&1; then
    freeradius -CX 2>&1 | tail -25
    echo "Configuration FreeRADIUS invalide" >&2
    exit 1
fi
systemctl enable -q freeradius
systemctl restart freeradius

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
BUGTRACK_URL=${BUGTRACK_URL:-}
BUGTRACK_APP=${BUGTRACK_APP:-netmanager}
BUGTRACK_SECRET=${BUGTRACK_SECRET:-}
EOF
chown root:netmanager "$ETC/engine.env" && chmod 640 "$ETC/engine.env"

step "Services systemd"
for unit in api worker scheduler poller traps; do
    sed "s|@APP@|$APP|g; s|@API_PORT@|$API_PORT|g" "$APP/deploy/systemd/netmanager-$unit.service" \
        > "/etc/systemd/system/netmanager-$unit.service"
done
systemctl daemon-reload
systemctl enable -q netmanager-api netmanager-worker netmanager-scheduler netmanager-poller netmanager-traps
systemctl restart netmanager-api netmanager-worker netmanager-scheduler netmanager-poller netmanager-traps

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
echo "  RADIUS         : ${IP} UDP 1812/1813 (secret dans netManager → Authentification réseau)"
