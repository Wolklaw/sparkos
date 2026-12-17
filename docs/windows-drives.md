# Your Windows drives on SparkOS

SparkOS opens your Windows drives by itself at every start, before you sign in, at the same place each time, under their Windows letters:

| Windows | SparkOS |
|---|---|
| `C:\` | `/var/mnt/c` (also `/mnt/c`) |
| `E:\Personal Projects` | `/var/mnt/e/Personal Projects` |
| `D:\` | `/var/mnt/d`, **read-only** |

The letters come from Windows itself (its registry file on C:), so they match what you see in Windows. A drive with no letter appears under its label. SparkOS saves the letters in `/var/lib/sparkos/windows-drive-letters.json`, so after you erase the Windows drive the others keep their letter and their folder (E: stays at `/var/mnt/e`). The files belong to you, so Git, Claude Code and your apps can use them like any other folder.

## Read-write, read-only or off

`/etc/sparkos/windows-drives.conf` says what each letter gets: `rw`, `ro` or `off`, with `*` for the rest. SparkOS ships with every drive read-write. To keep a drive read-only (`D ro`) or leave it unmounted (`D off`):

```bash
sudo nano /etc/sparkos/windows-drives.conf
sudo systemctl restart sparkos-windows-drives
```

To protect one folder instead of a whole drive, give it its own line: `D:\Archive ro` (any case, spaces allowed, `/` or `\`). SparkOS mounts that folder read-only over itself, so nothing in SparkOS can change or delete what's in it, and the rest of the drive stays read-write. Take the line out and restart the service to unlock it. Windows itself can still write there when you start it. A Spark Boxes machine isn't stopped by a locked folder, only by a drive set to `ro`.

Read-write needs Windows to shut down fully. **Keep Fast Startup off in Windows** (Control Panel, Power Options, "Choose what the power buttons do"). If Windows was hibernated or didn't shut down cleanly, SparkOS opens that drive read-only and says why in `/run/sparkos/windows-drives.json` and in `journalctl -b -u sparkos-windows-drives`. Shut Windows down normally once and restart into SparkOS to fix it.

Drives locked with BitLocker are left closed.

To run the Windows on one of these drives in a Spark Boxes machine, turn its letter `off` here first: see [windows-in-spark-boxes.md](windows-in-spark-boxes.md).

## What uses it

- **Claude Code**: the app menu's Claude Code asks which folder to open (your home folder the first time, then the last one used); a project on a Windows drive is under `/var/mnt/<letter>`. With Nova installed (it isn't part of SparkOS: `bash "/var/mnt/e/Personal Projects/JARVIS/linux/install.sh" --user`), your Windows Claude Code setup is shared: global `CLAUDE.md`, skills, settings, and each project's memory and session history, so `claude --resume` finds the sessions you had on Windows. See [claude-code.md](claude-code.md).
- **Programs** can read `/run/sparkos/windows-drives.json`: one entry per drive with `letter`, `label`, `device`, `partuuid`, `mountpoint`, `mode` (`rw`, `ro` or `off`) and `problem`.
