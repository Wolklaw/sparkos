#!/usr/bin/bash
# Turns the SparkOS image into its installer (live ISO) image. Runs inside installer/Containerfile.
# Adapted from Bazzite's installer/build.sh (github.com/ublue-os/bazzite, Apache-2.0).
#
# What makes the SparkOS installer different: every app in installer/flatpaks is installed
# here from Flathub (always the latest version at ISO build time) and copied onto the new
# system during install, so all apps are there on first boot, even offline.

set -exo pipefail
{ export PS4='+( ${BASH_SOURCE}:${LINENO} ): ${FUNCNAME[0]:+${FUNCNAME[0]}(): }'; } 2>/dev/null

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE_IMAGE=${BASE_IMAGE:?}
INSTALL_IMAGE_PAYLOAD=${INSTALL_IMAGE_PAYLOAD:?}
INSTALL_IMAGE_PAYLOAD_NVIDIA=${INSTALL_IMAGE_PAYLOAD_NVIDIA:?}
export INSTALL_IMAGE_PAYLOAD INSTALL_IMAGE_PAYLOAD_NVIDIA

# Create the directory that /root is symlinked to
mkdir -p "$(realpath /root)"

# bwrap tries to write /proc/sys/user/max_user_namespaces which is mounted as ro
mount -o remount,rw /proc/sys

# Apps: install every Flatpak from the list (latest from Flathub), fail if any is missing.
# SparkOS preinstalls no third-party apps, so the list is normally empty; it stays supported.
test -f /src/flatpaks || { echo "installer/flatpaks is missing"; exit 1; }
if ! grep -q . /src/flatpaks; then
    echo "No Flatpaks to put in the installer."
fi

# Flatpak/ostree stage downloads in temporary directories; the SparkOS image may ship
# without them (image builds empty /var/tmp), which shows up as open(O_TMPFILE): ENOENT.
ls -ld /tmp /var/tmp /var/lib/flatpak 2>&1 || true
mkdir -p /tmp /var/tmp /var/lib/flatpak
chmod 1777 /tmp /var/tmp
export TMPDIR=/var/tmp

curl --retry 3 -Lo /etc/flatpak/remotes.d/flathub.flatpakrepo https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak remotes --system

# One at a time, with retries, so a failure names the app and a network hiccup doesn't end the build
while read -r ref; do
    [ -n "$ref" ] || continue
    for attempt in 1 2 3; do
        if flatpak install -y --noninteractive --system flathub "$ref"; then break; fi
        echo "::warning::flatpak install $ref failed (attempt $attempt)"
        [ "$attempt" = 3 ] && { echo "::error::could not install $ref"; exit 1; }
        sleep $((attempt * 15))
    done
