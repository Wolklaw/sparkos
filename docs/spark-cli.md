# spark: SparkOS's system commands

`spark` is SparkOS's own command for system jobs: updates, rollbacks, kernel arguments, services,
logs for a bug report. It replaces Universal Blue's `ujust` (Bazzite's `just` recipes), which plain
Fedora doesn't have (SparkOS was built on Bazzite until 2026-11-23). It's one bash script, [files/system/usr/bin/spark](../files/system/usr/bin/spark),
with no `just`, built for Fedora's atomic base (base-atomic), SparkOS's base.
Tab completion: [files/system/usr/share/bash-completion/completions/spark](../files/system/usr/share/bash-completion/completions/spark).

```
spark help                  list the commands
spark help COMMAND          what one command does
spark --dry-run COMMAND     show what would change, change nothing
spark --yes COMMAND         don't ask "Continue?" (for scripts)
```

Commands that take an action (`on`, `off`...) show the current state when given none. Commands
that need admin rights print the command first, then ask for the password: `sudo` in a terminal,
a password window (`pkexec`) otherwise. Bigger changes (rollback, kernel arguments, cleaning,
restarts) ask "Continue?" first.

## Commands

| Command | What it does | Replaces (ujust) |
|---|---|---|
| **System and updates** | | |
| `spark info` | SparkOS version, image, kernel and its arguments, board and firmware, CPU, GPU, Mesa, memory, disks, Secure Boot, Spark Update's versions | `bios-info`, part of `device-info` |
| `spark status` | The installed versions (deployments), numbered for `pin`/`boot-default` | `rpm-ostree status` |
| `spark update` | Spark Update's "Check now" (download and stage, never restarts), then your own Flatpak apps | `update` |
| `spark rollback` | The previous version starts at the next restart (`spark-update --rollback`) | Bazzite's rollback helper |
| `spark previous` / `spark previous status` | Restart into the previous version for one boot only; the default does not change, so the next restart is back on the current one (`/usr/libexec/spark-boot-previous`, `grub2-reboot`). `status` names the version without restarting. `rollback` is the permanent one | (new) |
| `spark channel [status\|stable\|testing]` | Show or pick the update channel. `stable` (the default for new installs) gets an image after about 3 days on testing with its checks passed; `testing` gets every build. It runs `bootc switch --enforce-container-sigpolicy` within the same image (`sparkos` or `sparkos-nvidia`), so signatures stay checked; the next restart starts it. Needs admin rights. Spark Update's settings page does the same | (new) |
| `spark pin [N]` / `spark unpin N` | Keep a version so updates never remove it (`ostree admin pin`) | (new) |
| `spark boot-default N` | Make version N the one that starts (`ostree admin set-default`) | (new) |
| `spark clean` | Unused container images, unused Flatpak runtimes, rpm-ostree's cache, Homebrew's old downloads | `clean-system` |
| `spark verify` | Check updates are signature-checked; offer to switch an unverified install to the signed image | `verify-image` |
| `spark overrides` | Files in /etc changed from the image (`ostree admin config-diff`) | `check-local-overrides` |
| **Boot and kernel** | | |
| `spark kargs [add\|remove ARG...]` | Show, add or remove kernel arguments | (several recipes used `rpm-ostree kargs`) |
| `spark initramfs [status\|regenerate\|reset]` | Build the initramfs on this PC, or go back to the image's | (new) |
| `spark grub-menu [status\|always\|auto\|hide]` | Boot menu always shown, or hidden after a good boot | `configure-grub` |
| `spark bios` | Restart into the UEFI settings | `bios` |
| `spark windows` | Restart into Windows once (UEFI `BootNext`) | `setup-boot-windows-steam` |
| `spark watchdog [status\|on\|off]` | Hardware watchdog (AMD `sp5100_tco`, Intel `iTCO_wdt`) | `configure-watchdog` |
| `spark sysrq [status\|on\|off]` | Alt+SysRq emergency keys (REISUB) | `reisub` |
| `spark secureboot [status\|enroll]` | Secure Boot state, whether SparkOS's module key is enrolled, which SparkOS kernel modules are loaded and who signed them; `enroll` runs `mokutil --import` with a one-time password you choose, finished at the blue MOK screen on the next restart | `enroll-secure-boot-key` (SparkOS's own key) |
| **Services** | | |
| `spark service NAME [status\|on\|off\|start\|stop\|restart]` | Any system service | (new) |
| `spark ssh [status\|on\|off\|once]` | SSH into this PC | `ssh` |
| `spark greeter [status\|enable\|disable]` | The Spark sign-in screen (greetd with `spark-greeter`). It is the display manager. `status` shows what signs you in and whether the Spark sign-in screen is ready. `enable` and `disable` switch between it and greetd's text sign-in at the next restart and start nothing now. Needs admin rights. See [files/spark-session](../files/spark-session) | (new) |
| **Gaming and sound** | | |
| `spark stop-proton` | Kill your Wine/Proton processes (a game stuck on close) | `fix-proton-hang` |
| `spark audio-restart` | Restart PipeWire for your session | `restart-pipewire` |
| `spark audio-channels [status\|on\|off]` | Game, Voice, Browser and Music outputs (for OBS and the like) | `setup-virtual-channels` |
| **Developer tools** | | |
| `spark brew` | Set up Homebrew if it isn't there (Homebrew's installer, pinned to one commit and checked by SHA-256) | Bazzite's `brew-setup` |
| `spark box [list\|new\|enter\|rm]` | Linux containers with Distrobox, or Toolbox when Distrobox isn't installed (plain Fedora) | `distrobox-new` |
| **Virtual machines** | | |
| `spark virt [status\|setup\|undo]` | KVM virtual machines: `setup` turns on libvirt's sockets (the packages are in the image, off), joins you to the `libvirt` group (also from `/usr/lib/group` when `/etc/group` lacks it) and starts the default NAT network; `undo` reverses it and keeps your machines and disks. The window is Spark Boxes ([files/spark-boxes](../files/spark-boxes)), in the image | `setup-virtualization` |
| **Accessibility** | | |
| `spark access` / `spark access status` | Every setting below as `name=value` lines. `theme` and `glitch` show the effective look: your own choice, else the sign-in default in `/etc/spark/appearance.json`, else dark with glitch on | (new) |
| `spark access theme dark\|light` | `theme` in `~/.config/spark/appearance.json`: the colours of the Spark apps and the shell. The sign-in default is set by an administrator in Spark Settings, not here | (new) |
| `spark access glitch on\|off` | `glitch` in appearance.json: the magenta and cyan channel slip; off removes it from the Spark apps and the shell | (new) |
| `spark access screen-reader [on\|off\|toggle]` | The Orca screen reader now and at every sign-in (`spark-screen-reader.service`, a user unit; `/etc/xdg/autostart/spark-screen-reader.desktop` starts it when it was left on). Kept in `~/.config/spark/accessibility.json`. Until the compositor passes keys to Orca, Orca's own keyboard commands only work while an app that supports AT-SPI has the focus | (new) |
| `spark access text-size 100\|125\|150\|175\|200` | Text size in percent: `text_scale` in `~/.config/spark/appearance.json` for the Spark shell and Spark apps, and GSettings `text-scaling-factor` for other apps (through the settings portal) | (new) |
| `spark access high-contrast on\|off` | `high_contrast` in appearance.json; the settings portal reports `contrast` = 1 to apps | (new) |
| `spark access motion full\|reduced` | `animations` in appearance.json (the same switch as Spark Settings' Appearance page) and GSettings `enable-animations`; the portal reports `reduced-motion` | (new) |
| `spark access cursor-size 24\|32\|36\|48\|64\|96` | The pointer size, written to the compositor's cursor line by Spark Settings' own code | (new) |
| `spark access key-repeat DELAY RATE` | Ms before a held key repeats (150 to 1000) and repeats a second (5 to 60), same file and lines as Spark Settings' keyboard page | (new) |
| **Problems** | | |
| `spark logs [this\|last\|errors]` | The system log of this boot or the one before | `logs-this-boot`, `logs-last-boot` |
| `spark report [--app NAME] [FOLDER]` | One plain-text report for a bug report: image version and digest, the previous version, kernel, GPU, CPU, memory, Spark app versions, failed services, crashes, this boot's and the last boot's errors, the newest Spark session logs, and with `--app` that app's own log. Your user name, host name, home folder, e-mail addresses, IP and MAC addresses, serial numbers, disk and machine IDs, Wi-Fi names and passwords are taken out. Written to FOLDER (your home folder if not given), readable by you only, and shown to you first. **Nothing is sent.** At the end it offers to open GitHub's new-issue page with a short summary filled in; you attach the file yourself. Logs can hold things no rule knows about, so read it first. | `get-logs`, `device-info` (those upload to a pastebin) |

Once it's set up, `/etc/profile.d/brew.sh` puts Homebrew at the end of `PATH` (SparkOS's own, from
[files/homebrew](../files/homebrew)). `sparkos-dev-setup --brew` now points to
`spark brew` when Homebrew is missing.

