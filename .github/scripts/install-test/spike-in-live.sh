#!/usr/bin/bash
# Test-only (installer-install-test.yml, spike=true): runs inside the SparkOS live session,
# started from the debug shell on ttyS0. Replaces Anaconda's webui-desktop launcher with a
# sleep stub so no browser opens, starts liveinst in the background, waits for Anaconda's
# private D-Bus backend to come up, runs anaconda_spike.py against it, and saves
# spike-result.json, fixtures/ and logs to the KSTEST disk.
SRC=/run/kst
W=/tmp/kst
mkdir -p "$W" "$W/out"
cp -r "$SRC"/. "$W"/
# Always to ttyS0, also when this was started from the shell on tty9
exec > >(tee -a "$W/run.log" >/dev/ttyS0) 2>&1
set -x
echo "KSTEST-STAGE booted $(date -u +%T)"
timeout 600 systemctl is-system-running --wait
echo "KSTEST-STAGE system-up $(systemctl is-system-running) $(date -u +%T)"

cat /proc/cmdline
cat /etc/os-release
uname -r
rpm -q anaconda-core anaconda-live anaconda-webui anaconda-tui shim-x64 grub2-efi-x64 kernel-core || true
mokutil --sb-state || true
lsblk -o NAME,SIZE,TYPE,FSTYPE,LABEL,PARTLABEL,SERIAL,MOUNTPOINTS
efibootmgr -v
echo "--- live session setup"
loginctl list-sessions --no-legend
cat /etc/greetd/config.toml 2>&1 | head -40
pgrep -a -f 'spark-compositor|spark-shell|liveinst|anaconda|firefox' | cut -c1-120 || true
ls -la /usr/libexec/anaconda/ || true

data=$(lsblk -dn -o NAME,SERIAL | awk '$2=="SPARKDATA"{print $1}')
if [ -z "$data" ]; then
    echo "KSTEST-RESULT rc=97 (target disk SPARKDATA not found)"
    exit 97
fi

echo "--- interactive-defaults.ks from the ISO"
cat /usr/share/anaconda/interactive-defaults.ks
if systemctl list-unit-files sparkos-pick-image.service >/dev/null 2>&1; then
    echo "--- image picked for this PC's graphics (sparkos-pick-image)"
    systemctl status --no-pager sparkos-pick-image.service | head -12 || true
    cat /run/sparkos-installer/pick.json || true
    if grep -q '@SPARKOS_IMAGE@' /usr/share/anaconda/interactive-defaults.ks /usr/share/anaconda/post-scripts/install-configure-upgrade.ks 2>/dev/null; then
        echo "KSTEST-RESULT rc=95 (sparkos-pick-image did not set the image in the kickstart)"
        exit 95
    fi
else
    echo "--- sparkos-pick-image.service not present (main ISO); using rendered interactive-defaults.ks as-is"
fi

# disks.sh prepare ... spike put a partition labelled SPIKESCRATCH on SPARKDATA (the ISO has no
# sgdisk) for the spike's DeviceTree RemoveDevice
echo "KSTEST-STAGE scratch-part $(date -u +%T)"
lsblk -o NAME,SIZE,TYPE,FSTYPE,LABEL,PARTLABEL,SERIAL "/dev/$data"
if ! lsblk -rno LABEL "/dev/$data" | grep -qx SPIKESCRATCH; then
    echo "KSTEST-RESULT rc=93 (no SPIKESCRATCH partition on SPARKDATA)"
    exit 93
fi

# The Firefox question (plan Task 8 removes Firefox from the ISO): what needs it at the package
# level, what the launcher runs, and whether liveinst and Anaconda's backend run without it.
# Firefox is removed from the live RAM overlay here, before liveinst starts; the spike then
# drives the whole install with no Firefox on the system.
{
    echo "== rpm -q firefox"
    rpm -q firefox
    echo "== packages that require firefox (rpm -q --whatrequires firefox)"
    rpm -q --whatrequires firefox
    for cap in $(rpm -q --provides firefox 2>/dev/null | awk '{print $1}' | sort -u); do
        rpm -q --whatrequires "$cap" 2>/dev/null | grep -v '^no package' | sed "s|^|  via $cap: |"
    done
    echo "== anaconda packages' requirements that name a browser"
    rpm -q --requires anaconda-webui anaconda-live anaconda-core 2>&1 | grep -iE 'firefox|browser|webkit|epiphany|chrom' || echo "(none)"
    echo "== rpm -e --test firefox (what a normal removal would break)"
    rpm -e --test firefox 2>&1 && echo "(nothing: a plain rpm -e works)"
    echo "== /usr/libexec/anaconda/webui-desktop lines that name a browser"
    grep -nE 'firefox|FIREFOX|browser|BROWSER' /usr/libexec/anaconda/webui-desktop || echo "(none)"
    echo "== liveinst lines that name a browser or webui-desktop"
    grep -nE 'firefox|browser|webui-desktop' "$(command -v liveinst)" || echo "(none)"
    echo "== rpm -e --nodeps firefox (on the live RAM overlay)"
    rpm -e --nodeps firefox && echo "removed: rc=0" || echo "rpm -e failed: rc=$?"
    echo "== after removal"
    rpm -q firefox
    command -v firefox || echo "no firefox in PATH"
} >"$W/out/firefox-question.txt" 2>&1
cat "$W/out/firefox-question.txt"

