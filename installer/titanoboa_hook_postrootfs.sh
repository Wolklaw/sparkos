#!/usr/bin/env bash
# Sets up the SparkOS live installer: Anaconda, the install kickstart, and live-session tweaks.
# Adapted from Bazzite's installer/titanoboa_hook_postrootfs.sh (github.com/ublue-os/bazzite,
# Apache-2.0). Kept: Anaconda, the BitLocker warning, the Flatpak copy. Left out: NVIDIA and
# Steam Deck handling, Bazzite's wallpaper and panel pins, and Secure Boot key enrollment
# (SparkOS runs Fedora's kernel, signed by Fedora, so the PC starts with Secure Boot on. The
# kernel modules SparkOS builds are signed with its own key, which is enrolled after the first
# start: `spark secureboot enroll`, offered by Spark Welcome's "Check this PC" page).
set -exo pipefail

source /etc/os-release

dnf -qy versionlock clear

# Anaconda. Spark Install (installer/spark-install) is the window; the web UI's own browser
# (Firefox) is not on the ISO. anaconda-webui stays: its backend is the one Spark Install talks to.
dnf install -qy --allowerasing anaconda-live anaconda-webui libblockdev-{btrfs,lvm,dm}
mkdir -p /var/lib/rpm-state
# Anaconda's web UI launcher is the one liveinst starts. Spark Install's backend takes its place:
# it starts Anaconda's backend and serves the window (installer/spark-install/spark-install-backend).
# The swap is made only where it can work: the launcher it replaces must be there, and liveinst
# must still call it. Otherwise the build stops here, with the reason, rather than shipping an
# installer that quietly starts nothing.
if ! test -f /usr/libexec/anaconda/webui-desktop; then
    echo "::error::Spark Install: /usr/libexec/anaconda/webui-desktop is missing; anaconda-webui moved its launcher." >&2
    exit 1
fi
if ! grep -q 'webui-desktop' /usr/bin/liveinst; then
    echo "::error::Spark Install: /usr/bin/liveinst does not call webui-desktop; the backend would not start." >&2
    exit 1
fi
ln -sfn /usr/lib/spark-install/spark-install-backend /usr/libexec/anaconda/webui-desktop

# The images that can be installed, as loaded into this image's container storage by build.sh.
# Which one a PC gets is picked at boot (/usr/libexec/sparkos-pick-image): the kickstart below
# has @SPARKOS_IMAGE@ where its reference goes.
for payload in "${INSTALL_IMAGE_PAYLOAD:?}" "${INSTALL_IMAGE_PAYLOAD_NVIDIA:?}"; do
    podman image exists "$payload" || { echo "$payload not found in container storage"; exit 1; }
done
case "$INSTALL_IMAGE_PAYLOAD_NVIDIA" in */sparkos-nvidia:*) ;; *) echo "not the Nvidia image: $INSTALL_IMAGE_PAYLOAD_NVIDIA"; exit 1 ;; esac
mkdir -p /usr/share/sparkos-installer
jq -n --arg main "$INSTALL_IMAGE_PAYLOAD" --arg nvidia "$INSTALL_IMAGE_PAYLOAD_NVIDIA" \
    '{"sparkos": $main, "sparkos-nvidia": $nvidia}' >/usr/share/sparkos-installer/payloads.json
# Their digests, for the release notes and the install test (installer-iso.yml reads this file)
jq -n --arg main "$(podman image inspect --format '{{.Digest}}' "$INSTALL_IMAGE_PAYLOAD")" \
    --arg nvidia "$(podman image inspect --format '{{.Digest}}' "$INSTALL_IMAGE_PAYLOAD_NVIDIA")" \
    '{"sparkos": $main, "sparkos-nvidia": $nvidia}' >/usr/share/sparkos-installer/digests.json
cat /usr/share/sparkos-installer/payloads.json /usr/share/sparkos-installer/digests.json

