#!/usr/bin/bash
# Containerfile step 4: packages, on Fedora's atomic desktop base (base-atomic: no desktop).
#
# First what Fedora Kinoite brought when SparkOS was built on it (2026-11-23 to 2026-11-26)
# that SparkOS uses, then what Bazzite brought before that (ImageMagick, printing, scanning, the
# gaming layer, device rules, everyday tools, umu-run, tuning), and full video playback from
# RPM Fusion free. Then SparkOS's own list.
set -euo pipefail

dnf_install() { dnf -y --setopt=install_weak_deps=True install "$@"; }

dnf -y makecache

# Bring the base image up to Fedora's updates before anything else. base-atomic is rebuilt less
# often than updates land, and installing a package that needs a newer library upgrades that
# library alone and leaves the packages built with it behind. On 2026-11-27 that left libzstd
# 1.6.0 with the zstd 1.5.7 command, which refuses to run on another library version, so dracut
# failed and no image was built. The kernel stays the base image's: kmods.sh builds for it.
dnf -y upgrade --exclude='kernel*'

# What Fedora Kinoite had that base-atomic doesn't, and that SparkOS uses (the rest of
# Kinoite's extra packages came with KDE apps: MariaDB, the Samba server, VLC, Qt):
# - tuned and tuned-ppd: power profiles (Spark Tray and Spark Settings, through powerprofilesctl
#   and D-Bus); iio-sensor-proxy (screen rotation and light sensors), switcheroo-control (laptops
#   with two GPUs), bolt (Thunderbolt), fprintd and fprintd-pam (fingerprint readers),
#   udev-hid-bpf (fixes for odd mice and tablets), bluez-obexd (Bluetooth file transfer)
# - xdg-user-dirs: creates Documents, Pictures, Downloads... at first sign-in
# - smartmontools and parted: Spark Disks (drive health, partitions)
# - NetworkManager-openvpn and NetworkManager-openconnect: Spark Settings' VPN connections
# - glx-utils: glxinfo for `spark info` and Spark Monitor; openssl: Spark Link's pairing keys
# - fonts: Noto Sans, Serif and Mono (the fallbacks every app expects), Hack (the mono font in
#   Spark's apps); Breeze's icons, which SparkOS's icon theme falls back to for third-party apps (the
#   cursors are SparkOS's own, drawn at build time by sparkos-icons.sh)
dnf_install \
  tuned tuned-ppd iio-sensor-proxy switcheroo-control bolt fprintd fprintd-pam \
  udev-hid-bpf bluez-obexd xdg-user-dirs smartmontools parted \
  NetworkManager-openvpn NetworkManager-openconnect glx-utils openssl \
  google-noto-sans-fonts google-noto-serif-fonts google-noto-sans-mono-fonts \
  source-foundry-hack-fonts breeze-icon-theme

# What Bazzite brought that SparkOS's scripts and the boot test use, from Fedora's own
# repositories: ImageMagick (sparkos-theme.sh draws the wallpaper and boot splash), printing, scanning, libratbag (gaming mice), the gaming layer (gamescope, MangoHud,
# GameMode), vulkaninfo/vainfo to check the drivers, and xdg-terminal-exec (how apps open the default
# terminal, Spark Terminal).
# fuse-sshfs and rclone: Spark Files' network places (sshfs for sftp, rclone for smb and Google
# Drive); user mounts through fusermount3, no root and no KIO.
dnf_install \
  ImageMagick \
  cups-browsed ipp-usb \
  sane-airscan sane-backends-drivers-scanners \
  libratbag-ratbagd \
  fastfetch jq xdg-terminal-exec \
  fuse-sshfs rclone \
  gamescope mangohud gamemode \
  vulkan-tools libva-utils

# What Spark Settings runs (files/spark-settings): printers (lpadmin, lpinfo), the sound test
# tone and per-app volume, PCI names for About, and the D-Bus watcher for live Bluetooth.
# Some come with the base already; naming them keeps that true. (The power profile goes
# through busctl to tuned-ppd; power-profiles-daemon would conflict with it.)
dnf_install cups-client pipewire-utils pulseaudio-utils pciutils dbus-tools

