#!/usr/bin/env bash
# The SparkOS look (Phase 3), from power-on to the desktop: the boot splash (Plymouth), the
# fonts, the logo icon, the wallpaper and os-release's logo and links.
# Static files (colour scheme, Plymouth theme, /etc/xdg defaults) come from files/system. This
# script renders the images from the SparkOS bot (files/sparkos-theme, a copy of
# branding/sparkos-bot.svg; bot.gif there is its animation, from tools/make-splash-animation.py),
# installs the fonts from files/sparkos-theme/fonts, and rebuilds the initramfs so the boot splash
# is in it.
set -oue pipefail

SRC="${CONFIG_DIRECTORY:-/tmp/files}/sparkos-theme"
BOT="$SRC/sparkos-bot.svg"
test -f "$BOT" || { echo "missing $BOT"; exit 1; }
WORK=$(mktemp -d)

# --- tools to render the SVG (removed again at the end)
dnf -y install --setopt=install_weak_deps=False librsvg2-tools
render() { rsvg-convert -w "$2" -h "$2" -o "$3" "$1"; }

# --- fonts: Inter (Fedora package, from the recipe) and Chakra Petch, kept in this repo at
# files/sparkos-theme/fonts (SIL Open Font License, OFL.txt next to it; from google/fonts commit
# e774067705989f0bcb5e32eb0e8f76c24d679f92). No download: the checksums catch a damaged copy.
FDIR=/usr/share/fonts/chakra-petch
mkdir -p "$FDIR"
while read -r sum name; do
  install -m 0644 "$SRC/fonts/$name" "$FDIR/$name"
  echo "$sum  $FDIR/$name" | sha256sum -c -
done <<'EOF'
d480f4f97405fac3600652e2e14fd0b14339031c0af4da11582994878f04d919 ChakraPetch-Medium.ttf
45264de3204ddbd5fb3e14a2402acd5c630d16650ae5fc221d2c52da46a6734b ChakraPetch-SemiBold.ttf
65fbf76d95651697275e19db4d717c0e95a789ddd3476478b05292104db278a0 ChakraPetch-Bold.ttf
13831d02389d917d22fcfa6c79f98f8acbf61d230add0e73a4d4dc5f3bfb9e56 OFL.txt
EOF
fc-cache -f
# (read the list once: `fc-list | grep -q` fails under pipefail when grep stops early)
FAMILIES=$(fc-list : family | tr ',' '\n' | sort -u)
echo "--- font families: $(grep -E '^(Inter|Chakra|Cascadia)' <<<"$FAMILIES" | tr '\n' ' ')"
grep -qx "Chakra Petch" <<<"$FAMILIES" || { echo "Chakra Petch not found by fontconfig"; exit 1; }
grep -qx "Inter" <<<"$FAMILIES" || { echo "Inter not found by fontconfig"; exit 1; }
CHAKRA_BOLD="$FDIR/ChakraPetch-Bold.ttf"

# --- the logo as an icon, for the launcher, About This System and os-release (LOGO=sparkos)
for s in 16 22 24 32 48 64 96 128 256 512; do
  d="/usr/share/icons/hicolor/${s}x${s}/apps"
  mkdir -p "$d"
  render "$BOT" "$s" "$d/sparkos.png"
done
render "$BOT" 256 /usr/share/pixmaps/sparkos-logo.png
gtk-update-icon-cache -f -t /usr/share/icons/hicolor 2>/dev/null || true

