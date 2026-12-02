#!/usr/bin/env bash
# Builds the two crypt32.dll files (64 and 32-bit) that make "Spark Proton": UMU-Proton with
# the certificate-chain fix Wine got in 11.6, so Warcraft III: Reforged gets past "Please check
# your VPN" (its ClientSdk.dll asks for a chain engine with the full, 88-byte Windows 8
# CERT_CHAIN_ENGINE_CONFIG; Proton 11's Wine only knows the 80-byte Windows 7 one and refuses
# it with E_INVALIDARG). test/chain-engine-test.c checks it. Spark Games builds the runner itself from
# the user's own UMU-Proton and these two files; sparkgames/proton.py pins the archive.
# .github/workflows/spark-proton-build.yml runs this twice, compares and publishes the archive.
#
# Run as root in Valve's pinned Steam Runtime 4 SDK container (the one UMU-Proton is built in):
#   bash build.sh OUTDIR              build; leaves OUTDIR/<name>.tar.xz and OUTDIR/build-info.txt
#   bash build.sh --unpatched OUTDIR  same source and flags without the patches: its DLLs must
#                                     match the ones UMU-Proton ships (pe-compare.py: every byte
#                                     but the build id GUID and the PE checksum)
#   bash build.sh --name              print the archive's name, e.g. spark-proton-crypt32-11.0-2e-1
#   bash build.sh --tag               print the release tag (same as the name)
#
# The source is Valve's Wine at the exact commit UMU-Proton $UMU_VERSION was built from, the
# patches are WineHQ's (patches/0001-0004, from Wine 11.6) plus ours (0005), and the compiler
# flags, SOURCE_DATE_EPOCH and strip step are Proton's own, so nothing but the fix differs.
#
# For a new UMU-Proton: set UMU_VERSION, WINE_COMMIT (the wine submodule of that tag),
# PROTON_EPOCH (Time/Date of its i386-windows/crypt32.dll, as a Unix time; not the "version"
# file's number, which is taken later), reset BUILD to 1, check the --unpatched
# build matches its DLLs, run the workflow, then pin the archive in sparkgames/proton.py.
set -euo pipefail

UMU_VERSION=11.0-2e
WINE_REPO=https://github.com/ValveSoftware/wine.git
WINE_COMMIT=e60892cc2398b0a83c332a2078c7b85e47bdb42b
PROTON_EPOCH=1795031570   # Proton's SOURCE_DATE_EPOCH: the i386 PE files' time stamp (objdump -p);
                          # its x86_64 Wine build uses this minus 10
BUILD=1
SDK_IMAGE=registry.gitlab.steamos.cloud/proton/steamrt4/sdk/x86_64:4.0.20260331.220802-0

NAME="spark-proton-crypt32-$UMU_VERSION-$BUILD"
HERE=$(cd "$(dirname "$0")" && pwd)
patched=1
case "${1:-}" in
  --name|--tag) echo "$NAME"; exit 0 ;;
  --image) echo "$SDK_IMAGE"; exit 0 ;;
  --unpatched) patched=0; NAME="$NAME-unpatched"; shift ;;
esac
case "${1:-}" in
  ''|-*) echo "usage: bash build.sh [--unpatched] OUTDIR | --name | --tag | --image" >&2; exit 2 ;;
esac
OUT=$(mkdir -p "$1" && cd "$1" && pwd)
[ "$(id -u)" = 0 ] || { echo "run as root in the build container" >&2; exit 2; }
grep -q 'steamrt' /etc/os-release || { echo "expected Valve's Steam Runtime SDK" >&2; exit 2; }
step() { echo; echo "=== $*"; }

step "Source: $WINE_REPO at $WINE_COMMIT (UMU-Proton $UMU_VERSION)"
mkdir -p /build
find /build -mindepth 1 -delete     # empty it, not remove it: it may be a mount point
mkdir /build/src-wine
cd /build/src-wine
git init -q
git fetch -q --depth 1 "$WINE_REPO" "$WINE_COMMIT"
git -c advice.detachedHead=false checkout -q FETCH_HEAD
[ "$(git rev-parse HEAD)" = "$WINE_COMMIT" ] || { echo "wrong commit"; exit 1; }
if [ "$patched" = 1 ]; then
  for p in "$HERE"/patches/*.patch; do
    echo "applying ${p##*/}"
    git apply --whitespace=nowarn "$p"
  done
fi

# What Proton's own build does to a fresh checkout before configure (make/rules-source.mk)
step "autoreconf, make_requests, make_vulkan, make_specfiles"
autoreconf -fi > /build/autoreconf.log 2>&1 || { tail -30 /build/autoreconf.log; exit 1; }
tools/make_requests
XDG_CACHE_HOME=/build/cache dlls/winevulkan/make_vulkan -x vk.xml -X video.xml
tools/make_specfiles || true    # Proton ignores its failure too
rm -rf autom4te.cache