# What Spark Tray runs (files/spark-tray): GTK 3 with PyGObject for the popups, and
# gtk-layer-shell so a popup sits in a screen corner on Wayland. It talks to NetworkManager,
# BlueZ, UPower, logind and tuned-ppd over D-Bus, and to CUPS through cups-client (above).
dnf_install python3-gobject gobject-introspection gtk3 gtk-layer-shell

# mokutil: "spark secureboot" reads Secure Boot state and enrolls the module-signing certificate
# with it.
dnf_install mokutil

# libtorrent's Python module, for Spark Torrent (files/spark-torrent). The app itself is optional
# and installed from Spark Store; the library is here because /usr is read-only for a user install.
dnf_install rb_libtorrent-python3

# Device access rules Bazzite ships that Fedora packages itself (all tiny, no dependencies):
# - steam-devices: Valve's controller and VR rules, so Steam (also from Flathub) can use them
# - openrgb-udev-rules: RGB controllers (ASUS AURA, NZXT, ...) for OpenRGB without root
# - solaar-udev: Logitech receivers and devices (the G502 too) for Solaar without root
# - ntsync-autoload: loads the ntsync module at boot, for Wine and Proton's NT sync
# The rules Fedora doesn't package (game-devices-udev, the not-a-joystick list, wheel
# settings) are in files/device-rules, installed by fedora-gaming.sh.
dnf_install steam-devices openrgb-udev-rules solaar-udev ntsync-autoload

# Video and music that play everywhere else: H.264, H.265, AAC, MP3. Fedora's own FFmpeg
# leaves out the patented codecs; RPM Fusion free has the full one, and Mesa's video decode
# for AMD/Intel GPUs with H.264/H.265 turned on. H.264 for browsers also comes from Cisco's
# OpenH264 (Fedora's fedora-cisco-openh264 repository; the base ships an empty stand-in).
"$(dirname "$0")/rpmfusion.sh" free
dnf -y makecache
if rpm -q ffmpeg-free >/dev/null 2>&1; then
  dnf -y swap ffmpeg-free ffmpeg --allowerasing
else
  dnf -y install --allowerasing ffmpeg-libs
fi
if rpm -q mesa-va-drivers >/dev/null 2>&1; then
  dnf -y swap mesa-va-drivers mesa-va-drivers-freeworld --allowerasing
else
  dnf_install mesa-va-drivers-freeworld
fi
if rpm -q noopenh264 >/dev/null 2>&1; then
  dnf -y swap noopenh264 openh264 --enablerepo=fedora-cisco-openh264
fi
dnf_install --enablerepo=fedora-cisco-openh264 \
  gstreamer1-plugin-openh264 gstreamer1-plugin-libav \
  gstreamer1-plugins-bad-free gstreamer1-plugins-ugly-free
rpm -q ffmpeg-libs mesa-va-drivers-freeworld openh264

# Tools Bazzite ships that SparkOS and its owner use, from Fedora's own repositories:
# distrobox (other distributions' software in a container), btop and lm_sensors (`sensors`:
# temperatures), tmux, fzf, cabextract (unpacks Windows .cab files; winetricks needs it).
dnf_install distrobox btop lm_sensors tmux fzf cabextract

# Package parity: everything else Bazzite has that someone could miss, from Fedora's own
# repositories (docs/fedora-base.md, "Package parity", lists each and what was left out).
# files/scripts/fedora-parity.sh adds the ones Fedora doesn't package (winetricks, the Nerd
# Font symbols, ls-iommu, ...). About 680 MiB in all, 220 of it the compilers, 146 ROCm.
# - command-line tools: nvtop (GPU use), fish, just, vim, squashfs-tools, duf, glow, gum, f3
#   (fake USB stick check), evtest, lshw, powerstat, stress-ng, usbip, v4l-utils (webcams),
#   wmctrl, xdotool, ydotool, xwininfo, wlr-randr, tcpdump, traceroute, ncurses-term (fish's
#   terminal list), lzip, unrar, 7zip-standalone (7za), icoutils (Windows icons, for game
#   shortcuts), mtools, symlinks, msedit, libinput-utils, libimobiledevice-utils (iPhones),
#   libbluray-utils, sbsigntools and grub2-tools-extra (boot files), udica, python3-pip
# - yad and zenity: the dialogs winetricks, Proton tools and scripts open
dnf_install \
  nvtop fish just vim-enhanced squashfs-tools duf glow gum f3 evtest lshw powerstat \
  stress-ng usbip v4l-utils wmctrl xdotool ydotool xwininfo wlr-randr tcpdump traceroute \
  ncurses-term lzip unrar 7zip-standalone icoutils mtools symlinks msedit libinput-utils \
  libimobiledevice-utils libbluray-utils sbsigntools grub2-tools-extra udica python3-pip \
  yad zenity