# Append the look hand-off (%post --nochroot / %post, Task 7) and the install-test boot-check
# service to the rendered interactive-defaults.ks on the live RAM overlay so liveinst runs them.
cat >>/usr/share/anaconda/interactive-defaults.ks <<'KS_APPEND_EOF'

%post --nochroot --log=/tmp/anacoda_custom_logs/post-look-nochroot.log
set -x
if [ -f /run/spark-install/appearance.json ]; then
    mkdir -p "${ANA_INSTALL_PATH:-/mnt/sysimage}/tmp"
    cp /run/spark-install/appearance.json "${ANA_INSTALL_PATH:-/mnt/sysimage}/tmp/spark-appearance.json"
fi
%end

%post --log=/tmp/anacoda_custom_logs/post-look.log
set -x
if [ -f /tmp/spark-appearance.json ]; then
    install -d -m 0755 /etc/spark
    install -m 0644 /tmp/spark-appearance.json /etc/spark/appearance.json
    restorecon -v /etc/spark /etc/spark/appearance.json || true
    user_entry=$(getent passwd 1000 || true)
    if [ -n "$user_entry" ]; then
        uname=$(cut -d: -f1 <<<"$user_entry")
        ugid=$(cut -d: -f4 <<<"$user_entry")
        uhome=$(cut -d: -f6 <<<"$user_entry")
        if [ -n "$uhome" ] && [ -d "$uhome" ]; then
            install -d -m 0755 -o "$uname" -g "$ugid" "$uhome/.config" "$uhome/.config/spark"
            install -m 0644 -o "$uname" -g "$ugid" /tmp/spark-appearance.json "$uhome/.config/spark/appearance.json"
            restorecon -Rv "$uhome/.config" || true
        fi
    fi
    rm -f /tmp/spark-appearance.json
fi
%end

