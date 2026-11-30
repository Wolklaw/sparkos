#!/usr/bin/env bash
# Install the Spark Connect agent on a Ubuntu or Fedora machine. Run as root.
#
#   sudo bash install.sh                 install (or update) the agent, its user and its sudoers file
#   sudo bash install.sh --sudoers       rewrite only the sudoers file, after editing agent.json
#   sudo bash install.sh --uninstall     remove the agent, its user and its sudoers file
#   --no-start                           do not enable or start the service (a container test)
#
# Then: sudo spark-agent enroll 'sc1....'   (the credential `spark-hub enroll` printed)
#       sudoedit /etc/spark-agent/agent.json, then: sudo bash install.sh --sudoers
#       sudo systemctl enable --now spark-agent
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
LIB=/usr/lib/spark-agent
CONF=/etc/spark-agent
SUDOERS=/etc/sudoers.d/spark-agent
START=1
MODE=install
for a in "$@"; do
  case "$a" in
    --sudoers) MODE=sudoers ;;
    --uninstall) MODE=uninstall ;;
    --no-start) START=0 ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "install.sh: unknown option $a" >&2; exit 2 ;;
  esac
done
[ "$(id -u)" = 0 ] || { echo "install.sh: run as root (sudo bash install.sh)" >&2; exit 1; }

write_sudoers() {
  # One line per unit in "restartable", with the exact command: nothing else, no wildcards.
  # The unit names are checked again here, so a typo in agent.json cannot widen the rule.
  local tmp lines
  tmp=$(mktemp)
  lines=$(python3 -I - "$CONF/agent.json" <<'PY'
import json, re, sys
try:
    units = json.load(open(sys.argv[1])).get('restartable', [])
except FileNotFoundError:
    units = []
for u in units:
    if not (isinstance(u, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9@._-]{0,127}', u)):
        sys.exit("restartable: %r is not a plain unit name" % (u,))
    u = u[:-8] if u.endswith('.service') else u
    print("spark-agent ALL=(root) NOPASSWD: /usr/bin/systemctl restart %s.service" % u)
PY
  )
  { echo "# Written by the Spark Connect agent's install.sh from $CONF/agent.json. Do not edit."
    echo "Defaults:spark-agent !requiretty"
    if [ -n "$lines" ]; then echo "$lines"; fi
  } > "$tmp"
  if command -v visudo >/dev/null; then
    visudo -cf "$tmp" >/dev/null || { rm -f "$tmp"; echo "install.sh: sudoers check failed; nothing changed" >&2; exit 1; }
  fi
  install -m 0440 -o root -g root "$tmp" "$SUDOERS"
  rm -f "$tmp"
  echo "sudoers: $(grep -c NOPASSWD "$SUDOERS" || true) restart rule(s) in $SUDOERS"
}

case "$MODE" in
  uninstall)
    systemctl disable --now spark-agent 2>/dev/null || true
    rm -f /etc/systemd/system/spark-agent.service "$SUDOERS" /usr/local/bin/spark-agent
    rm -rf "$LIB"
    systemctl daemon-reload 2>/dev/null || true
    userdel spark-agent 2>/dev/null || true
    echo "removed. $CONF (config and credential) was left; delete it by hand if you are done."
    exit 0 ;;
  sudoers) write_sudoers; exit 0 ;;
esac

command -v python3 >/dev/null || { echo "install.sh: python3 is needed (3.8 or newer)" >&2; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' || { echo "install.sh: Python 3.8 or newer is needed" >&2; exit 1; }
command -v sudo >/dev/null || { echo "install.sh: sudo is needed (the agent restarts units through it)" >&2; exit 1; }

getent passwd spark-agent >/dev/null || useradd --system --home-dir /nonexistent --no-create-home \
  --shell /usr/sbin/nologin spark-agent
if getent group systemd-journal >/dev/null; then usermod -aG systemd-journal spark-agent; fi

proto="$here/hubproto.py"; [ -f "$proto" ] || proto="$here/../sparkconnect/hubproto.py"
probe="$here/probe.sh";    [ -f "$probe" ] || probe="$here/../sparkconnect/probe.sh"
install -d -m 0755 "$LIB"
install -m 0644 "$here/spark_agent.py" "$proto" "$probe" "$LIB/"
install -d -m 0750 -o root -g spark-agent "$CONF"
[ -f "$CONF/agent.json" ] || install -m 0640 -o root -g spark-agent "$here/agent.example.json" "$CONF/agent.json"
printf '#!/bin/sh\nexec env SPARK_AGENT_PROBE=%s /usr/bin/python3 -I %s/spark_agent.py "$@"\n' "$LIB/probe.sh" "$LIB" > /usr/local/bin/spark-agent
chmod 0755 /usr/local/bin/spark-agent
install -m 0644 "$here/spark-agent.service" /etc/systemd/system/spark-agent.service
write_sudoers
systemctl daemon-reload 2>/dev/null || true
if [ "$START" = 1 ] && [ -f "$CONF/credentials.json" ]; then
  systemctl enable --now spark-agent && echo "spark-agent is running"
else
  echo "installed. Next: spark-agent enroll '<credential>' and edit $CONF/agent.json, then"
  echo "  bash install.sh --sudoers && systemctl enable --now spark-agent"
fi
