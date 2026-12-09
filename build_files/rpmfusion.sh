#!/usr/bin/bash
# Adds an RPM Fusion repository to the image being built.
#
#   rpmfusion.sh free       full FFmpeg, Mesa's video decode, v4l2loopback
#   rpmfusion.sh nonfree    unrar, Nvidia's driver
#
# It installs RPM Fusion's own rpmfusion-<which>-release package, out of their repository for the
# base's Fedora. dnf checks its signature with the key in Fedora's distribution-gpg-keys (part of
# the base), which it doesn't do for a package given as a URL.
#
# Rawhide (the weekly trial build, fedora-next.yml) has its own RPM Fusion repository: there is
# nothing under the next Fedora's number until RPM Fusion branches it. Only a base that says it is
# Rawhide gets that one, so a released Fedora can never end up with Rawhide's packages.
set -euo pipefail

which=${1:?free or nonfree}
case "$which" in
  free | nonfree) ;;
  *) echo "rpmfusion.sh: unknown repository '$which' (free or nonfree)" >&2; exit 1 ;;
esac

release=$(rpm -E %fedora)
product=$(. /etc/os-release && echo "${REDHAT_BUGZILLA_PRODUCT_VERSION:-}")
[ "$product" != rawhide ] || release=rawhide

key=/usr/share/distribution-gpg-keys/rpmfusion/RPM-GPG-KEY-rpmfusion-$which-fedora-$release
[ -s "$key" ] || { echo "rpmfusion.sh: the base has no $key (package distribution-gpg-keys)" >&2; exit 1; }

repo=/etc/yum.repos.d/sparkos-rpmfusion-setup.repo
trap 'rm -f "$repo"' EXIT
cat >"$repo" <<EOF
[sparkos-rpmfusion-setup]
name=RPM Fusion $which for Fedora $release (to install its release package)
metalink=https://mirrors.rpmfusion.org/metalink?repo=$which-fedora-$release&arch=\$basearch
enabled=1
gpgcheck=1
gpgkey=file://$key
EOF
dnf -y install --from-repo=sparkos-rpmfusion-setup "rpmfusion-$which-release"