# - unrar: Fedora's `unrar` is unrar-free 0.3, which can't decrypt RAR, so password-protected
#   RAR (which Spark Archive hands to unrar) wouldn't open. RARLAB's unrar 7, as on Bazzite,
#   comes from RPM Fusion nonfree. That repository is used for this one package and isn't
#   left on the system; the daily image build keeps unrar current.
"$(dirname "$0")/rpmfusion.sh" nonfree
dnf -y upgrade --setopt='rpmfusion-nonfree*.includepkgs=unrar' unrar
dnf -y remove rpmfusion-nonfree-release
[ "$(rpm -q --qf '%{VENDOR}' unrar)" = "RPM Fusion" ] \
  || { echo "unrar isn't RPM Fusion's: $(rpm -q unrar)"; exit 1; }
# - gcc, gcc-c++, make: Bazzite has a C/C++ compiler; Rust (cargo links with cc), pip and npm
#   packages with native parts, and Claude Code's builds need one
dnf_install gcc gcc-c++ make
# - disks and system: snapper (snapshots, off until set up, as on Bazzite; its GUI,
#   btrfs-assistant, is not installed),
#   btrfsmaintenance (scrub and balance timers, off as on Bazzite), bees (btrfs dedup, off),
#   greenboot (goes back to the previous system after three
#   failed boots of an update; fedora-parity.sh sets it up). Cockpit's web admin pages were here
#   for Bazzite parity until 2026-11-25. Nothing in SparkOS used them, and with no web server
#   they only worked through Cockpit's own client or container.
dnf_install \
  snapper btrfsmaintenance bees \
  greenboot greenboot-default-health-checks
# - security keys: sign in or sudo with a YubiKey or other U2F key, and YubiKey's manager
dnf_install pam-u2f pamu2fcfg pam_yubico yubikey-manager
# - desktop: xdg-native-messaging-proxy (browser extensions talking to apps, for Flatpak
#   browsers), flatpak-spawn, dbus-x11 (dbus-launch for older apps), gvfs (trash, network
#   folders and phones in GTK apps), wsdd (Windows network discovery), openxr (VR runtime
#   loader), libFAudio, libnsl and libxcrypt-compat (older games and Linux programs),
#   bluez-cups (Bluetooth printers)
dnf_install \
  xdg-native-messaging-proxy flatpak-spawn dbus-x11 gvfs wsdd openxr libFAudio libnsl \
  libxcrypt-compat bluez-cups
# - sound: alsa-firmware and alsa-tools-firmware (firmware for sound cards that load it, with
#   fxload), PipeWire's SOFA spatial audio filter, the CAPS LADSPA plugins (EasyEffects and
#   filter chains)
dnf_install alsa-firmware alsa-tools-firmware pipewire-module-filter-chain-sofa ladspa-caps-plugins
# - AMD GPU compute: ROCm's OpenCL (Blender, DaVinci Resolve, Darktable, AI tools), with
#   rocm-clinfo, rocm-smi and amdsmi to check the GPU. Fedora lets every user open /dev/kfd.
#   The Nvidia image (GPU=nvidia) has CUDA and Nvidia's OpenCL instead (build_files/nvidia.sh).
if [ "${GPU:-amd}" != nvidia ]; then
  dnf_install rocm-opencl rocm-clinfo rocm-smi amdsmi