# Proton's settings for its x86_64 Wine build (Makefile.in, make/rules-autoconf.mk)
# Proton configures Wine once per arch; i386 PE files come from its i386 build (epoch as is),
# x86_64 ones from the x86_64 build (epoch - 10). Same flags for the PE side, so one configure
# here, and the epoch is set per DLL at make time.
declare -A EPOCH=([i386]=$PROTON_EPOCH [x86_64]=$((PROTON_EPOCH - 10)))
export SOURCE_DATE_EPOCH=${EPOCH[x86_64]} TZ=UTC LC_ALL=C.UTF-8
COMMON="-O2 -fwrapv -fno-strict-aliasing -ggdb -ffunction-sections -fdata-sections -fno-omit-frame-pointer"
COMMON+=" -ffile-prefix-map=/build/src-wine=. -Wl,--exclude-libs=libstdc++.a"
WINE_CFLAGS="-Wno-discarded-qualifiers"
X64="$WINE_CFLAGS -mcmodel=small -march=nocona -mtune=core-avx2 -mfpmath=sse $COMMON"
X86="$WINE_CFLAGS -mstackrealign -march=nocona -mtune=core-avx2 -mfpmath=sse $COMMON"
CONFIGURE=(--enable-werror --with-mingw=gcc --disable-tests --enable-archs=x86_64,i386 --enable-win64
           --host=x86_64-linux-gnu
           "CFLAGS=$X64" "CROSSCFLAGS=$X64" "x86_64_CFLAGS=$X64" "i386_CFLAGS=$X86"
           "CC=x86_64-linux-gnu-gcc" "x86_64_CC=x86_64-w64-mingw32-gcc" "i386_CC=i686-w64-mingw32-gcc")

step "configure"
# Relative source path, laid out like Proton's build tree: the DLLs embed "../src-wine/..."
mkdir -p /build/obj-wine && cd /build/obj-wine
../src-wine/configure "${CONFIGURE[@]}" > configure.log 2>&1 || { tail -50 configure.log; exit 1; }

step "make crypt32 ($(nproc) threads)"
start=$(date +%s)
DLLS=(dlls/crypt32/x86_64-windows/crypt32.dll dlls/crypt32/i386-windows/crypt32.dll)
for d in "${DLLS[@]}"; do
  arch=$(basename "$(dirname "$d")"); arch=${arch%-windows}
  SOURCE_DATE_EPOCH=${EPOCH[$arch]} make -j"$(nproc)" "$d" >> make.log 2>&1 \
    || { grep -E -B5 -A5 'error|Error' make.log | tail -80; exit 1; }
done
make_seconds=$(( $(date +%s) - start ))
echo "built in $((make_seconds / 60)) min $((make_seconds % 60)) s"

# Proton's dist step (make/rules-common.mk): strip debug info and reset .text's flags
step "strip, archive"
rm -rf "/build/$NAME" && mkdir -p "/build/$NAME/x86_64-windows" "/build/$NAME/i386-windows"
for d in "${DLLS[@]}"; do
  arch=$(basename "$(dirname "$d")")
  objcopy -p --strip-debug --set-section-flags .text=contents,alloc,load,readonly,code \
    "$d" "/build/$NAME/$arch/crypt32.dll"
done
if [ "$patched" = 1 ]; then
  mkdir "/build/$NAME/patches" && cp "$HERE"/patches/*.patch "/build/$NAME/patches/"
fi
(cd "/build/$NAME" && find . -type f ! -name sha256sums.txt -printf '%P\n' | sort | xargs sha256sum) \
  > "/build/sha256sums.inner" && mv /build/sha256sums.inner "/build/$NAME/sha256sums.txt"
find "/build/$NAME" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
tar -C /build --sort=name --mtime="@$SOURCE_DATE_EPOCH" --clamp-mtime --owner=0 --group=0 \
    --numeric-owner --mode='u+w,go-w' --format=gnu -cf - "$NAME" | xz -9 -T1 > "$OUT/$NAME.tar.xz"
sha256=$(sha256sum "$OUT/$NAME.tar.xz" | cut -d' ' -f1)
bytes=$(stat -c %s "$OUT/$NAME.tar.xz")

step "build info"
{
  echo "$NAME.tar.xz"
  echo "sha256: $sha256"
  echo "bytes: $bytes"
  echo
  echo "crypt32.dll for UMU-Proton $UMU_VERSION"
  echo "source: $WINE_REPO $WINE_COMMIT"
  if [ "$patched" = 1 ]; then echo "patches:"; (cd "$HERE/patches" && sha256sum *.patch | sed 's/^/  /')
  else echo "patches: none (reference build)"; fi
  echo "SOURCE_DATE_EPOCH: i386 ${EPOCH[i386]}, x86_64 ${EPOCH[x86_64]}"
  echo "container: $SDK_IMAGE"
  echo "gcc: $(gcc -dumpfullversion), mingw: $(x86_64-w64-mingw32-gcc -dumpfullversion)"
  echo "configure: ${CONFIGURE[*]}"
  echo "make: $make_seconds s on $(nproc) threads"
  echo
  echo "files:"
  sed 's/^/  /' "/build/$NAME/sha256sums.txt"
} > "$OUT/build-info.txt"
echo "$sha256  $NAME.tar.xz" > "$OUT/sha256sums.txt"
cat "$OUT/build-info.txt"
