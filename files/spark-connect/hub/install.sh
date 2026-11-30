#!/usr/bin/env bash
# Install the Spark Connect hub (the server every agent and the app talk to). Run as root.
#
#   sudo bash install.sh                 install or update; starts it unless --no-start
#   sudo bash install.sh --uninstall     remove the service; keys in /var/lib/spark-hub stay
#
# It listens on 127.0.0.1:8787 only. Point the Cloudflare tunnel at that address (a public
# hostname with service http://127.0.0.1:8787) or a WireGuard peer; open no port to the internet.
#
# After installing, manage keys as root with the spark-hub command:
#   spark-hub enroll venue-laptop --role device --url https://HUB-HOSTNAME
#   spark-hub enroll owner-pc     --role owner  --url https://HUB-HOSTNAME
#   spark-hub list | revoke NAME
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
LIB=/usr/lib/spark-hub
START=1
UNINSTALL=0
for a in "$@"; do
  case "$a" in
    --uninstall) UNINSTALL=1 ;;
    --no-start) START=0 ;;
    -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
    *) echo "install.sh: unknown option $a" >&2; exit 2 ;;
  esac
done
[ "$(id -u)" = 0 ] || { echo "install.sh: run as root (sudo bash install.sh)" >&2; exit 1; }

if [ "$UNINSTALL" = 1 ]; then
  systemctl disable --now spark-hub 2>/dev/null || true
  rm -f /etc/systemd/system/spark-hub.service /usr/local/bin/spark-hub
  rm -rf "$LIB"
  systemctl daemon-reload 2>/dev/null || true
  echo "removed. The keys in /var/lib/spark-hub were left; delete that folder to start clean."
  exit 0
fi

command -v python3 >/dev/null || { echo "install.sh: python3 is needed (3.8 or newer)" >&2; exit 1; }
getent passwd spark-hub >/dev/null || useradd --system --home-dir /var/lib/spark-hub --no-create-home \
  --shell /usr/sbin/nologin spark-hub
proto="$here/hubproto.py"; [ -f "$proto" ] || proto="$here/../sparkconnect/hubproto.py"
install -d -m 0755 "$LIB"
install -m 0644 "$here/spark_hub.py" "$proto" "$LIB/"
install -d -m 0700 -o spark-hub -g spark-hub /var/lib/spark-hub
# the command line runs as the service user, so keys.json stays owned by it, mode 0600
printf '#!/bin/sh\nexec runuser -u spark-hub -- /usr/bin/python3 -I %s/spark_hub.py "$@"\n' "$LIB" > /usr/local/bin/spark-hub
chmod 0755 /usr/local/bin/spark-hub
install -m 0644 "$here/spark-hub.service" /etc/systemd/system/spark-hub.service
systemctl daemon-reload 2>/dev/null || true
if [ "$START" = 1 ]; then systemctl enable --now spark-hub && echo "spark-hub is running on 127.0.0.1:8787"; fi