fi
# - fonts Bazzite ships: Fira Code, Lato, Twemoji, and Noto for Balinese, Javanese, Sundanese
#   and Egyptian hieroglyphs (Noto CJK, as variable fonts, is named
#   because Spark Run maps Windows CJK fonts to "Noto Sans CJK SC/TC/JP/KR")
dnf_install \
  google-noto-sans-cjk-vf-fonts fira-code-fonts lato-fonts twitter-twemoji-fonts google-noto-sans-balinese-fonts \
  google-noto-sans-javanese-fonts google-noto-sans-sundanese-fonts \
  google-noto-sans-egyptian-hieroglyphs-fonts
# - text recognition in the languages Bazzite has (English and French come with Spark Scan)
dnf_install \
  tesseract-langpack-ces tesseract-langpack-chi_sim tesseract-langpack-chi_sim_vert \
  tesseract-langpack-chi_tra tesseract-langpack-chi_tra_vert tesseract-langpack-deu \
  tesseract-langpack-ell tesseract-langpack-ita tesseract-langpack-jpn \
  tesseract-langpack-jpn_vert tesseract-langpack-nld tesseract-langpack-pol \
  tesseract-langpack-por tesseract-langpack-rus tesseract-langpack-spa tesseract-langpack-tur
# From RPM Fusion free and Cisco, like the video codecs above: HEIC photos (iPhone pictures;
# Fedora's libheif can't decode HEVC), aptX for Bluetooth headphones, and OpenH264 for
# Firefox-based browsers
dnf_install libheif-freeworld pipewire-codec-aptx
dnf_install --enablerepo=fedora-cisco-openh264 mozilla-openh264

# 32-bit graphics drivers. Proton runs a 32-bit Windows program (Battle.net, many older
# games, most launchers' helper processes) as a 32-bit Linux process, and the Steam Runtime
# container umu-run starts takes its GPU drivers from the host. Without these, Vulkan and
# OpenGL fail in every 32-bit process ("DxvkInstance::createInstance: Failed to create Vulkan
# instance") and the program quits with no window. Bazzite shipped them; Fedora's bases don't.
# Steam from Flathub brings its own; this is for umu-run (Spark Games, Spark Run).
dnf_install mesa-dri-drivers.i686 mesa-vulkan-drivers.i686 vulkan-loader.i686 \
  mesa-libGL.i686 mesa-libEGL.i686 mesa-libgbm.i686
test -s /usr/share/vulkan/icd.d/radeon_icd.i686.json \
  || { echo "32-bit Vulkan driver missing"; exit 1; }

# Tuning Bazzite has (files/scripts/fedora-tuning.sh sets the rest up), from Fedora:
# vkBasalt (Vulkan post-processing layer, off unless ENABLE_VKBASALT=1) and python3-pyinotify
# (for ds-inhibit, the DualSense touchpad fix in files/ds-inhibit)
dnf_install vkBasalt python3-pyinotify

# From Terra (Fyra Labs, which builds Bazzite's copies), because Fedora doesn't package them:
# - umu-launcher: umu-run, which Spark Games uses to start Windows games with Proton
# - dmemcg-booster: Valve's VRAM protection for games (fedora-tuning.sh turns it on)
# The Terra repository is used for these packages only (includepkgs) and isn't left on the
# system, so Terra's Mesa and other builds never replace Fedora's. Its signing key is checked
# against Terra's fingerprint for that Fedora (each release has its own key; they are also in
# github.com/terrapkg/packages, anda/terra/gpg-keys). Rawhide, for the weekly trial build
# (fedora-next.yml), has its own repository and key, like RPM Fusion's (rpmfusion.sh).
terra_rel=$(rpm -E %fedora)
[ "$(. /etc/os-release && echo "${REDHAT_BUGZILLA_PRODUCT_VERSION:-}")" != rawhide ] || terra_rel=rawhide
declare -A terra_fprs=(
  [45]=C2AC02124AF114F086592E3C8DDE7D14C1C23D8C        # "Terra 45 <security@fyralabs.com>"
  [rawhide]=6AB2516D559868D141F8E0600E2C394268F437CA   # "Terra Rawhide Distribution <security@fyralabs.com>"
)
terra_fpr=${terra_fprs[$terra_rel]:-}
[ -n "$terra_fpr" ] \
  || { echo "No Terra key fingerprint for Fedora $terra_rel: add it to terra_fprs"; exit 1; }