# --- wallpapers: dark and light fields, with and without the slipped magenta/cyan scan line
# (positions from the approved 1440x900 mockup, scaled by height: x2.4)
BOT_CALM="$SRC/sparkos-bot-calm.svg"
test -f "$BOT_CALM" || { echo "missing $BOT_CALM"; exit 1; }
# Glitch Off removes the channel slip everywhere: the calm bot must not hold either channel colour
if grep -qiE '#ff2e88|#22d8ff|filter=' "$BOT_CALM"; then echo "$BOT_CALM still has the channel slip"; exit 1; fi
render "$BOT" 1488 "$WORK/bot-wall.png"
render "$BOT_CALM" 1488 "$WORK/bot-wall-calm.png"
# make_wall NAME FIELD BOT_PNG BOT_ALPHA SCAN_LINE(1|0)
make_wall() {
  local name="$1" bg="$2" botpng="$3" alpha="$4" line="$5"
  local dir="/usr/share/wallpapers/$name"
  local imgs="$dir/contents/images"
  mkdir -p "$imgs"
  local draw=()
  if [ "$line" = "1" ]; then
    draw=(-fill 'rgba(255,46,136,0.35)' -draw 'rectangle 0,1469 3839,1471'
          -fill 'rgba(34,216,255,0.35)' -draw 'rectangle 0,1476 3839,1478')
  fi
  magick -size 3840x2160 "xc:$bg" \
    \( "$botpng" -alpha on -channel A -evaluate multiply "$alpha" +channel \) \
    -gravity southeast -geometry +144+96 -composite -gravity northwest \
    "${draw[@]}" "$imgs/3840x2160.png"
  magick "$imgs/3840x2160.png" -resize 1920x1080 "$imgs/1920x1080.png"
  magick "$imgs/3840x2160.png" -resize 400x225 "$dir/contents/screenshot.png"
}
make_wall SparkOS '#0a0919' "$WORK/bot-wall.png" 0.13 1
make_wall SparkOS-Calm '#0a0919' "$WORK/bot-wall-calm.png" 0.13 0
make_wall SparkOS-Light '#f3f5f7' "$WORK/bot-wall.png" 0.13 1
make_wall SparkOS-Light-Calm '#f3f5f7' "$WORK/bot-wall-calm.png" 0.13 0

# --- boot splash (Plymouth): the bot hammering the anvil over the spaced wordmark, with the
# magenta/cyan slip, on every screen
PLY=/usr/share/plymouth/themes/sparkos
word() { magick -background none -fill "$1" -font "$CHAKRA_BOLD" -pointsize 34 -kerning 11 label:SPARKOS "$2"; }
word '#f1efff' "$WORK/w.png"
word '#ff2e88' "$WORK/wa.png"
word '#22d8ff' "$WORK/wb.png"
magick \
  \( "$WORK/wb.png" -alpha on -channel A -evaluate multiply 0.9 +channel -repage +0+0 \) \
  \( "$WORK/wa.png" -alpha on -channel A -evaluate multiply 0.9 +channel -repage +6+0 \) \
  \( "$WORK/w.png" -repage +3+0 \) \
  -background none -layers merge +repage "$WORK/wordmark.png"
# Plymouth's two-step plugin loops "throbber" frames and always plays the whole set in 2.0 s,
# however many frames there are (THROBBER_DURATION in plymouth's ply-throbber.c). So one loop is
# one hammer blow from the bot's animation (bot.gif, 25 fps): the hammer held up for
# 21 frames, then GIF frames 25-53 (raised, the blow with its sparks, the rebound, raised again).
# 50 frames x 0.04 s = 2.0 s, the GIF's own speed.
magick "$SRC/bot.gif" -coalesce -resize 240x240 "$WORK/gif-%03d.png"
test -s "$WORK/gif-053.png" || { echo "bot.gif is shorter than the boot splash loop needs"; exit 1; }
n=0
for i in $(printf '25 %.0s' $(seq 21)) $(seq 25 53); do
  n=$((n + 1))
  magick "$WORK/gif-$(printf %03d "$i").png" -background none -gravity center \
    \( -size 1x26 xc:none \) "$WORK/wordmark.png" -append +repage "$PLY/throbber-$(printf %04d "$n").png"
done
test "$n" -eq 50
# Password and dialog pieces (for encrypted disks) from Fedora's spinner theme
for f in bullet.png entry.png lock.png capslock.png keyboard.png keymap-render.png; do
  if [ -f "/usr/share/plymouth/themes/spinner/$f" ]; then cp "/usr/share/plymouth/themes/spinner/$f" "$PLY/"; fi
