# Briefs for new SparkOS apps

Each brief here describes one optional Spark app. Build one per session. Read this file first, then
the app's brief.

**Update (owner's decision, 2026-11-20): Spark Welcome, Spark Games and Spark Monitor ship in the
first SparkOS build.** Each app also adds `files/scripts/spark-<name>.sh` (the image build step, like
`spark-media.sh`), but does not edit `recipes/recipe.yml` or `boot-test.yml`: the main SparkOS session
wires all three in when it merges the PRs, so three PRs don't fight over the same files. Keep the
per-user install mode below too: later Spark apps will be optional, through one **Spark Portal** where
every optional Spark app is listed and can be installed or removed with a click.

| Brief | App | Status |
|---|---|---|
| [spark-welcome.md](spark-welcome.md) | Spark Welcome: first-login setup | Merged ([#4](https://github.com/Wolklaw/sparkos/pull/4)), in [files/spark-welcome](../files/spark-welcome); ships in the first build |
| [spark-games.md](spark-games.md) | Spark Games: one library for every launcher | Merged ([#3](https://github.com/Wolklaw/sparkos/pull/3)), in [files/spark-games](../files/spark-games); ships in the first build |
| [spark-monitor.md](spark-monitor.md) | Spark Monitor: task manager (Ctrl+Shift+Esc) | Merged ([#5](https://github.com/Wolklaw/sparkos/pull/5)), in [files/spark-monitor](../files/spark-monitor); ships in the first build. Ctrl+Shift+Esc not yet tried on hardware. 1.1.0 adds Logs and System tabs (see the brief) |
| [spark-store.md](spark-store.md) | Spark Store: SparkOS's own store over Flathub, with the Spark apps in it (replaces Bazaar; the Spark Portal idea) | In the first release next to Bazaar ([#10](https://github.com/Wolklaw/sparkos/pull/10)), in [files/spark-store](../files/spark-store); not the default store yet (Bazaar keeps .flatpakref links until it's tried on a desktop) |
| [spark-update.md](spark-update.md) | Spark Update: SparkOS's own updater, notification and rollback | In the first release ([#7](https://github.com/Wolklaw/sparkos/pull/7)), in [files/spark-update](../files/spark-update). Spark Update's own engine downloads updates since 2026-11-20; uupd is gone |
| [spark-snip-capture.md](spark-snip-capture.md) | Spark Snip captures without Spectacle | Merged ([#6](https://github.com/Wolklaw/sparkos/pull/6)): captures through KWin, Spectacle kept as a fallback until the boot test's real-session capture passes |
| [release2-cleanup.md](release2-cleanup.md) | Image cleanup: font in the repo, Plasma System Monitor and Tailscale out, own AppImage handling, no calling home | Merged ([#13](https://github.com/Wolklaw/sparkos/pull/13)). The connectivity check is the owner's call (see the PR) |
| [spark-edit.md](spark-edit.md) | Spark Edit: light text and code editor | In the first release ([#12](https://github.com/Wolklaw/sparkos/pull/12)), in [files/spark-edit](../files/spark-edit); default for text and code files |
| [spark-calc.md](spark-calc.md) | Spark Calc: standard, scientific and programmer calculator | In the first release ([#8](https://github.com/Wolklaw/sparkos/pull/8)), in [files/spark-calc](../files/spark-calc) |
| [spark-archive.md](spark-archive.md) | Spark Archive: zip, 7z, tar and more, Extract/Compress in Dolphin (replaces Ark) | In the first release ([#14](https://github.com/Wolklaw/sparkos/pull/14)), in [files/spark-archive](../files/spark-archive); default for archives. Tried on the owner's PC 2026-11-24 (1.2.1): zip, 7z and tar.zst made and extracted back identical (unicode names, spaces, symlinks, an empty folder), and real zip, 7z, tar.gz and iso files on C: and E: opened read-only. Ark stays installed until Dolphin's menu is tried on hardware |
| [spark-scan.md](spark-scan.md) | Spark Scan: scanning with preview, crop, multi-page PDF and OCR | In the first release ([#9](https://github.com/Wolklaw/sparkos/pull/9)), in [files/spark-scan](../files/spark-scan); tested with SANE's test scanner and, on 2026-11-24, the owner's Canon TR4700 over the network: a 75 dpi preview (16 s) and a small 150 dpi crop saved as PDF both worked through the app's engine. The feeder, 600 dpi and OCR on a real page are not tried |
| [spark-run.md](spark-run.md) | Spark Run: Windows programs on Wine (replaces Bottles) | In the first release ([#17](https://github.com/Wolklaw/sparkos/pull/17)), in [files/spark-run](../files/spark-run); double-clicking .exe/.msi opens it. Wine is downloaded on first use |
| [sparkos-on-fedora.md](sparkos-on-fedora.md) | Prototype: SparkOS built on plain Fedora instead of Bazzite (separate test image) | Merged ([#16](https://github.com/Wolklaw/sparkos/pull/16)) as a separate image, `sparkos-fedora`; results in [docs/fedora-base.md](../docs/fedora-base.md). Became the only base on 2026-11-23 |
| [spark-link.md](spark-link.md) | Spark Link: phone and PC linked with no outside service (PC side; phone side in Soot's Android app; protocol in [docs](../docs/spark-link-protocol.md)) | In the first release ([#11](https://github.com/Wolklaw/sparkos/pull/11)), in [files/spark-link](../files/spark-link); protocol draft 2 agreed with the phone side ([Soot#3](https://github.com/Wolklaw/Soot/pull/3)). KDE Connect stays. Not yet tried with a real phone |
| [spark-connect.md](spark-connect.md) | Spark Connect (working name), first part: see and fix the owner's home Linux servers over SSH, on SparkOS and Windows. Later parts add the venue laptop and the GestionDirecte tablets ([PLAN.md](../PLAN.md), "Remote care") | Merged ([#11](https://github.com/Wolklaw/sparkos/pull/11)), optional app, in [files/spark-connect](../files/spark-connect). Tried 2026-11-24: `--status` reached optiplex, wolkhost and delta-gd over Tailscale and the 5 websites (read-only; all up). Restart, update and reboot buttons not pressed |
| [spark-connect-screen.md](spark-connect-screen.md) | Spark Connect, second part: see and control a SparkOS desktop over SSH, after a prompt the person at the screen accepts, or with a `sudo` override; a banner shows while shared. Not for the headless servers | Built (2026-11-23), PR open for the owner: `spark-share` is in the image, Take control is in Spark Connect. Take control only: krdp has no view-only. Also See console for the GD host (sudo, no prompt). Not yet tried on a real desktop or the real GD host, and no end-to-end CI job (a headless KWin won't start in a GPU-less container) |
| [spark-apps-without-plasma.md](spark-apps-without-plasma.md) | Spark apps in a session with KWin and no plasmashell (Replacing KDE, stage 3, app side): Snip, spark-share, Files, Emoji, Update | Merged 2026-11-25 ([#103](https://github.com/Wolklaw/sparkos/pull/103)). Headless-KWin harness and CI job included; Launcher left to the shell work |
| [spark-files.md](spark-files.md) | Spark Files: SparkOS's own file manager (replaces Dolphin) | Built in [files/spark-files](../files/spark-files); PR [#20](https://github.com/Wolklaw/sparkos/pull/20). In the image as the default for folders and "Show in folder" (FileManager1), on the dock; Dolphin hidden, kept one release. Not yet tried on hardware |
| [spark-terminal.md](spark-terminal.md) | Spark Terminal: SparkOS's own terminal on the VTE library (replaces Konsole) | Built 2026-11-22, PR open ([#19](https://github.com/Wolklaw/sparkos/pull/19)), in [files/spark-terminal](../files/spark-terminal); in the image, the default terminal, Konsole hidden. Not yet tried on a booted SparkOS |
| [spark-launcher.md](spark-launcher.md) | Spark Launcher: SparkOS's own app menu and dock button (replaces Kickoff) | Merged 2026-11-22 ([#17](https://github.com/Wolklaw/sparkos/pull/17)), in [files/spark-launcher](../files/spark-launcher); part of the image (the SparkOS layout uses it on both bars). Not yet tried on the owner's PC |
| [spark-bench.md](spark-bench.md) | Spark Bench: MangoHud setup with Fix and Undo, start/stop alerts, FPS and lows per game, compare with Windows PresentMon runs | Merged ([#25](https://github.com/Wolklaw/sparkos/pull/25)) 2026-11-22, optional app, in [files/spark-bench](../files/spark-bench). Not yet tried with a live game |
| [spark-space.md](spark-space.md) | Spark Space: disk usage, a map of every folder, largest files, safe moves to the trash | Merged ([#26](https://github.com/Wolklaw/sparkos/pull/26)) 2026-11-22, in [files/spark-space](../files/spark-space); optional, not in the image. Never deletes; D: and read-only drives are look-only. Trash only tried in temporary folders |
| [sparkos-icons.md](sparkos-icons.md) | SparkOS's own icon theme over Breeze Dark, in four batches (taskbar, folders, file types, tray), one session and PR each | Batch 1 (theme, default setting, System Settings, Steam, Trash, folder, generic app) merged ([#24](https://github.com/Wolklaw/sparkos/pull/24)) 2026-11-22; style sheet and contact sheet in [docs/icons.md](../docs/icons.md). Not yet seen on a booted SparkOS. Batch 2 (folders and places: home, desktop, documents, downloads, music, pictures, videos, games, drives, USB, optical, network) merged ([#75](https://github.com/Wolklaw/sparkos/pull/75)) 2026-11-24. Batch 3 (file types: 20 icons, about 420 names, in `mimetypes/`) merged ([#78](https://github.com/Wolklaw/sparkos/pull/78)) 2026-11-24. Batch 4 (tray and status) built, PR open for the owner |
| [spark-settings.md](spark-settings.md) | Spark Settings: SparkOS's own settings app (replaces System Settings; KDE's modules stay underneath for what it doesn't cover yet) | Merged ([#36](https://github.com/Wolklaw/sparkos/pull/36)), in [files/spark-settings](../files/spark-settings). Not tried on real hardware yet; the Pads tab has not seen a real controller. |
| [spark-controller.md](spark-controller.md) | Spark Controller: fans, RGB, game controllers (Pads tab) and driver/firmware updates in one app (replaces SignalRGB, Armoury Crate, NZXT CAM, Fan Xpert) | In progress, in [files/spark-controller](../files/spark-controller). Not tried on real hardware yet. |
| [spark-backup.md](spark-backup.md) | Spark Backup: snapshots of /home on a schedule, a copy on another drive, restore a file | In progress, in [files/spark-backup](../files/spark-backup). Checked on the real /home 2026-11-24 without root: it is found as a Btrfs subvolume, drives are listed (0.1.2 now refuses a drive mounted read-only, so D: is not offered), the schedule is off. Making a snapshot, the copy to a drive and restore need a polkit click and are not tried. |
| [spark-disks.md](spark-disks.md) | Spark Disks: drives and partitions, SMART health, USB image writer (replaces GNOME Disks) | PR open, in [files/spark-disks](../files/spark-disks). Tried on loop devices and, 2026-11-24, on the real drives read-only: the list, partitions, D: shown LOCKED, and SMART health for both NVMe drives and the SATA disk. Format, resize, mount and the USB writer are not tried on real hardware (no stick plugged in). |
| [spark-clock.md](spark-clock.md) | Spark Clock: alarms, timers, stopwatch, world clocks; a systemd user service rings them with the window closed and after a reboot | PR open, optional app, in [files/spark-clock](../files/spark-clock). Version 0.2.0: opt-in wake from suspend through a root helper and polkit action shipped in the image (not yet tried on a booted SparkOS). Tried on the owner's PC with a real notification and sound; the window not yet seen by eye. |
| [spark-games-stores.md](spark-games-stores.md) | Spark Games signs in to Epic, GOG and Amazon and installs Battle.net, EA and Ubisoft itself (replaces Heroic and Lutris) | Merged ([#34](https://github.com/Wolklaw/sparkos/pull/34)), in [files/spark-games](../files/spark-games). Real accounts not tried yet. |
| [spark-firewall.md](spark-firewall.md) | Spark Firewall: on/off, a zone per network, plain-language rules, ports (replaces firewall-config) | In progress, in [files/spark-firewall](../files/spark-firewall); in the image, firewall-config hidden. Read on the real firewalld 2026-11-24 (zones, services, networks, rules match `firewall-cmd`). Writes not tried on a real firewall yet (needs a polkit click). |
| [spark-emoji.md](spark-emoji.md) | Spark Emoji: emoji and symbol picker on Meta+., English and French search, paste into the focused window when the desktop allows it (replaces Plasma's Emoji Selector) | Built 2026-11-23, PR open for the owner, in [files/spark-emoji](../files/spark-emoji); 0.1.0: copying works. On the booted SparkOS (2026-11-24) Meta+. belongs to Spark Emoji alone in KGlobalAccel and the portal offers RemoteDesktop with a keyboard; the actual paste (which asks the owner once) is not tried |
| [spark-notes.md](spark-notes.md) | Spark Notes: quick notes and a clipboard history on Meta+V, a watcher that survives the window (replaces Plasma's Klipper) | Built 2026-11-24, PR open for the owner, in [files/spark-notes](../files/spark-notes); 0.1.0: tried on the owner's PC with the real clipboard, but the Meta+V takeover and Klipper's removal from the tray are untested on a booted SparkOS |
| [spark-audio.md](spark-audio.md) | Spark Audio: outputs, microphones, per-app volume and routing, mic test, a simple EQ and Focusrite Scarlett controls (replaces Focusrite Control and a separate mixer; Plasma's volume applet stays in the tray) | Built 2026-11-24, PR open for the owner, in [files/spark-audio](../files/spark-audio); 0.1.0: tried on the owner's PC; volume, mute and moving an app's stream tried live on the FiiO DAC-E10 on 2026-11-24 and restored. The Scarlett page stays hidden and is not relevant: the owner no longer has a Scarlett |
| [spark-tray.md](spark-tray.md) | Spark Tray: network, Bluetooth, power, printer and volume tray icons (replaces plasma-nm, bluedevil, powerdevil's battery applet, plasma-print-manager, plasma-pa's applet) | Merged 2026-11-25 ([#105](https://github.com/Wolklaw/sparkos/pull/105)), in [files/spark-tray](../files/spark-tray); in the image, starts in the Spark session only. Tested with fakes; not tried on real NetworkManager, BlueZ, UPower or CUPS |
| [build-without-bluebuild.md](build-without-bluebuild.md) | SparkOS built from its own Containerfile, side by side with the BlueBuild build | Merged ([#15](https://github.com/Wolklaw/sparkos/pull/15)); the real build uses the Containerfile since 2026-11-20 ([docs/building.md](../docs/building.md)) |

## Optional apps install on their own

SparkOS is atomic: `/usr` is read-only on a running machine, so an optional app can't install there
the way the image build does. Each optional app must install for one user with no root:

- `install.sh --user` installs to `~/.local/lib/spark-<name>/`, `~/.local/bin/spark-<name>`,
  `~/.local/share/applications/` and `~/.local/share/icons/`, and `install.sh --user --uninstall`
  removes exactly what it installed. Missing system packages can't be added with `dnf` on SparkOS, so
  the app must run on what the SparkOS image already has (Python 3, Tk, Pillow, GStreamer, GObject),
  or bundle pure-Python dependencies in its own folder. `--self-test` reports anything missing.
- Keep the system-wide mode (`install.sh --deps`, root) too, so the owner can still decide to move an
  app into the image later.
- A machine-readable `spark-app.json` in the app folder (id, name, one-line description, version,
  size, what it needs) so Spark Store can list it without running it.
- An app is optional when no image build step installs it: there is no `files/scripts/spark-<name>.sh`.
  Don't add one for an optional app. The image build ships its folder read-only at
  `/usr/share/spark-store/sources/spark-<name>` (without `tests/` and `make_icons.py`), installs
  nothing of it, and Spark Store's Install button runs `install.sh --user` from there for the person
  who clicks; Remove runs `install.sh --user --uninstall`. So `install.sh --user` must work from a
  read-only folder: write nothing next to itself (compile Python files in the copy under `~/.local`),
  and copy everything the app needs. See the "Optional Spark apps" section of
  [files/spark-store/README.md](../files/spark-store/README.md).
- New versions reach people with SparkOS updates. Downloading apps between updates (GitHub release
  tarballs checked against SHA256SUMS like FreeSuite, or the owner's own Flatpak repository) is not
  decided and not built; keep the app self-contained in its folder so both stay possible.

## What SparkOS is

An image built on Fedora Kinoite 45 (KDE Plasma 6, Python 3.15) from SparkOS's own
[Containerfile](../Containerfile) (on Bazzite with BlueBuild until November 2026). The system is atomic: `/usr` is read-only on a running
machine, so apps go into the image at build time. Users install other software with Flatpak
(`flatpak install --user`), Spark Store or by double-clicking a downloaded file
([sparkos-open-package](../files/system/usr/bin/sparkos-open-package)).

**App policy (owner's decision):** SparkOS preinstalls only the owner's own apps (Soot, FreeSuite,
Spark Snip, Spark Media); more Spark apps are optional, through the future Spark Portal. No other company's or project's app ships in the image. An app
may *offer* to install a third-party app (Steam, Discord...), but only from Flathub, only when the
user clicks, and it must say plainly whose app it is.

**Speed rule:** the owner does not want SparkOS to feel sluggish. Each app should open in well under a
second, use near-zero CPU when idle, and never block its window while it works.

## Follow the existing Spark apps

[Spark Media](../files/spark-media) and [Spark Snip](../files/spark-snip) are the pattern. Copy their
shape:

- `files/spark-<name>/`: `spark_<name>.py` (entry point), a `spark<name>/` package (`__init__.py`
  with `APP_ID`, `APP_NAME`, `VERSION`; `app.py`, `core.py`, `widgets.py`...), `install.sh`
  (`--deps`, `--prefix /usr/lib/spark-<name>`, `--no-test`), `make_icons.py`, `icons/`,
  `dev.wolklaw.Spark<Name>.desktop`, `tests/` (unittest), `README.md`.
- **Not** `files/scripts/spark-<name>.sh`, the recipe, or the boot test: optional apps stay out of the
  image. (Spark Media's `files/scripts/spark-media.sh` shows what that would look like if the owner
  later moves one in.)
- `.github/workflows/spark-<name>.yml`: install and test in a `fedora:latest` container, UI tests
  under Xvfb. Copy [spark-media.yml](../.github/workflows/spark-media.yml). Add a second job that
  pulls `ghcr.io/wolklaw/sparkos:latest`, runs `install.sh --user` as a normal user inside it,
  then `--self-test`, then `--uninstall`, to prove the app works on real SparkOS without root.
- App ID `dev.wolklaw.Spark<Name>`, command `/usr/bin/spark-<name>`, settings in
  `~/.config/spark-<name>/`, log in `~/.local/state/spark-<name>/`, cache in `~/.cache/spark-<name>/`.
- Every app has `--version` and `--self-test` (no display needed; checks what it depends on).

## Look

The owner's house style is the `wolklaw-design` skill (load it): the desktop/tool-app variant, BotWatch
palette, mono type, uppercase micro-labels, sharp 3px corners, and the magenta/cyan channel slip as
the only decoration (on headings, on events, on errors). Copy `widgets.py` from Spark Media (`T`,
`Glitch`, `GlitchText`, `IconButton`, `Mark`, `Strip`, `pick_mono`) rather than writing new widgets,
so the apps look like one family. Icons are drawn by `make_icons.py`, never copied art.

Copy: plain verbs, not corny, honest about what works and what doesn't. Write user-facing strings in
one place so a French translation can be added (the owner is in Quebec).

## Working in this repo

- Other sessions work in this folder at the same time. **Stage explicit paths only; never
  `git add -A` or `git add .`**.
- Work on a branch (`spark-<name>`) and open a pull request for the owner to merge. Don't push to
  `main`.
- Never commit `cosign.key`.
- Times for the owner are in Eastern (Quebec), not UTC.
- Don't list the app as part of SparkOS in [README.md](../README.md) or [PLAN.md](../PLAN.md); it's
  optional. Mark the brief's status in the table above when the PR is open.
| [spark-camera.md](spark-camera.md) | Spark Camera: webcam preview, photos with a countdown, video with sound, and a voice recorder | PR open, optional app, in [files/spark-camera](../files/spark-camera). Version 0.1.0: tried with a C920 and a QuadCast for the engine; the window mostly on a test pattern and tone. |
| [spark-clips.md](spark-clips.md) | Spark Clips: instant replay for games, the last 30 s saved on Meta+Alt+G, a clip library with trim (optional app) | Merged ([#100](https://github.com/Wolklaw/sparkos/pull/100)), optional app, in [files/spark-clips](../files/spark-clips). Version 0.1.0: the engine tried on a test pattern with the GPU and software encoders; the real portal dialog, a real game and the key press not yet tried. |
| [spark-boxes.md](spark-boxes.md) | Spark Boxes: virtual machines on libvirt, Windows 11 in one screen, SPICE console, snapshots, USB (replaces virt-manager and VirtualBox) | Merged ([#99](https://github.com/Wolklaw/sparkos/pull/99)), in [files/spark-boxes](../files/spark-boxes). Not yet a real Windows 11 install or a booted SparkOS |
| [spark-fonts.md](spark-fonts.md) | Spark Fonts: see, install and remove fonts, import from Windows (replaces KDE's font page and viewer) | Merged ([#98](https://github.com/Wolklaw/sparkos/pull/98)), in [files/spark-fonts](../files/spark-fonts) |
| [kde-stage1-remove-apps.md](kde-stage1-remove-apps.md) | KDE stage 1: remove the hidden apps (Konsole, Ark, KDE Connect, Discover, kinfocenter, GNOME Disks, firewall-config, ...) | Merged ([#101](https://github.com/Wolklaw/sparkos/pull/101)) |
| [spark-compositor.md](spark-compositor.md) | Spark compositor, experimental: a wlroots session `spark-wl` next to Plasma (stage 4 of replacing KDE) | Merged ([#106](https://github.com/Wolklaw/sparkos/pull/106)), in [files/spark-compositor](../files/spark-compositor). Headless tests only; never run on a real GPU or the owner's monitors |
| [kde-stage1-remove-apps.md](kde-stage1-remove-apps.md) | KDE stage 1: remove the hidden apps (Konsole, Ark, KDE Connect, Discover, kinfocenter, GNOME Disks, firewall-config, ...) | Merged 2026-11-25 ([#101](https://github.com/Wolklaw/sparkos/pull/101)) |
| [spark-settings-no-kcm.md](spark-settings-no-kcm.md) | Spark Settings 1.1.0: every page native, no KDE modules opened (stage 2 of Replacing KDE) | Merged 2026-11-25 ([#102](https://github.com/Wolklaw/sparkos/pull/102)). Backends tested against fakes only, not a live Plasma session. |
| [spark-clips.md](spark-clips.md) | Spark Clips: instant replay for games, the last 30 s saved on Meta+Alt+G, a clip library with trim (optional app) | Brief written 2026-11-24, not built |
| [spark-boxes.md](spark-boxes.md) | Spark Boxes: virtual machines on libvirt, Windows 11 in one screen, SPICE console, snapshots, USB (replaces virt-manager and VirtualBox) | Brief written 2026-11-24, not built |
| [spark-fonts.md](spark-fonts.md) | Spark Fonts: see, install and remove fonts, import from Windows (replaces KDE's font page and viewer) | PR open |
| [spark-shell.md](spark-shell.md) | Spark Shell and the Spark login session: panel, tray, notifications, launcher, wallpaper, OSD on KWin (stage 3 of replacing KDE) | Merged 2026-11-25 ([#104](https://github.com/Wolklaw/sparkos/pull/104)), in [files/spark-shell](../files/spark-shell); a second session on the login screen, Plasma still the default. Tested headless only |
| [spark-compositor.md](spark-compositor.md) | Spark compositor, experimental: a wlroots session `spark-wl` next to Plasma (stage 4 of replacing KDE) | Merged 2026-11-25 ([#106](https://github.com/Wolklaw/sparkos/pull/106)), in [files/spark-compositor](../files/spark-compositor). Headless tests only; never run on a real GPU or the owner's monitors |
| [spark-accessibility.md](spark-accessibility.md) | Spark Accessibility and input methods: Orca and AT-SPI, keyboard aids, text size, high contrast, magnifier, fcitx5, on-screen keyboard, accessible sign-in | Brief written 2026-12-05, not built |
| [spark-session.md](spark-session.md) | Spark session security pieces: polkit agent, greetd sign-in screen (off until `spark greeter enable`), lock screen check | Merged 2026-11-25 ([#107](https://github.com/Wolklaw/sparkos/pull/107)), in [files/spark-session](../files/spark-session). No Spark lock: KWin has no ext-session-lock. Nothing tried on real hardware |