terra_url="https://repos.fyralabs.com/terra${terra_rel}"
GNUPGHOME=$(mktemp -d)
export GNUPGHOME
curl -fsSL --retry 5 --retry-delay 5 --retry-connrefused -o /tmp/terra.asc "${terra_url}/key.asc"
terra_key=$(gpg --show-keys --with-colons /tmp/terra.asc)
[[ $terra_key == *"fpr:::::::::${terra_fpr}:"* ]] \
  || { echo "Terra's key for Fedora $terra_rel isn't ${terra_fpr}"; exit 1; }
dnf_install \
  --repofrompath="terra,${terra_url}" --setopt=terra.gpgcheck=1 \
  --setopt=terra.gpgkey=file:///tmp/terra.asc \
  --setopt=terra.includepkgs=umu-launcher,dmemcg-booster \
  umu-launcher dmemcg-booster
# dnf imported Terra's key into rpm's keyring; nothing else in the image should trust it
rpmkeys --delete "${terra_fpr,,}"
rm -rf /tmp/terra.asc "$GNUPGHOME"
unset GNUPGHOME
rpm -q umu-launcher dmemcg-booster

# SparkOS's own list:
# - python3-liquidctl, openrgb, fwupd: what Spark Controller (files/spark-controller) drives.
#   liquidctl is imported as a Python library (NZXT and other USB coolers and lighting), OpenRGB
#   runs as a command (ASUS Aura, mice, keyboards, memory), fwupd gives device firmware from
#   LVFS (the base has fwupd; naming it keeps that true). OpenRGB's own window is
#   hidden (spark-controller.sh): Spark Controller replaces it. Its udev rules come from
#   openrgb-udev-rules above.
# - bubblewrap, socat: Claude Code's command sandbox
# - fuse and fuse-libs (FUSE 2): AppImages mount themselves
# - rsms-inter-fonts: Inter, the interface font (Chakra Petch is in files/sparkos-theme/fonts)
# - python3.13 through libXtst: so Androidbox installs for the user (install.sh --user) with no
#   root: a Python that Qt for Python supports (Fedora 45's own is 3.15), and the libraries Qt,
#   SDL and Google's emulator load. Androidbox itself is not in the image.
dnf_install \
  python3-liquidctl openrgb fwupd \
  bubblewrap socat fuse fuse-libs rsms-inter-fonts \
  python3.13 SDL2 xcb-util-cursor libxkbcommon-x11 libxkbfile \
  mesa-libGL mesa-libEGL mesa-libgbm alsa-lib pulseaudio-libs nss \
  libXcomposite libXcursor libXdamage libXi libXrandr libXtst

# Virtual machines (`spark virt setup` turns them on): libvirt's modular daemons for QEMU/KVM,
# the default NAT network's definition, QEMU, UEFI firmware (OVMF) and a software TPM (Windows
# 11 guests ask for both). They are in the image rather than layered with rpm-ostree on the PC
# because layering ties the PC to one exact base image, makes every update slower and can fail
# when Fedora's repositories and the image drift apart; in the image the build tests it once.
# Nothing runs by default: the sockets are turned off below, so an idle PC pays only the disk
# (on Fedora Kinoite this was 109 packages, a 59 MiB download). The management window is Spark
# Boxes (files/spark-boxes, installed by files/scripts/spark-boxes.sh); it talks to this libvirt
# at qemu:///system through python3-libvirt and shows a machine's screen with spice-gtk3. Those
# two add 8 packages: 4 MiB installed, a 1 MiB download (measured on Fedora 45 with GTK and
# libvirt-client already there). Virtual Machine Manager is no longer suggested.
dnf_install \
  libvirt-daemon-driver-qemu libvirt-daemon-driver-network libvirt-daemon-driver-storage-core \
  libvirt-daemon-driver-nodedev libvirt-daemon-driver-secret libvirt-daemon-config-network \
  libvirt-client qemu-kvm edk2-ovmf swtpm swtpm-tools \
  python3-libvirt spice-gtk3
