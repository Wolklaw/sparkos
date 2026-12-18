#!/usr/bin/env bash
# SuperNova (Wolklaw's coding-agent app), an optional app like the spark-* ones, but its source is a release on
# https://github.com/Wolklaw/nova-releases instead of a files/spark-* folder. The release is pinned in
# files/nova/release.json (version, url, sha256); bump it by hand when a release is worth shipping in the image.
#
# This downloads the pinned tarball, stops the build unless its SHA-256 matches, unpacks it read-only into
# /usr/share/spark-store/sources/nova (Spark Welcome and Spark Store install it from there for one user with its
# install.sh --user), puts its spark-app.json and icon where Spark Store reads Spark apps, and installs the system
# libraries it needs (install.sh --deps-only, dnf). Nothing goes in /usr/bin or the menu. SuperNova updates itself
# after that ("updates": "self"), so Spark Store never puts this copy back over a newer one.
#
# Tests (files/nova/tests) set NOVA_ROOT (a folder standing in for /), NOVA_PIN, NOVA_TARBALL (a local file instead of
# the download) and get no dnf: the fake installer only prints.
set -euo pipefail

ROOT=${NOVA_ROOT:-}
PIN=${NOVA_PIN:-${CONFIG_DIRECTORY:-/tmp/files}/nova/release.json}
DEST=$ROOT/usr/share/spark-store/sources/nova
STORE=$ROOT/usr/lib/spark-store/spark-apps/nova

die() { echo "nova.sh: $*" >&2; exit 1; }

[ -f "$PIN" ] || die "no pin at $PIN"
read -r version url sha < <(python3 -I -c '
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
print(d["version"], d["url"], d["sha256"])' "$PIN") || die "can't read $PIN"
[[ $sha =~ ^[0-9a-f]{64}$ ]] || die "the pin's sha256 isn't a SHA-256: $sha"

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
tarball=$work/nova-linux-$version.tar.gz
if [ -n "${NOVA_TARBALL:-}" ]; then
  cp "$NOVA_TARBALL" "$tarball"
else
  curl -fsSL --retry 3 -o "$tarball" "$url" || die "couldn't download $url"
fi
echo "$sha  $tarball" | sha256sum -c --quiet - >/dev/null 2>&1 \
  || die "checksum mismatch: $url isn't the release pinned in $PIN"

# Only plain files and folders, all under nova-<version>/: no absolute paths, no .., no links
python3 -I - "$tarball" "$work/unpacked" "nova-$version" <<'EOF' || exit 1
import sys, tarfile
from pathlib import PurePosixPath
path, out, top = sys.argv[1:]
with tarfile.open(path) as tar:
    for m in tar.getmembers():
        parts = PurePosixPath(m.name).parts
        if not (m.isfile() or m.isdir()) or m.name.startswith("/") or ".." in parts or not parts or parts[0] != top:
            sys.exit(f"nova.sh: unsafe or unexpected entry in the tarball: {m.name}")
    tar.extractall(out, filter="data")
EOF
src=$work/unpacked/nova-$version
[ -f "$src/install.sh" ] && [ -f "$src/spark-app.json" ] || die "the tarball has no install.sh or spark-app.json"

icon=$(python3 -I - "$src/spark-app.json" "$version" <<'EOF'
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
if d.get("version") != sys.argv[2]:
    sys.exit(f"nova.sh: spark-app.json says version {d.get('version')}, the pin says {sys.argv[2]}")
if d.get("updates") != "self":
    sys.exit('nova.sh: spark-app.json must say "updates": "self", or Spark Store would roll SuperNova back')
print(d.get("icon") or "")
EOF
) || exit 1

rm -rf "$DEST"
install -d -m 0755 "$(dirname "$DEST")"
mv "$src" "$DEST"
chmod -R u=rwX,go=rX "$DEST"
chmod 0755 "$DEST/install.sh"
[ ! -f "$DEST/linux/install.sh" ] || chmod 0755 "$DEST/linux/install.sh"

install -Dm 0644 "$DEST/spark-app.json" "$STORE/spark-app.json"
if [ -n "$icon" ] && [ -f "$DEST/$icon" ]; then
  install -Dm 0644 "$DEST/$icon" "$STORE/icon.png"
fi

bash "$DEST/install.sh" --deps-only

test ! -e "$ROOT/usr/bin/nova" || die "/usr/bin/nova exists: SuperNova must stay optional"
test ! -e "$ROOT/usr/share/applications/dev.wolklaw.Nova.desktop" || die "SuperNova is in the menu for everyone"
echo "SuperNova $version: source in $DEST ($(du -sk "$DEST" | cut -f1) KB), installed for a user from Spark Welcome or Spark Store"