%post --log=/tmp/anacoda_custom_logs/install-test-check.log
set -x
cat > /etc/sparkos-install-check.sh <<'CHECK_EOF'
#!/usr/bin/bash
# Test-only (installer-install-test.yml): reports this system's state on ttyS0.
out=/var/log/sparkos-install-check.txt
for _ in $(seq 1 240); do systemctl is-active -q display-manager && break; sleep 1; done
sleep 25 # let the sign-in screen draw
{
  echo "=== SPARKOS-CHECK-BEGIN"
  . /etc/os-release
  echo "CHECK name=$NAME"
  echo "CHECK pretty=$PRETTY_NAME"
  echo "CHECK id=$ID"
  echo "CHECK version=$VERSION_ID"
  echo "CHECK kernel=$(uname -r)"
  echo "CHECK dm=$(systemctl is-active display-manager) $(systemctl show -p Id --value display-manager)"
  echo "CHECK default_target=$(systemctl get-default)"
  echo "CHECK greeter=$(pgrep -a -f 'greeter|greetd|spark-compositor' | head -3 | cut -c1-80 | tr '\n' ';')"
  js=$(bootc status --json 2>/dev/null)
  echo "CHECK booted_image=$(jq -r '.status.booted.image.image.image // empty' <<<"$js")"
  echo "CHECK booted_transport=$(jq -r '.status.booted.image.image.transport // empty' <<<"$js")"
  echo "CHECK booted_digest=$(jq -r '.status.booted.image.imageDigest // empty' <<<"$js")"
  echo "CHECK sb=$(mokutil --sb-state 2>&1 | head -1)"
  cur=$(efibootmgr | sed -n 's/^BootCurrent: //p')
  echo "CHECK boot_entry=$(efibootmgr | sed -n "s/^Boot${cur}\*\{0,1\} //p" | cut -f1 | head -1)"
  echo "CHECK failed_units=$(systemctl --failed --no-legend --plain | awk '{print $1}' | tr '\n' ' ')"
  echo "CHECK autologin=$(grep -A2 '^\[initial_session\]' /etc/greetd/config.toml | tr '\n' ' ')"
  echo "CHECK root_fs=$(findmnt -no FSTYPE /sysroot 2>/dev/null || findmnt -no FSTYPE /)"
  echo "CHECK user_sparktest=$(getent passwd sparktest || true)"
  echo "CHECK appearance_sys=$(tr -d '\n\r' </etc/spark/appearance.json 2>/dev/null || true)"
  echo "CHECK appearance_sys_mode=$(stat -c '%a' /etc/spark/appearance.json 2>/dev/null || true)"
  uhome=$(getent passwd sparktest | cut -d: -f6)
  if [ -n "$uhome" ]; then
    echo "CHECK appearance_user=$(tr -d '\n\r' <"$uhome/.config/spark/appearance.json" 2>/dev/null || true)"
    echo "CHECK appearance_user_owner=$(stat -c '%U:%G %a' "$uhome/.config/spark/appearance.json" 2>/dev/null || true)"
  fi
  timeout 600 spark-update --system-run --now check >/tmp/su.txt 2>&1
  echo "CHECK update_code=$?"
  echo "CHECK update_state=$(jq -c '{result,error,method,available_version}' /var/lib/spark-update/state.json 2>&1 | cut -c1-300)"
  timeout 600 bootc upgrade --check >/tmp/bc.txt 2>&1
  echo "CHECK bootc_check=$? $(grep -v '^\s*$' /tmp/bc.txt | tail -2 | tr '\n' ' ' | cut -c1-200)"
  echo "--- /proc/cmdline"; cat /proc/cmdline
  echo "--- bootc status"; bootc status
  echo "--- spark-update --system-run --now check"; cat /tmp/su.txt
  echo "--- bootc upgrade --check"; cat /tmp/bc.txt
  echo "--- rpm-ostree status"; rpm-ostree status -v
  echo "--- mokutil --list-enrolled (subjects)"; mokutil --list-enrolled 2>&1 | grep -E 'Subject:|Issuer:'
  echo "--- efibootmgr -v"; efibootmgr -v
  echo "--- lsblk"; lsblk -o NAME,SIZE,TYPE,FSTYPE,LABEL,PARTLABEL,MOUNTPOINTS
  echo "--- findmnt"; findmnt -l -o TARGET,SOURCE,FSTYPE | grep -vE 'cgroup|proc|sys|tmpfs|devpts|mqueue|hugetlb|tracefs|debugfs|bpf|pstore|configfs|fusectl|securityfs|efivarfs|binfmt'
  echo "--- systemctl --failed"; systemctl --failed --no-pager
  echo "--- journal errors"; journalctl -b -p err --no-pager | tail -60
  echo "=== SPARKOS-CHECK-END"
} > "$out" 2>&1
cat "$out" > /dev/ttyS0
CHECK_EOF
cat > /etc/systemd/system/sparkos-install-check.service <<'UNIT_EOF'
[Unit]
Description=Test-only: report the installed SparkOS state on the serial port
After=multi-user.target

[Service]
Type=oneshot
ExecStart=/usr/bin/bash /etc/sparkos-install-check.sh

[Install]
WantedBy=multi-user.target
UNIT_EOF
restorecon -v /etc/sparkos-install-check.sh /etc/systemd/system/sparkos-install-check.service || true
systemctl enable sparkos-install-check.service
%end
KS_APPEND_EOF

# Nothing of ours stays mounted while Anaconda scans the disks
umount "$SRC"

# Stop any liveinst / webui-desktop / anaconda already autostarted by the live desktop
pkill -f '/usr/bin/liveinst|/usr/sbin/anaconda|/usr/libexec/anaconda/webui-desktop|firefox' || true
sleep 2
rm -f /run/anaconda/backend_ready /run/anaconda/bus.address

# What liveinst does before starting Anaconda
for i in raid0 raid1 raid5 raid6 raid456 raid10 dm-mod dm-zero dm-mirror dm-snapshot dm-multipath dm-round-robin vfat dm-crypt cbc sha256 lrw xts iscsi_tcp iscsi_ibft; do
    modprobe $i 2>/dev/null
