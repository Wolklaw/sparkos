#!/usr/bin/bash
# Containerfile stage portal-build: Fedora's own xdg-desktop-portal-wlr (the screen-share portal
# under the Spark compositor), rebuilt from Fedora's source package with SparkOS's fixes in
# build_files/patches/xdg-desktop-portal-wlr-*.patch. Step 4 (packages.sh) installs the result
# instead of Fedora's build. The release gets ".spark1" after Fedora's, so `rpm -q` shows which
# one an image has.
#
# The fix (xdg-desktop-portal-wlr-retry-timer.patch): closing a screen share crashed the portal
# with SIGSEGV in pwr_handle_stream_state_changed. xdpw_screencast_instance_destroy frees all the
# cast's timers, the process retry timer among them, but keeps the pointer to it; the stream
# disconnect that follows fires the state change handler, which frees that timer a second time.
# Not fixed in 0.9.0, the latest release (2026-12-02). When Fedora ships a version with the fix,
# the patch stops applying and this stage fails: then remove the patch, this stage and the
# portal-rpms mount, and install Fedora's package again.
set -euo pipefail

dnf -y --setopt=install_weak_deps=False install rpm-build dnf5-plugins

work=/tmp/portal-wlr
mkdir -p "$work"
cd "$work"
dnf -y download --source xdg-desktop-portal-wlr
top="$work/rpmbuild"
rpm -i --define "_topdir $top" xdg-desktop-portal-wlr-*.src.rpm
spec="$top/SPECS/xdg-desktop-portal-wlr.spec"

# Fedora's spec unpacks with %autosetup -p1, which applies every Patch line in order.
grep -q '^%autosetup -p1' "$spec"
n=9000
for p in /tmp/build_files/patches/xdg-desktop-portal-wlr-*.patch; do
  cp "$p" "$top/SOURCES/"
  sed -i "/^Source0:/a Patch$n: $(basename "$p")" "$spec"
  n=$((n + 1))
done

dnf -y builddep "$spec"
rpmbuild -bb --define "_topdir $top" --define "dist $(rpm -E %dist).spark1" "$spec"

mkdir -p /rpms
find "$top/RPMS" -name 'xdg-desktop-portal-wlr-[0-9]*.rpm' -exec cp {} /rpms/ \;
ls /rpms/*.spark1.*.rpm
