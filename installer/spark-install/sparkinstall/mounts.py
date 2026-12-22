"""Unmounts the mounted partitions of the disks the backend is about to scan (runs as root).

The live medium is never touched: any disk that holds a live mount point (the root, the live image
or the installer's own repo mounts) is left alone. Commands are argv lists with no shell. The
installer's udev rule keeps the live session from automounting internal disks in the first place;
this step covers whatever is already mounted, such as a Windows partition a file manager opened.
"""

import os
import subprocess
import sys
import time

UMOUNT = "/usr/bin/umount"
UNMOUNT_PREFIX = "Could not unmount "
SYS_BLOCK = "/sys/class/block"

# Mount points that belong to the live session or the install media. A disk holding one is live.
LIVE_MOUNTS = frozenset({"/", "/sysroot", "/mnt/sysroot", "/run/rootfsbase", "/run/install/repo",
                         "/run/install/source", "/run/initramfs/live", "/run/initramfs/fsroot"})
LIVE_PREFIXES = ("/run/initramfs/", "/run/rootfsbase/", "/run/install/")
TIMEOUT_S = 60


class UnmountError(Exception):
    """A mounted partition could not be unmounted. str() is the sentence the Disk page shows."""

    def __init__(self, device, message):
        super().__init__(message)
        self.device = device


class Mount:
    __slots__ = ("source", "mountpoint", "fstype")

    def __init__(self, source, mountpoint, fstype):
        self.source = source
        self.mountpoint = mountpoint
        self.fstype = fstype

    def __eq__(self, other):
        return isinstance(other, Mount) and (self.source, self.mountpoint, self.fstype) == (
            other.source, other.mountpoint, other.fstype)

    def __repr__(self):
        return f"Mount({self.source!r}, {self.mountpoint!r}, {self.fstype!r})"


def _unescape(text):
    """/proc/mounts escapes space, tab, newline and backslash as \\040 style octal."""
    out = []
    i = 0
    while i < len(text):
        if text[i] == "\\" and text[i + 1:i + 4].isdigit() and len(text[i + 1:i + 4]) == 3:
            out.append(chr(int(text[i + 1:i + 4], 8)))
            i += 4
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def parse_mounts(text):
    rows = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 3:
            continue
        rows.append(Mount(_unescape(fields[0]), _unescape(fields[1]), fields[2]))
    return rows


def is_live_mount(mountpoint):
    return mountpoint in LIVE_MOUNTS or mountpoint.startswith(LIVE_PREFIXES)


def unmount_plan(mounts, disk_of):
    """(targets, live_disks). disk_of(source) gives the disk a /dev source belongs to, or None.
    Targets are mounted block partitions of disks that are not live, deepest mount point first."""
    live = set()
    for m in mounts:
        if is_live_mount(m.mountpoint):
            disk = disk_of(m.source) if m.source.startswith("/dev/") else None
            if disk:
                live.add(disk)
    targets = []
    for m in mounts:
        if not m.source.startswith("/dev/") or is_live_mount(m.mountpoint):
            continue
        disk = disk_of(m.source)
        if not disk or disk in live:
            continue
        targets.append(m)
    targets.sort(key=lambda m: m.mountpoint.count("/"), reverse=True)
    return targets, live


def sysfs_disk_of(source, sys_block=SYS_BLOCK):
    """The disk name for a /dev/<name> partition (or the whole disk); None for anything else."""
    name = os.path.basename(source)
    path = os.path.join(sys_block, name)
    if not os.path.exists(path):
        return None
    if not os.path.exists(os.path.join(path, "partition")):
        return name
    return os.path.basename(os.path.dirname(os.path.realpath(path)))


def read_proc_mounts(path="/proc/self/mounts"):
    with open(path, encoding="utf-8") as f:
        return parse_mounts(f.read())


def run_umount(argv):
    """True when the command ran and exited 0. argv only; never a shell."""
    try:
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=TIMEOUT_S, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def _sentence(device):
    return (f"{UNMOUNT_PREFIX}{device}: close what is using it, then try again. "
            f"Impossible de démonter {device} : fermez ce qui l'utilise, puis réessayez.")


LOG_PATH = "/run/spark-install/unmount.log"


def _append_log(line):
    """One line per step in the run's log, read from the root debug shell in tests of the ISO. Best
    effort: a log that cannot be written never stops the install."""
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + line + "\n")
    except OSError:
        pass


class Unmounter:
    """Unmounts the scanned disks' partitions. Each dependency is injected for tests."""

    def __init__(self, read_mounts=read_proc_mounts, disk_of=sysfs_disk_of, run=run_umount, log=None):
        self._read = read_mounts
        self._disk_of = disk_of
        self._run = run
        self._log = log or _append_log

    def clear(self):
        rows = self._read()
        targets, live = unmount_plan(rows, self._disk_of)
        self._log(f"mounts seen: {len(rows)}; live disks: {', '.join(sorted(live)) or 'none'}; "
                  f"to unmount: {', '.join(m.source for m in targets) or 'none'}")
        for m in targets:
            ok = self._run([UMOUNT, m.mountpoint])
            still = [r.mountpoint for r in self._read() if r.mountpoint == m.mountpoint]
            self._log(f"umount {m.mountpoint} -> {'ok' if ok and not still else 'failed'}")
            if not ok or still:
                print(f"spark-install-backend: {m.source} is still mounted", file=sys.stderr)
                raise UnmountError(m.source, _sentence(m.source))
        still = [t.source for t in targets if any(r.mountpoint == t.mountpoint for r in self._read())]
        self._log(f"still mounted: {', '.join(still) or 'none'}")
