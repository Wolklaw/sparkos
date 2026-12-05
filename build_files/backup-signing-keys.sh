#!/usr/bin/bash
# Makes one encrypted backup of SparkOS's private signing keys (docs/signing-keys.md). Run it on
# your own PC, not in CI.
#
#   build_files/backup-signing-keys.sh OUTPUT.tar.gpg KEYFILE [KEYFILE...]
#
# Packs the key files into a tar archive and encrypts it with gpg (AES-256, a passphrase gpg asks
# for twice). Nothing unencrypted is written to disk. Checks the result can be read back before it
# says done. Keep the passphrase apart from the file, and make two copies on two different media.
#
# Read it back:   gpg -d OUTPUT.tar.gpg | tar -tv          (list)
#                 gpg -d OUTPUT.tar.gpg | tar -x -C FOLDER  (restore)
set -euo pipefail

die() { echo "backup-signing-keys: $*" >&2; exit 1; }

[ $# -ge 2 ] || die "usage: $0 OUTPUT.tar.gpg KEYFILE [KEYFILE...]"
out=$1; shift
case "$out" in *.gpg) ;; *) die "the output name should end in .gpg (it is encrypted)" ;; esac
[ ! -e "$out" ] || die "$out exists; not overwriting it"
command -v gpg >/dev/null || die "needs gpg"

out_dir=$(cd "$(dirname "$out")" && pwd -P) || die "no folder for $out"
for k in "$@"; do
  [ -f "$k" ] && [ -r "$k" ] || die "can't read $k"
  key_dir=$(cd "$(dirname "$k")" && pwd -P)
  # A backup next to the key it protects is lost with it
  [ "$key_dir" != "$out_dir" ] || die "$out is in the same folder as $k; write the backup to another drive"
done

umask 077
# tar stores each key under its own name only, so a restore doesn't recreate the source paths
args=()
for k in "$@"; do args+=(-C "$(cd "$(dirname "$k")" && pwd -P)" "$(basename "$k")"); done

echo "Encrypting $# file(s) into $out. gpg asks for a passphrase twice."
tar -c "${args[@]}" | gpg --symmetric --cipher-algo AES256 --s2k-digest-algo SHA512 \
  --s2k-count 65011712 --no-symkey-cache --output "$out"

echo "Checking it reads back (gpg asks for the passphrase once more)."
listed=$(gpg --decrypt --no-symkey-cache --quiet "$out" | tar -t) \
  || { rm -f "$out"; die "the backup didn't read back; removed it"; }
for k in "$@"; do
  grep -qxF "$(basename "$k")" <<<"$listed" || { rm -f "$out"; die "$(basename "$k") is missing from the backup; removed it"; }
done
echo "Done: $out holds $(wc -l <<<"$listed") file(s). Keep a second copy on another drive."