## ujust recipes left out, and why

- **Steam Deck, handhelds, HTPC and laptops:** `set-default-game-mode`, `set-default-desktop`,
  `setup-decky` and the Decky plugins, `get-framegen`, `get-lsfg`, `steamos-automount`,
  `cec-mode`, `cec-sleep`, `configure-htpc-auto-hdr`, `steam-icons`, the Framework recipes,
  `toggle-i915-sleep-fix`, `check-idle-power-draw`. SparkOS targets a desktop PC.
- **Nvidia and Intel:** `toggle-nvk`, `global-dlss`, `manage-intel-ethernet`. (`enroll-secure-boot-key` became `spark secureboot enroll`, with SparkOS's own key.)
- **Installing other people's apps:** `install-jetbrains-toolbox`, `install-resolve`, `openrgb`,
  `install-coolercontrol`, `install-openrazer`, `asus`, `install-displaylink`, `resilio-sync`,
  `get-emudeck`, `get-steamcmd`, `get-protonplus`, `install-boxtron`, `setup-sunshine`,
  `install-punktfunk`, `configure-waydroid`, `cockpit`, `tailscale`, `get-media-app`, the web apps.
  SparkOS's app policy: apps come from the Store (Flathub), not from scripts that layer packages.
- **Bazzite's own parts:** `bazzite-cli`, `restore-bazzite-breeze-gtk-theme`, `toggle-user-motd`,
  `add-updater-to-steam`, `changelogs` (Spark Update's window shows what changed), `pick` (`spark
  help` lists everything), `distrobox-assemble` and `setup-distrobox-app` (Universal Blue's
  manifests and images).
- **Rewriting GRUB's config:** `regenerate-grub`, `grub-timeout`. Fedora's atomic images use a
  fixed GRUB config managed by bootupd, not one made by `grub2-mkconfig`. `spark windows` covers the
  dual-boot case without touching GRUB, and `spark grub-menu` the menu.
- **Needs a package the image doesn't have:** `benchmark` (stress-ng), `configure-snapshots`
  (snapper), `configure-beesd` (bees).
- **Too much to get right in a script, owner's call:** `setup-luks-tpm-unlock` (Universal Blue's helpers; a mistake can lock you out
  of the disk).
- **Small, possible later if wanted:** `password-feedback` (asterisks in sudo), `wol` (Wake-on-LAN;
  NetworkManager does it), `add-user-to-input-group`, `toggle-gigabyte-wake-fix` (one board
  family), `configure-amd-hdmi21` (`spark kargs add amdgpu.dcfeaturemask=0x402` does it),
  `global-fsr4`, `toggle-save-panics`, `check-anticheat`, `fix-reset-steam` (deletes most of the
  Steam folder), `configure-us-intl-dead-keys` (System Settings has it), the automount recipes
  (SparkOS mounts Windows drives itself, see [windows-drives.md](windows-drives.md)),
  `setup-virtual-surround`, `toggle-bt-mic`.

`spark virt` replaces `setup-virtualization` without its IOMMU and GPU passthrough part (kernel
arguments for passing a graphics card to a machine): `spark kargs` and `ls-iommu` cover that by hand.

### Virtual machines: how it is built

- **In the image, off.** libvirt's modular daemons (`virtqemud`, `virtnetworkd`, `virtstoraged`,
  `virtnodedevd`, `virtsecretd`), QEMU/KVM, `edk2-ovmf` and `swtpm` are installed by
  `build_files/packages.sh`, and a preset (`10-sparkos.preset`) keeps their sockets off. Layering
  them with rpm-ostree on the PC was the other choice; it makes updates slower and can break when
  the image and Fedora's repositories drift apart, so the image carries them. The cost is disk
  space only (109 packages, a 59 MiB download on the old Kinoite base, measured before the base changed).
- **The window is Spark Boxes.** It is a client only: it reaches the host's libvirt at
  `qemu:///system` through python3-libvirt (and shows a machine's screen with spice-gtk3). The
  two libraries add 8 packages, 4 MiB installed. That is why the daemon is on the host, not
  in the app. (Virtual Machine Manager from Flathub is no longer the suggested window.)
- **The group.** libvirt's polkit rule (`50-libvirt.rules`) lets the `libvirt` group manage
  machines without a password. The image's group list is `/usr/lib/group`; a PC whose `/etc/group`
  was changed doesn't pick up new groups from an update, so `setup` copies the `libvirt` line from
  `/usr/lib/group` into `/etc/group` when it is missing (making the group if neither has it).
- **Firewall.** libvirt ships its own firewalld zone `libvirt` and policy `libvirt-to-host`; the
  default network's bridge `virbr0` goes into that zone when the network starts. It lets machines
  get DHCP and DNS from the PC and forwards their traffic; NAT to the internet is libvirt's own
  nftables table. The closed `sparkos` zone stays the default and isn't edited.
  `spark virt` prints the zone `virbr0` is in.

SparkOS has no `ujust`; `spark` is the only one.

## Tested

In containers of `ghcr.io/wolklaw/sparkos-fedora:latest`, the Fedora test image before it became the only one (not a booted system), on 2026-11-22:
`bash -n` and ShellCheck 0.11 clean; every command's help; every command that changes something,
with `--dry-run`; `info`, `kargs`, `watchdog`, `sysrq`, `ssh` and `service` status for real;
`audio-channels on/off` for real (PipeWire's `pw-config` reads the file); `stop-proton` against
real processes named `wineserver` and `pressure-vessel`; `report` for real (the redaction has unit tests in `.github/scripts/spark-report`, and the file was checked on a real system for leaked addresses and names); `brew` for real as a
normal user (Homebrew installed and `brew --version` ran); the Windows boot entry read from a real
`efibootmgr` listing. Not tried on a booted SparkOS: `update`, `rollback`, `previous`, `pin`, `boot-default`,
`kargs add/remove`, `initramfs`, `grub-menu`, `verify`'s rebase, `bios`, `windows`, `clean`'s
rpm-ostree step, `box` (rootless containers don't run inside a container).

`spark virt` (added 2026-11-24): `bash -n`, `status` on a PC without the packages, and
`--dry-run` of `setup` and `undo` only. **Not tried:** `setup` and `undo` for real, the group step on
an image, starting the default network, a virtual machine's network through the `sparkos` zone, and
Spark Boxes connecting (it is tried on libvirt's test driver and a real session libvirt, see its README). The first boot test with the packages will show
whether the build step passes.