done
export PATH=/sbin:/usr/sbin:$PATH
luser=liveuser # made by livesys
uid=$(id -u "$luser")
for _ in $(seq 1 150); do [ -S "/run/user/$uid/bus" ] && break; sleep 2; done
readarray -t user_environment < <(runuser -u "$luser" -- env XDG_RUNTIME_DIR="/run/user/$uid" systemctl --user show-environment)
for variable in "${user_environment[@]}"; do export "${variable?}"; done
export PKEXEC_UID=$uid
HOME=$(bash -c "cd ~$luser && pwd")
export HOME XDG_CONFIG_HOME="$HOME/.config"
env | grep -E '^(DBUS_SESSION|WAYLAND|DISPLAY|XDG_RUNTIME|HOME|PKEXEC_UID)' || true
setenforce 0

# Replace /usr/libexec/anaconda/webui-desktop on the RAM overlay so liveinst starts Anaconda's
# backend without a browser window, and record the exact invocation args for later tasks.
cat >/usr/libexec/anaconda/webui-desktop <<'STUB'
#!/bin/sh
printf '%s\n' "$0 $*" >/tmp/webui-desktop-cmd.txt
echo $$ >/tmp/webui-desktop.pid
exec sleep infinity
STUB
chmod +x /usr/libexec/anaconda/webui-desktop

echo "KSTEST-STAGE liveinst-start $(date -u +%T)"
liveinst >"$W/out/liveinst.log" 2>&1 &
liveinst_pid=$!

ready=0
for _ in $(seq 1 300); do
    if [ -e /run/anaconda/backend_ready ] && [ -s /run/anaconda/bus.address ]; then
        ready=1
        break
    fi
    if ! kill -0 "$liveinst_pid" 2>/dev/null; then
        echo "liveinst exited early before /run/anaconda/backend_ready"
        break
    fi
    sleep 1
done

rc=0
if [ "$ready" != 1 ]; then
    echo "KSTEST-STAGE backend-ready-timeout $(date -u +%T)"
    ls -la /run/anaconda/ || true
    cat "$W/out/liveinst.log" || true
    rc=94
else
    echo "KSTEST-STAGE backend-ready $(date -u +%T)"
    cat /run/anaconda/bus.address
    cat /tmp/webui-desktop-cmd.txt 2>/dev/null || true

    echo "KSTEST-STAGE spike-start $(date -u +%T)"
    timeout 110m python3 -I "$W/anaconda_spike.py" --disk "$data" --out "$W/out"
    rc=$?
    echo "KSTEST-STAGE spike-end rc=$rc $(date -u +%T)"
fi

# Verify the launch contract: terminating webui-desktop makes Anaconda/liveinst exit
if [ -f /tmp/webui-desktop.pid ]; then
    stub_pid=$(cat /tmp/webui-desktop.pid)
    kill "$stub_pid" 2>/dev/null || true
fi
for _ in $(seq 1 60); do
    kill -0 "$liveinst_pid" 2>/dev/null || break
    sleep 1
done
if kill -0 "$liveinst_pid" 2>/dev/null; then
    echo "liveinst still alive 60s after stopping webui-desktop; killing"
    kill "$liveinst_pid" 2>/dev/null || true
    wait "$liveinst_pid" 2>/dev/null || true
    echo "exited_on_stub_stop=false" >"$W/out/launch-contract.txt"
else
    wait "$liveinst_pid" 2>/dev/null || true
    echo "exited_on_stub_stop=true" >"$W/out/launch-contract.txt"
fi
cp /tmp/webui-desktop-cmd.txt "$W/out/" 2>/dev/null || true

# Anaconda can exit 0 after a failure it reported itself; its log says which
if [ "$rc" = 0 ] && grep -qE "Installation failed|Traceback \(most recent call last\)" /tmp/anaconda.log 2>/dev/null; then
    rc=98
fi

efibootmgr -v
mokutil --list-new 2>&1 | grep -E 'Subject:|Issuer:' || true
lsblk -o NAME,SIZE,TYPE,FSTYPE,LABEL,PARTLABEL,SERIAL

mkdir -p "$SRC"
mount -L KSTEST "$SRC"
mkdir -p "$SRC/out"
cp -r "$W/out"/. "$SRC/out/" 2>/dev/null || true
cp /tmp/*.log "$SRC/out/" 2>/dev/null || true
cp -r /tmp/anacoda_custom_logs "$SRC/out/" 2>/dev/null || true
cp /usr/share/anaconda/interactive-defaults.ks "$SRC/out/interactive-defaults-used.ks" 2>/dev/null || true
journalctl -b --no-pager >"$SRC/out/live-journal.txt" 2>&1
cp "$W/run.log" "$SRC/out/"
sync
umount "$SRC"
echo "KSTEST-RESULT rc=$rc"
sleep 3
systemctl poweroff