done </src/flatpaks
installed=$(flatpak list --system --columns=application)
missing=0
while read -r ref; do
    [ -n "$ref" ] || continue
    id=${ref#app/}; id=${id#runtime/}; id=${id%%/*}
    grep -qx "$id" <<<"$installed" || { echo "::error::Flatpak not installed: $id"; missing=1; }
done </src/flatpaks
[ "$missing" = 0 ]
echo "Flatpaks in the installer: $(flatpak list --system --app | wc -l) apps"

# The SparkOS images that get installed: both are on the ISO, and the installer installs the
# one for the PC's graphics (system_files/shared/usr/libexec/sparkos-pick-image)
for payload in "$INSTALL_IMAGE_PAYLOAD" "$INSTALL_IMAGE_PAYLOAD_NVIDIA"; do
    if mountpoint -q /usr/lib/containers/storage; then
        podman save --format oci-archive "$payload" | podman load --storage-opt additionalimagestore=''
    else
        podman pull "$payload"
    fi
done

echo "Copying installer system files..."
cp -a /src/system_files/shared/. /

# Spark Install: the live installer window (installer/spark-install). spike/ (the Anaconda spike,
# test-only) and the tests stay out of the image. Its shared modules are vendored into the
# package before this build (installer-iso.yml runs files/spark-common/vendor.sh on it, because
# this build's context is installer/ and can't see files/spark-common/).
for f in sparkinstall/a11y.py sparkinstall/palettes.py sparkinstall/lang.py; do
    test -s "/src/spark-install/$f" || { echo "::error::/src/spark-install/$f is missing: run files/spark-common/vendor.sh installer/spark-install first"; exit 1; }
done
mkdir -p /usr/lib/spark-install
tar -C /src/spark-install --exclude=./spike --exclude=./tests --exclude=__pycache__ -cf - . | tar -C /usr/lib/spark-install -xf -
# strings.py and the storage and page modules import the shared language module at the top
# level (the launcher and the backend put /usr/lib/spark-install on the path, not its package).
install -m 0644 /src/spark-install/sparkinstall/lang.py /usr/lib/spark-install/lang.py
test -s /usr/lib/spark-install/sparkinstall/a11y.py
chmod 0755 /usr/lib/spark-install/spark-install /usr/lib/spark-install/spark-install-backend \
    /usr/lib/spark-install/spark-install-session /usr/lib/spark-install/spark-install-startup
ln -sfn /usr/lib/spark-install/spark-install /usr/bin/spark-install
ln -sfn /usr/lib/spark-install/spark-install-session /usr/bin/spark-install-session
mkdir -p /usr/libexec
ln -sfn /usr/lib/spark-install/spark-install-startup /usr/libexec/spark-install-startup
# The polkit action's program: a real file, not a link, so pkexec sees the path the policy names.
install -m 0755 /usr/lib/spark-install/spark-install-backend-start /usr/libexec/spark-install-backend-start
# /usr/libexec/anaconda/webui-desktop is set in titanoboa_hook_postrootfs.sh, after anaconda-webui
# is installed: that package would overwrite a link made here.

"$SCRIPT_DIR/titanoboa_hook_preinitramfs.sh"

# Live initramfs
dnf install -y dracut-live
kernel=$(kernel-install list --json pretty | jq -r '.[] | select(.has_kernel == true) | .version')
DRACUT_NO_XATTR=1 dracut -v --force --reproducible --no-hostonly \
    --add "dmsquash-live dmsquash-live-autooverlay" \
    "/usr/lib/modules/${kernel}/initramfs.img" "${kernel}"

dnf install -y livesys-scripts
# livesys makes liveuser. Its session scripts are for other desktops (KDE, GNOME, ...): none,
# titanoboa_hook_postrootfs.sh sets up the Spark session instead.
sed -i "s/^livesys_session=.*/livesys_session=/" /etc/sysconfig/livesys
systemctl enable livesys.service livesys-late.service

"$SCRIPT_DIR/titanoboa_hook_postrootfs.sh"

# image-builder needs gcdx64.efi, and expects the EFI directory in /boot/efi
dnf install -y grub2-efi-x64-cdboot
mkdir -p /boot/efi
cp -av /usr/lib/efi/*/*/EFI /boot/efi/
cp -v /boot/efi/EFI/fedora/grubx64.efi /boot/efi/EFI/BOOT/fbx64.efi

rm -f /etc/localtime
systemd-firstboot --timezone UTC

# The live system's / is an overlay under /run; give ostree a bigger /var/tmp while installing
rm -rf /var/tmp
mkdir /var/tmp
cat >/etc/systemd/system/var-tmp.mount <<'EOF'
[Unit]
Description=Larger tmpfs for /var/tmp on live system

[Mount]
What=tmpfs
Where=/var/tmp
Type=tmpfs
Options=size=50%%,nr_inodes=1m,x-systemd.graceful-option=usrquota

[Install]
WantedBy=local-fs.target
EOF
systemctl enable var-tmp.mount

# Keep the Flatpaks read-only in the live session so the copy onto disk is clean
cat >/etc/systemd/system/var-lib-flatpak.mount <<'EOF'
[Mount]
Type=none
What=/var/lib/flatpak
Where=/var/lib/flatpak
Options=bind,ro

[Install]
WantedBy=multi-user.target
EOF
systemctl enable var-lib-flatpak.mount

# systemd-tmpfiles fails to label the install target when /mnt is a symlink
rm /mnt
mkdir /mnt

mkdir -p /usr/lib/bootc-image-builder
cp /src/iso.yaml /usr/lib/bootc-image-builder/iso.yaml

# Spark Install replaces Firefox and yad: neither may be on the ISO. The hook removes Firefox; this
# checks the image as built.
for pkg in firefox yad; do
    if rpm -q "$pkg" >/dev/null 2>&1; then echo "::error::$pkg is on the ISO"; exit 1; fi
done

dnf clean all
