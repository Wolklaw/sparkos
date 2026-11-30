#!/usr/bin/env bash
# Hub end to end, for CI and for a developer's own machine: a hub container, an agent container
# (systemd, the real install.sh, a dummy unit) and the app's transport against both, with
# throwaway keys. Nothing here touches a real machine: the containers talk to each other in a
# shared network namespace (the agent sees the hub at localhost), and the hub is published on 127.0.0.1 only.
#
#   bash tests/e2e_hub.sh            (from files/spark-connect, after vendor.sh)
#   PODMAN="sudo podman" bash tests/e2e_hub.sh      what CI uses
#   KEEP=1 ...                       leave the containers up for a look
set -euo pipefail
cd "$(dirname "$0")/.."
P=${PODMAN:-podman}
PORT=${HUB_PORT:-18787}
BASE=${BASE_IMAGE:-registry.fedoraproject.org/fedora:latest}
work=$(mktemp -d)

cleanup() {
  if [ -z "${KEEP:-}" ]; then
    $P rm -f -t 0 sc-hub sc-agent >/dev/null 2>&1 || true
  fi
  rm -rf "$work"
}
trap cleanup EXIT
$P rm -f -t 0 sc-hub sc-agent >/dev/null 2>&1 || true

hub() { $P exec sc-hub python3 -I /opt/spark_hub.py --state /state "$@"; }

echo "--- build the hub and agent images"
mkdir -p "$work/hub" "$work/agent"
cp hub/spark_hub.py sparkconnect/hubproto.py "$work/hub/"
cat > "$work/hub/Containerfile" <<EOF
FROM $BASE
RUN dnf -y install --setopt=install_weak_deps=False python3 && dnf clean all
COPY spark_hub.py hubproto.py /opt/
CMD ["python3", "-I", "/opt/spark_hub.py", "--state", "/state", "serve", "--listen", "0.0.0.0:8787", "--allow-non-loopback"]
EOF
$P build -q -t sc-hub-image "$work/hub" >/dev/null

cp agent/spark_agent.py agent/install.sh agent/agent.example.json agent/spark-agent.service \
   sparkconnect/hubproto.py sparkconnect/probe.sh "$work/agent/"
cat > "$work/agent/Containerfile" <<EOF
FROM $BASE
RUN dnf -y install --setopt=install_weak_deps=False systemd systemd-pam dbus-broker python3 \
      sudo procps-ng iproute && dnf clean all && systemctl enable dbus-broker
COPY . /src
# a throwaway service the agent may restart, and one it may not
RUN printf '[Unit]\nDescription=Spark Connect test unit\n[Service]\nExecStart=/bin/sh -c "echo dummy up; exec sleep infinity"\n[Install]\nWantedBy=multi-user.target\n' > /etc/systemd/system/spark-dummy.service \
 && printf '[Unit]\nDescription=Spark Connect off-list unit\n[Service]\nExecStart=/bin/sh -c "exec sleep infinity"\n[Install]\nWantedBy=multi-user.target\n' > /etc/systemd/system/spark-other.service \
 && systemctl enable spark-dummy spark-other \
 && bash /src/install.sh --no-start \
 && printf '{"units": ["spark-dummy", "spark-other"], "restartable": ["spark-dummy"], "log_lines": 5}\n' > /etc/spark-agent/agent.json \
 && bash /src/install.sh --sudoers
CMD ["/sbin/init"]
EOF
$P build -q -t sc-agent-image "$work/agent" >/dev/null

echo "--- start the hub"
$P run -d --name sc-hub -p "127.0.0.1:$PORT:8787" sc-hub-image >/dev/null
for _ in $(seq 1 30); do
  hub list >/dev/null 2>&1 && break
  sleep 1
done

# the first line each enroll prints is the credential; the rest goes to stderr
owner=$(hub enroll owner-pc --role owner --url "http://127.0.0.1:$PORT" 2>/dev/null | head -1)
device=$(hub enroll venue --role device --url "http://localhost:8787" 2>/dev/null | head -1)
spare=$(hub enroll spare --role device --url "http://localhost:8787" 2>/dev/null | head -1)
hub list

echo "--- start the agent container and enroll it"
# On an AppArmor host (the Ubuntu CI runner) the default container profile denies the mounts systemd makes once
# it holds SYS_ADMIN, and the container stops at once; this throwaway container runs unconfined there.
extra=()
[ "$($P info --format '{{.Host.Security.AppArmorEnabled}}' 2>/dev/null)" = true ] && extra+=(--security-opt apparmor=unconfined)
$P run -d --name sc-agent --network container:sc-hub --systemd=always --cap-add=SYS_ADMIN \
  ${extra[@]+"${extra[@]}"} sc-agent-image >/dev/null
for _ in $(seq 1 60); do
  $P exec sc-agent systemctl is-active spark-dummy >/dev/null 2>&1 && break
  if [ "$($P inspect -f '{{.State.Running}}' sc-agent 2>/dev/null)" != true ]; then
    echo "the agent container stopped:"; $P inspect -f '{{.State.ExitCode}} {{.State.Error}}' sc-agent || true
    $P logs --tail 60 sc-agent || true
    exit 1
  fi
  sleep 1
done
$P exec sc-agent systemctl is-active spark-dummy
$P exec sc-agent spark-agent enroll "$device"
if [ "$($P info --format '{{.Host.Security.Rootless}}')" = true ]; then
  # a rootless container cannot remount /proc/sys or the cgroup tree read-only; the rootful
  # podman CI uses runs the unit exactly as shipped
  echo "rootless podman: relaxing ProtectKernelTunables and ProtectControlGroups in the test"
  $P exec sc-agent sh -c 'mkdir -p /etc/systemd/system/spark-agent.service.d && printf "[Service]\nProtectKernelTunables=false\nProtectControlGroups=false\n" > /etc/systemd/system/spark-agent.service.d/rootless.conf && systemctl daemon-reload'
fi
$P exec sc-agent systemctl enable --now spark-agent
for _ in $(seq 1 20); do
  $P exec sc-agent systemctl is-active spark-agent >/dev/null 2>&1 && break
  sleep 1
done
$P exec sc-agent systemctl is-active spark-agent

echo "--- the app's transport against them"
HUB_PORT=$PORT SC_E2E_OWNER="$owner" SC_E2E_SPARE="$spare" PODMAN="$P" python3 -I tests/e2e_hub.py || {
  echo "--- hub log"; $P logs --tail 40 sc-hub || true
  echo "--- agent log"; $P exec sc-agent journalctl -u spark-agent -n 40 --no-pager || true
  exit 1
}
