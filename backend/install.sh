#!/bin/sh
# Sets up the inbox on a Debian or Ubuntu server. Run as root from this folder, inside /srv/worldviz/worldviz-data.
# Running it again is safe: it keeps the secrets and the items that exist.
set -eu
cd "$(dirname "$0")"
[ "$(pwd)" = /srv/worldviz/worldviz-data/backend ] || { echo "Clone the repository to /srv/worldviz/worldviz-data first."; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Python 3.11 or newer is needed."; exit 1; }
id worldviz >/dev/null 2>&1 || useradd --system --home-dir /var/lib/worldviz --shell /usr/sbin/nologin worldviz
if [ ! -f /etc/worldviz.env ]; then
	secret() { python3 -c 'import secrets; print(secrets.token_urlsafe(24))'; }
	(umask 077; printf 'WORLDVIZ_INBOX_TOKEN=%s\nWORLDVIZ_INBOX_KEY=%s\n' "$(secret)" "$(secret)" > /etc/worldviz.env)
fi
cp inbox.service /etc/systemd/system/worldviz-inbox.service
systemctl daemon-reload
systemctl enable worldviz-inbox
systemctl restart worldviz-inbox
echo "The inbox runs. Its password and key are in /etc/worldviz.env, which only root can read."