# SparkOS's os-release matches Anaconda's own Fedora Kinoite profile too; remove that one so
# SparkOS's (installer/system_files/.../profile.d/sparkos.conf) is the only match
for f in /usr/share/anaconda/profile.d/*.conf; do
    if grep -qE '^os_id *= *fedora' "$f" && grep -qE '^variant_id *= *kinoite' "$f"; then rm -v "$f"; fi
done
test -f /etc/anaconda/profile.d/sparkos.conf

echo "SparkOS release $VERSION_ID" >/etc/system-release

cat <<EOF >>/usr/share/anaconda/interactive-defaults.ks

%pre
mkdir -p /tmp/anacoda_custom_logs
%end

# Remove the efi dir, must match efi_dir from the profile config
%pre-install --erroronfail
rm -rf /mnt/sysroot/boot/efi/EFI/fedora
%end

%pre-install --erroronfail --log=/tmp/anacoda_custom_logs/repartitioning.log
set -x
xboot_dev=\$(findmnt -o SOURCE --nofsroot --noheadings -f --target /mnt/sysroot/boot)
[[ -n \$xboot_dev ]] || { echo "ERROR: xboot_dev not found"; exit 1; }
e2label "\$xboot_dev" "sparkos_xboot"
%end

ostreecontainer --url=@SPARKOS_IMAGE@ --transport=containers-storage --no-signature-verification
%include /usr/share/anaconda/post-scripts/install-configure-upgrade.ks
%include /usr/share/spark-install/post-look.ks
%include /usr/share/anaconda/post-scripts/disable-fedora-flatpak.ks
%include /usr/share/anaconda/post-scripts/install-flatpaks.ks
%include /usr/share/anaconda/post-scripts/restore-selinux-labels.ks

EOF

# After install, follow signed SparkOS updates from the registry
cat <<EOF >>/usr/share/anaconda/post-scripts/install-configure-upgrade.ks
%post --erroronfail --log=/tmp/anacoda_custom_logs/bootc-switch.log
bootc switch --mutate-in-place --enforce-container-sigpolicy --transport registry @SPARKOS_IMAGE@
%end
EOF

# The two files above become templates; sparkos-pick-image writes them back at every boot with
# the picked image. Until it does, they keep the placeholder, so Anaconda can't install a guess.
for f in /usr/share/anaconda/interactive-defaults.ks /usr/share/anaconda/post-scripts/install-configure-upgrade.ks; do
    grep -q '@SPARKOS_IMAGE@' "$f" || { echo "$f has no @SPARKOS_IMAGE@"; exit 1; }
    cp "$f" "/usr/share/sparkos-installer/$(basename "$f").in"
done
systemctl enable sparkos-pick-image.service


### Live session only ###

# Services that make no sense in a live installer
(
    set +e
    for s in rpm-ostree-countme.service tailscaled.service bootloader-update.service \
        brew-upgrade.timer brew-update.timer rpm-ostreed-automatic.timer spark-update.timer \
        flatpak-add-fedora-repos.service greenboot-set-rollback-trigger.service \
        greenboot-healthcheck.service input-remapper.service switcheroo-control.service; do
        if systemctl list-unit-files "$s" >/dev/null 2>&1; then
            systemctl disable "$s"
        fi
    done
    for s in podman-auto-update.timer; do
        if systemctl --global list-unit-files "$s" >/dev/null 2>&1; then
            systemctl --global disable "$s"
        fi
    done
    true # a service missing from this image is fine; never fail the build here
)

# Open the installer without a sign-in screen: greetd signs liveuser (made by livesys at boot)
# straight into Spark Install's session, once. That session runs nothing else: no shell, no
# desktop (installer/spark-install/spark-install-session). livesys has no session script for it,
# so it is set here. This is the live image's /etc only: the installed system comes from the
# SparkOS image and keeps the Spark sign-in screen.
grep -q '^command = "/usr/libexec/spark-greeter-session"$' /etc/greetd/config.toml \
    || { echo "/etc/greetd/config.toml is not the Spark one"; exit 1; }
printf '\n# Live installer only (installer/titanoboa_hook_postrootfs.sh)\n[initial_session]\ncommand = "/usr/bin/spark-install-session"\nuser = "liveuser"\n' >>/etc/greetd/config.toml
cat /etc/greetd/config.toml
# The old installer started from an autostart entry and a yad window: both are gone. Spark
# Install starts from the session above; the text console stays on Ctrl+Alt+F3.
systemctl enable getty@tty3.service

rm -f /usr/bin/rpm-ostree # never run on the live ISO

# Partition editor for people who want to shrink a drive first (opened from Spark Install's Welcome page)
dnf -yq install gparted

# Firefox came in with the web UI's package requirements; nothing on the ISO needs it now.
# The build fails if Firefox or yad is still installed.
rpm -q firefox >/dev/null 2>&1 && rpm -e --nodeps firefox
# yad came in with the old installer's windows (and a package that pulls it in); nothing uses it now
rpm -q yad >/dev/null 2>&1 && rpm -e --nodeps yad
for pkg in firefox yad; do
    if rpm -q "$pkg" >/dev/null 2>&1; then echo "::error::$pkg is still installed on the ISO"; exit 1; fi
done