done
# Do not draw the splash on simpledrm (the firmware framebuffer). On an AMD PC amdgpu loads in the
# initramfs a few seconds after Plymouth starts and takes the screen over from simpledrm: the
# journal of a real boot shows plymouth-start at 3.5 s, amdgpu initialising at 6.0 s and taking
# fb0 at 8.9 s. The splash sat on the device that was then removed, so the screen went black
# until the console showed through (and in the VM, with virtio-gpu, the same handoff gave black
# then boot text). With UseSimpledrmNoLuks=0 Plymouth waits for the real GPU driver (up to
# DeviceTimeout, then falls back to simpledrm) and draws once, on the device that stays.
mkdir -p /etc/plymouth
printf '[Daemon]\nTheme=sparkos\nShowDelay=0\nDeviceTimeout=15\nUseSimpledrm=0\nUseSimpledrmNoLuks=0\n' > /etc/plymouth/plymouthd.conf

# --- os-release: the SparkOS logo and SparkOS's own links
sed -i \
  -e 's/^LOGO=.*/LOGO=sparkos/' \
  -e 's|^DOCUMENTATION_URL=.*|DOCUMENTATION_URL="https://github.com/Wolklaw/sparkos/tree/main/docs"|' \
  -e 's|^SUPPORT_URL=.*|SUPPORT_URL="https://github.com/Wolklaw/sparkos/issues"|' \
  /usr/lib/os-release
grep -q '^LOGO=sparkos$' /usr/lib/os-release

# --- rebuild the initramfs so it carries the SparkOS boot splash (and its fonts)
KVER=$(find /usr/lib/modules -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | sort -V | tail -1)
test -n "$KVER"
export DRACUT_NO_XATTR=1
# Upgrade again before dracut. Steps after packages.sh install more packages and can pull a newer
# library without the rest of its build (see packages.sh: libzstd 1.6.0 with the zstd 1.5.7
# command broke dracut, which packs the initramfs with zstd). Then check zstd runs.
dnf -y upgrade --exclude='kernel*'
echo ok | zstd -q > /dev/null
# dracut copies the groups and users that udev rules name (GROUP="kvm", OWNER=...) from /etc/group
# and /etc/passwd. In an image most of them live in /usr/lib/group and /usr/lib/passwd
# (nss-altfiles), so the initramfs lacked audio, disk, kvm, video, render, utmp... and every boot
# logged "Failed to resolve group" errors. Give dracut the full lists, then put the files back.
cp -a /etc/group "$WORK/group.orig"
cp -a /etc/passwd "$WORK/passwd.orig"
awk -F: 'NR==FNR { seen[$1] = 1; next } !seen[$1]' /etc/group /usr/lib/group >> /etc/group
awk -F: 'NR==FNR { seen[$1] = 1; next } !seen[$1]' /etc/passwd /usr/lib/passwd >> /etc/passwd
dracut_status=0
dracut --no-hostonly --kver "$KVER" --reproducible --zstd -v --add ostree --force \
  "/usr/lib/modules/$KVER/initramfs.img" > "$WORK/dracut.log" 2>&1 || dracut_status=$?
cp -a "$WORK/group.orig" /etc/group
cp -a "$WORK/passwd.orig" /etc/passwd
[ "$dracut_status" = 0 ] || { tail -40 "$WORK/dracut.log"; exit 1; }
for g in audio disk kvm video render utmp; do
  lsinitrd -f etc/group "/usr/lib/modules/$KVER/initramfs.img" | grep -q "^$g:" \
    || { echo "initramfs /etc/group lacks $g"; exit 1; }
done
chmod 0600 "/usr/lib/modules/$KVER/initramfs.img"
lsinitrd "/usr/lib/modules/$KVER/initramfs.img" > "$WORK/initrd.txt"
grep -q 'plymouth/themes/sparkos/throbber-0050.png' "$WORK/initrd.txt" || { echo "SparkOS boot splash is not in the initramfs"; exit 1; }
grep -q 'Theme=sparkos' <(lsinitrd -f etc/plymouth/plymouthd.conf "/usr/lib/modules/$KVER/initramfs.img") \
  || { echo "initramfs plymouthd.conf does not select sparkos"; exit 1; }