# Fedora's preset may turn some of these on at install; they stay off until `spark virt setup`.
for unit in /usr/lib/systemd/system/virt*.socket /usr/lib/systemd/system/libvirt*.socket \
            /usr/lib/systemd/system/libvirt-guests.service; do
  [ -e "$unit" ] || continue
  systemctl disable "${unit##*/}" 2>/dev/null || true
done
# The firewall side: libvirt ships its own firewalld "libvirt" zone (accepts forwarding, lets
# guests reach the PC's DHCP and DNS) and puts virbr0 in it when the network starts, so the
# closed "sparkos" default zone needs no change.
test -f /usr/lib/firewalld/zones/libvirt.xml
test -f /usr/lib/firewalld/policies/libvirt-to-host.xml
test -f /usr/share/libvirt/networks/default.xml
test -f /usr/share/polkit-1/rules.d/50-libvirt.rules
rpm -q libvirt-daemon-driver-qemu qemu-kvm edk2-ovmf swtpm python3-libvirt spice-gtk3
if find /etc/systemd/system -path '*.wants/*' \( -name 'virt*.socket' -o -name 'libvirt*' \) | grep -q .; then
  echo "a libvirt unit is still enabled"; exit 1
fi

# The experimental Spark compositor (files/spark-compositor, session "spark-wl", never the
# default): wlroots 0.20's runtime library (Fedora keeps the versions side by side),
# the portal that lets apps capture the screen under it, grim and wlr-randr for scripted capture
# and output checks. The compositor itself is compiled in the Containerfile's compositor-build stage.
# freerdp-libs is spark-rdp's FreeRDP shadow server (Spark Connect's Take control, started by
# spark-share); the freerdp client is what Spark Connect shows a shared screen with.
# The portal is Fedora's package rebuilt with SparkOS's crash fix (Containerfile stage
# portal-build, build_files/portal-wlr.sh).
dnf_install wlroots /tmp/portal-rpms/xdg-desktop-portal-wlr-[0-9]*.spark1.*.rpm grim wlr-randr \
  freerdp-libs freerdp
rpm -q wlroots xdg-desktop-portal-wlr freerdp-libs freerdp
rpm -q xdg-desktop-portal-wlr | grep -q '\.spark1\.'
test -e /usr/lib64/libfreerdp-shadow3.so.3
test -e /usr/lib64/libwlroots-0.20.so

# The Spark session (files/spark-shell): the shell draws its panel, wallpaper and launcher as
# layer-shell surfaces (gtk4-layer-shell) from PyGObject. ddcutil sets the brightness of
# monitors that have no backlight device (the OSD keys).
dnf_install gtk4-layer-shell python3-gobject gtk4 ddcutil
rpm -q gtk4-layer-shell python3-gobject
test -e /usr/lib64/libgtk4-layer-shell.so.0

# Accessibility (briefs/spark-accessibility.md): the Orca screen reader, the AT-SPI bus apps
# describe themselves on, speech (speech-dispatcher with the espeak-ng voice) and braille
# displays (brltty). They came with the base so far; naming them keeps a screen reader in the
# image if the base drops one. `spark access screen-reader on` starts Orca
# (spark-screen-reader.service, a user unit).
dnf_install orca at-spi2-core speech-dispatcher speech-dispatcher-espeak-ng espeak-ng brltty \
  python3-pyatspi
rpm -q orca at-spi2-core speech-dispatcher speech-dispatcher-espeak-ng espeak-ng brltty python3-pyatspi
test -x /usr/bin/orca

# The Spark session's sign-in screen (files/spark-session): greetd, a small login daemon that
# Spark's greeter talks to. sparkos-no-kde.sh (the last step) configures it and makes it the
# display manager.
dnf_install greetd
rpm -q greetd
test -x /usr/bin/greetd
