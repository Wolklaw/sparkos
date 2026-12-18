# Post-migration fixes (part 1 of 4)

2026-12-18. Approved in conversation with Wolklaw.

## Why

Moving Wolklaw's own PC from Windows to SparkOS-only turned up bugs in Spark Games, Spark Files and Spark
Welcome. Fix them so the next person moving from Windows doesn't hit them. Parts 2-4 (Welcome flow and RuneLite,
Nova in Welcome, publishing Nova to nova-releases) are separate designs.

## What was found (evidence, not guesses)

| Bug | Cause |
|---|---|
| EA app: "installer finished but the launcher wasn't found" | The EA app now installs into a version folder: `EA Desktop/13.847.2.6362/EA Desktop/EADesktop.exe`. `launchers.py` only knows `EA Desktop/EA Desktop/EADesktop.exe`. The install itself worked. |
| Jagex Launcher never installs | The Windows installer stops on "The version of Internet Explorer on this machine is not supported" under UMU-Proton 11, though the prefix reports IE 11. No known fix. Jagex ships a native Linux launcher (beta AppImage) at a stable address: `https://rs-launcher-updates.runescape.com/production/linux/x64/latest/jagex-launcher-beta-linux-x86_64.AppImage` (HTTPS 200, ELF, 138 954 560 bytes on 2026-12-18). It installs RuneLite itself on first Play. |
| No Star Citizen | Spark Games has no RSI Launcher. RSI publishes `https://install.robertsspaceindustries.com/rel/2/latest.yml` (installer name, size, SHA-512). UMU-Proton's protonfixes has `umu-starcitizen` (powershell, vcrun2022, dotnet48, the installer-hang DLL overrides). |
| Spark Files hides drives with no letter | `places.windows_drives()` lists only one-letter folders in `/var/mnt`. A drive with no known letter is mounted under its label (`/var/mnt/games`), so it vanished. `/run/sparkos/windows-drives.json` already lists every drive with letter, label and mountpoint. |
| Spark Welcome wrote two broken `/etc/fstab` lines, then crashed reading them | Reproduced: the `gdbus` command-line tool in GLib 2.90.2 corrupts `<b'…'>` arguments. A fake UDisks service on the session bus received `fsname=b'AddConfigurationItem\x0028\x00'` and `dir=b'dev.test.FstabProbe\x00ot\x00'` (fragments of gdbus's own argv); `type` and `opts` arrived intact. UDisks wrote what it was sent. The same item sent through Gio (`Gio.DBusConnection.call_sync`) arrives intact. The crash after: `list_other_drives()` reads fstab as strict UTF-8. |
| Welcome offered another install's system partitions | The old SparkOS disk's `bazzite_xboot` (ext4) and `sparkos` (btrfs) were listed as "other drives" to open. |
| Welcome said to erase Windows on a PC with no Windows | The `windows` and `erase` steps always show. |

## Approaches

- **fstab:** (a) call UDisks through Gio instead of the gdbus CLI — **chosen**: fixes the cause, no new privileges;
  (b) write fstab through a pkexec helper — more root code for no gain; (c) keep gdbus and check fstab after — leaves a
  corrupt file behind until something cleans it.
- **Jagex:** (a) the official native AppImage — **chosen**: Jagex's own, no Wine, no IE check;
  (b) keep the Windows installer — no known fix for the IE check; (c) Bolt (Flathub) — third party, and SparkOS wants
  fewer third-party parts.
- **Spark Files:** read the drive service's report — **chosen**; guessing from folder names is what broke.

## Design

1. **Spark Games, EA.** An `exes` entry may contain `*`; matches are tried newest version first (natural sort, highest
   wins). EA's entry becomes `drive_c/Program Files/Electronic Arts/EA Desktop/*/EA Desktop/EADesktop.exe`, keeping
   the old exact path too. A tile already registered with a path that no longer exists is found again by `known()`.
2. **Spark Games, Jagex.** Native, like Minecraft, with a new download kind: AppImage. Downloaded over HTTPS from
   `runescape.com` hosts, header `\x7fELF`, size checked, saved as `<prefix_dir>/jagex-launcher.AppImage`, mode 755.
   No umu. The tile starts the AppImage directly. *My call:* an existing Wine `prefixes/jagex` is left alone (not
   deleted); it simply isn't offered any more.
3. **Spark Games, RSI Launcher.** New Wine launcher `rsi`. Installer address read from `latest.yml` (`path` field)
   under `install.robertsspaceindustries.com/rel/2/`; the download is checked against the listed size and SHA-512
   (the only vendor that publishes one). Runs under `GAMEID=umu-starcitizen` (umu_env takes a per-launcher GAMEID).
   Launcher program: `drive_c/Program Files/Roberts Space Industries/RSI Launcher/RSI Launcher.exe`. *Honest note:*
   that path and the install run are untested until it's run on a real PC; the README says so.
4. **Spark Files.** `windows_drives()` reads `/run/sparkos/windows-drives.json`: every mounted entry is listed,
   "E: Games" for a one-letter entry, the label alone for a letterless one. Falls back to today's folder scan when the
   file is missing.
5. **Spark Welcome, fstab.** `add_drive` calls `org.freedesktop.UDisks2.Block.AddConfigurationItem` through Gio with
   NUL-terminated `ay` values and interactive authorization; same 300 s timeout, still off the Tk thread. fstab is
   read with `errors='replace'`, so a damaged line can never stop the page. After adding, the line is read back; if
   it isn't there as sent, Welcome says so instead of "added".
6. **Spark Welcome, other installs.** *My call:* a disk that has its own EFI System Partition is another operating
   system's disk; its ext4/btrfs/xfs partitions aren't offered as "other drives". (Its NTFS partitions are handled by
   the Windows drives service, as today.)
7. **Spark Welcome, no Windows.** When no Windows installation is found, the `windows` and `erase` steps are left out
   of the step list.

Each app: tests first, its `spark-app.json` version bumped, README updated, French next to English. One branch,
one commit per app, one pull request.

## Non-goals

- Welcome's step-by-step install confusion, RuneLite, Nova (parts 2-3).
- Spark Link's `gdbus` fallback (only used when Gio is missing; plain strings).
- Fixing GLib's `gdbus` tool. *Worth reporting upstream* with the reproduction above.
