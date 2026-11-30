#!/usr/bin/env bash
# Builds dist/GDTablet.apk with the Android SDK command-line tools and a JDK; no Gradle. Same steps as Nova's build.sh.
#   bash gd-tablet/build.sh            release build (https only, not test-only)
#   GD_DEV=1 bash gd-tablet/build.sh   dev build: http allowed and testOnly (so adb can install it and set it device owner
#                                      on an emulator). Never put the dev build on a real tablet.
# Needs the Android SDK (platform + build-tools) in $ANDROID_HOME or ~/.local/share/nova-build/sdk (reused read-only, or
# ~/.local/share/gd-tablet-build/sdk if you put one there), a JDK 11+, and python3.
# Signing: gd-tablet/keystore/gdtablet.jks + pass.txt (kept out of git); a first build makes the key itself.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
dist="$here/dist"
work="$here/build"
apk="$dist/GDTablet.apk"
[ "${GD_DEV:-}" = "1" ] && apk="$dist/GDTablet-dev.apk"

tools_home="$HOME/.local/share/gd-tablet-build"
[ -d "$tools_home/sdk" ] || tools_home="$HOME/.local/share/nova-build"
sdk="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$tools_home/sdk}}"
if [ -z "${JAVA_HOME:-}" ] && ! command -v javac >/dev/null 2>&1; then
    for j in "$HOME/.local/share/gd-tablet-build/jdk17" "$HOME/.local/share/nova-build/jdk17"; do
        [ -x "$j/bin/javac" ] && export JAVA_HOME="$j" && break
    done
fi
[ -n "${JAVA_HOME:-}" ] && export PATH="$JAVA_HOME/bin:$PATH"
for t in javac keytool python3; do
    command -v "$t" >/dev/null 2>&1 || { echo "$t not found: install a JDK (and python3), or set JAVA_HOME." >&2; exit 1; }
done

platform="$(ls -d "$sdk"/platforms/*/ 2>/dev/null | sed 's:/$::' | sort -t- -k2 -n | tail -n1)"
buildtools="$(ls -d "$sdk"/build-tools/*/ 2>/dev/null | sed 's:/$::' | sort -V | tail -n1)"
if [ -z "$platform" ] || [ -z "$buildtools" ]; then
    echo "Android SDK platform or build-tools not found under $sdk" >&2; exit 1
fi
jar="$platform/android.jar"
aapt2="$buildtools/aapt2"; zipalign="$buildtools/zipalign"; d8="$buildtools/d8"; apksigner="$buildtools/apksigner"

rm -rf "$work"
mkdir -p "$work/res" "$work/gen" "$work/classes" "$work/dex" "$dist"

# the dev build gets its own manifest: cleartext http and testOnly
manifest="$here/AndroidManifest.xml"
if [ "${GD_DEV:-}" = "1" ]; then
    manifest="$work/AndroidManifest.xml"
    sed -e 's/android:usesCleartextTraffic="false"/android:usesCleartextTraffic="true" android:testOnly="true"/' \
        "$here/AndroidManifest.xml" > "$manifest"
fi

# 1. resources and manifest
"$aapt2" compile --dir "$here/res" -o "$work/res"
"$aapt2" link -I "$jar" --manifest "$manifest" \
    --min-sdk-version 26 --target-sdk-version 34 --java "$work/gen" -o "$work/base.apk" "$work"/res/*.flat

# 2. compile the Java
mapfile -t sources < <(find "$here/src" "$work/gen" -name '*.java')
if ! log="$(javac -nowarn --release 8 -classpath "$jar" -d "$work/classes" "${sources[@]}" 2>&1)"; then
    echo "javac failed:"$'\n'"$log" >&2; exit 1
fi

# 3. dex it and put it in the package
mapfile -t classes < <(find "$work/classes" -name '*.class')
"$d8" --lib "$jar" --release --min-api 26 --output "$work/dex" "${classes[@]}"
python3 -I -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1], "a", zipfile.ZIP_DEFLATED).write(sys.argv[2], "classes.dex")' \
    "$work/base.apk" "$work/dex/classes.dex"

# 4. align and sign with this app's own key
"$zipalign" -f -p 4 "$work/base.apk" "$work/aligned.apk"
keys="${GD_KEYSTORE:-$here/keystore}"
ks="$keys/gdtablet.jks"; pass_file="$keys/pass.txt"
if [ ! -f "$ks" ]; then
    mkdir -p "$keys"
    pass="$(python3 -I -c 'import secrets; print(secrets.token_hex(10), end="")')"
    keytool -genkeypair -keystore "$ks" -storepass "$pass" -keypass "$pass" -alias gdtablet -keyalg RSA -keysize 2048 \
        -validity 36500 -dname "CN=GD Tablet, O=GD Tablet, C=CA" >/dev/null 2>&1
    printf '%s' "$pass" > "$pass_file"
    echo "Created a new signing key in $ks. Back it up: updates must use the same key."
fi
pass="$(tr -d '\r\n' < "$pass_file")"
"$apksigner" sign --ks "$ks" --ks-pass "pass:$pass" --key-pass "pass:$pass" --out "$apk" "$work/aligned.apk"
"$apksigner" verify "$apk"
rm -rf "$work"
echo "built $apk ($(( $(stat -c %s "$apk") / 1024 )) KB)"