grep -q 'UseSimpledrmNoLuks=0' <(lsinitrd -f etc/plymouth/plymouthd.conf "/usr/lib/modules/$KVER/initramfs.img") \
  || { echo "initramfs plymouthd.conf still lets the splash start on simpledrm"; exit 1; }

# --- shared SparkOS Python modules (palettes, a11y, Tk widgets) for scripts outside an app package
COMMON_SRC="${CONFIG_DIRECTORY:-/tmp/files}/spark-common"
install -d -m 0755 /usr/share/spark/common
for f in palettes.py a11y.py shared_widgets.py; do
  install -m 0644 "$COMMON_SRC/$f" "/usr/share/spark/common/$f"
done

# --- the SparkOS GTK themes (dark/light x glitch/calm), made from the GTK 3 and GTK 4 in the
# image (Spark colours, 3px corners), and the GTK defaults that pick SparkOS
# (glib-2.0/schemas/zz-sparkos.gschema.override)
for t in SparkOS SparkOS-Calm SparkOS-Light SparkOS-Light-Calm; do
  rm -rf "/usr/share/themes/$t"
done
python3 "$SRC/make-gtk-theme.py" /usr/share/themes/SparkOS
python3 "$SRC/make-gtk-theme.py" /usr/share/themes/SparkOS-Calm --calm
python3 "$SRC/make-gtk-theme.py" /usr/share/themes/SparkOS-Light --light
python3 "$SRC/make-gtk-theme.py" /usr/share/themes/SparkOS-Light-Calm --light --calm
glib-compile-schemas /usr/share/glib-2.0/schemas
test "$(GSETTINGS_BACKEND=memory gsettings get org.gnome.desktop.interface gtk-theme)" = "'SparkOS'" \
  || { echo "the SparkOS GTK theme is not the default"; exit 1; }

# --- clean up
dnf -y remove librsvg2-tools
rm -rf "$WORK"

# --- check every piece is in place
for f in \
  /usr/share/color-schemes/SparkOS.colors /usr/share/color-schemes/SparkOSLight.colors \
  /usr/share/spark/common/palettes.py /usr/share/spark/common/a11y.py /usr/share/spark/common/shared_widgets.py \
  /usr/share/wallpapers/SparkOS/contents/images/3840x2160.png \
  /usr/share/wallpapers/SparkOS-Calm/contents/images/3840x2160.png \
  /usr/share/wallpapers/SparkOS-Light/contents/images/3840x2160.png \
  /usr/share/wallpapers/SparkOS-Light-Calm/contents/images/3840x2160.png \
  /usr/share/wallpapers/SparkOS/metadata.json \
  "$PLY/sparkos.plymouth" "$PLY/throbber-0001.png" "$PLY/throbber-0050.png" \
  /usr/share/icons/hicolor/256x256/apps/sparkos.png /usr/share/pixmaps/sparkos-logo.png \
  /usr/share/themes/SparkOS/gtk-3.0/gtk.css /usr/share/themes/SparkOS/gtk-4.0/gtk.css \
  /usr/share/themes/SparkOS-Calm/gtk-3.0/gtk.css /usr/share/themes/SparkOS-Calm/gtk-4.0/gtk.css \
  /usr/share/themes/SparkOS-Light/gtk-3.0/gtk.css /usr/share/themes/SparkOS-Light/gtk-4.0/gtk.css \
  /usr/share/themes/SparkOS-Light-Calm/gtk-3.0/gtk.css /usr/share/themes/SparkOS-Light-Calm/gtk-4.0/gtk.css; do
  test -s "$f" || { echo "missing $f"; exit 1; }
done
echo "SparkOS look installed (kernel $KVER)."
