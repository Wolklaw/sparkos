#!/usr/bin/bash
# Test-only (installer-install-test.yml): runs inside the SparkOS live session, started from
# the debug shell on ttyS0. Installs SparkOS with Anaconda the way liveinst starts it, but in
# command-line mode with ks.cfg instead of the WebUI, then saves the logs to the KSTEST disk.
SRC=/run/kst
W=/tmp/kst
mkdir -p "$W"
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
rpm -q anaconda-core anaconda-live anaconda-webui anaconda-tui shim-x64 grub2-efi-x64 kernel-core
mokutil --sb-state
lsblk -o NAME,SIZE,TYPE,FSTYPE,LABEL,PARTLABEL,SERIAL,MOUNTPOINTS
efibootmgr -v
echo "--- live session setup"
loginctl list-sessions --no-legend
cat /etc/greetd/config.toml 2>&1 | head -40
pgrep -a -f 'spark-compositor|spark-shell|liveinst' | cut -c1-120 || true

data=$(lsblk -dn -o NAME,SERIAL | awk '$2=="SPARKDATA"{print $1}')
if [ -z "$data" ]; then
    echo "KSTEST-RESULT rc=97 (target disk SPARKDATA not found)"
    exit 97
fi
sed "s|@DATADISK@|$data|g" "$W/ks.cfg" >"$W/ks-final.cfg"
echo "--- interactive-defaults.ks from the ISO"
cat /usr/share/anaconda/interactive-defaults.ks
echo "--- image picked for this PC's graphics (sparkos-pick-image)"
systemctl status --no-pager sparkos-pick-image.service | head -12
cat /run/sparkos-installer/pick.json
if grep -q '@SPARKOS_IMAGE@' /usr/share/anaconda/interactive-defaults.ks /usr/share/anaconda/post-scripts/install-configure-upgrade.ks; then
    echo "KSTEST-RESULT rc=95 (sparkos-pick-image did not set the image in the kickstart)"
    exit 95
fi

# The live session starts Spark Install (spark-install-session). This run drives Anaconda in
# command-line mode itself, so the window and its backend stop first: they would hold Anaconda's
# bus and the disks.
pkill -f 'spark-install-startup|/usr/bin/spark-install|spark-install-backend|liveinst|webui-desktop|/usr/sbin/anaconda' || true
sleep 2

# Nothing of ours stays mounted while Anaconda scans the disks
umount "$SRC"

# What liveinst does before starting Anaconda
for i in raid0 raid1 raid5 raid6 raid456 raid10 dm-mod dm-zero dm-mirror dm-snapshot dm-multipath dm-round-robin vfat dm-crypt cbc sha256 lrw xts iscsi_tcp iscsi_ibft; do
    modprobe $i 2>/dev/null
done
export PATH=/sbin:/usr/sbin:$PATH
# liveinst runs Anaconda (through pkexec) with the desktop user's session environment;
# Anaconda needs that session bus (it inhibits the screensaver first)
luser=liveuser # made by livesys
uid=$(id -u "$luser")
for _ in $(seq 1 150); do [ -S "/run/user/$uid/bus" ] && break; sleep 2; done
readarray -t user_environment < <(runuser -u "$luser" -- env XDG_RUNTIME_DIR="/run/user/$uid" systemctl --user show-environment)
for variable in "${user_environment[@]}"; do export "${variable?}"; done
# pkexec sets this; Anaconda uses it to talk to the user's session bus as that user
export PKEXEC_UID=$uid
HOME=$(bash -c "cd ~$luser && pwd")
export HOME XDG_CONFIG_HOME="$HOME/.config"
env | grep -E '^(DBUS_SESSION|WAYLAND|DISPLAY|XDG_RUNTIME|HOME)' || true
setenforce 0
# Test-only change to the live system (RAM overlay, not the ISO): Anaconda ignores
# --kickstart in live mode by design (startup_utils.find_kickstart), where the WebUI asks the
# questions instead. Let it read ours, so the install runs unattended while staying a live
# install (same storage, payload and boot loader code as the WebUI's).
su=$(python3 -c 'import pyanaconda.startup_utils as m; print(m.__file__)')
sed -i 's/if options.ksfile and not options.liveinst:/if options.ksfile:  # install test/' "$su"
grep -n "if options.ksfile:  # install test" "$su" || { echo "KSTEST-RESULT rc=96 (could not let Anaconda read the kickstart)"; exit 96; }
rm -rf "$(dirname "$su")/__pycache__/startup_utils"*
args=(--liveinst --cmdline --kickstart "$W/ks-final.cfg")
sestatus | grep -q enabled || args+=(--noselinux)
# The live session has started Spark Install (greetd's initial_session), and its liveinst already
# runs Anaconda and holds /run/anaconda.pid, so this run's Anaconda refused to start ("already
# exists, exiting", 50828738790). This leg runs the kickstart instead: stop the window's installer
# first. Test VM only; the ISO itself is unchanged.
pkill -TERM -f 'anaconda --liveinst --graphical' || true
pkill -TERM -f '/usr/bin/liveinst' || true
for _ in $(seq 1 30); do pgrep -f 'anaconda --liveinst' >/dev/null || break; sleep 1; done
if pgrep -f 'anaconda --liveinst' >/dev/null; then echo "KSTEST-STAGE window-installer-still-running"; fi
rm -f /run/anaconda.pid
anaconda-cleanup anaconda "${args[@]}"

echo "KSTEST-STAGE anaconda-start $(date -u +%T)"
yes '' | timeout 120m anaconda "${args[@]}"
rc=${PIPESTATUS[1]}
echo "KSTEST-STAGE anaconda-end rc=$rc $(date -u +%T)"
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
cp /tmp/*.log "$SRC/out/" 2>/dev/null
cp -r /tmp/anacoda_custom_logs "$SRC/out/" 2>/dev/null
cp "$W/ks-final.cfg" "$SRC/out/"
journalctl -b --no-pager >"$SRC/out/live-journal.txt" 2>&1
cp "$W/run.log" "$SRC/out/"
sync
umount "$SRC"
echo "KSTEST-RESULT rc=$rc"
sleep 3
systemctl poweroff
