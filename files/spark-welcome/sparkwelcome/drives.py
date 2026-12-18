"""Your drives, open at every start: what the Drives step shows and does.

Windows drives (NTFS, BitLocker) are opened by SparkOS itself at every boot
(sparkos-windows-drives.service, /run/sparkos/windows-drives.json): this only reads its report.

Other drives with files on them (exFAT, FAT32, ext4, Btrfs, XFS) get an /etc/fstab line through
udisks (Block.AddConfigurationItem, called through Gio so the desktop asks for the password),
then are mounted. Only ever adds a line and mounts: never formats, never removes anything.
No window code."""

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from .core import log, run
from .strings import t

STATE = os.environ.get('SPARKOS_WINDOWS_DRIVES_STATE', '/run/sparkos/windows-drives.json')
CONF = '/etc/sparkos/windows-drives.conf'
FSTAB = os.environ.get('SPARK_WELCOME_FSTAB', '/etc/fstab')
BASE = '/var/mnt'
LSBLK_CMD = ['lsblk', '-J', '-b', '-o',
             'NAME,PATH,TYPE,FSTYPE,LABEL,UUID,PARTTYPE,MOUNTPOINTS,SIZE,HOTPLUG,PARTUUID']

DATA_FS = {'exfat', 'vfat', 'ext4', 'ext3', 'ext2', 'btrfs', 'xfs', 'f2fs'}
OWNER_FS = {'exfat', 'vfat'}          # no owners on disk: mounted as the user
ESP_TYPE = 'c12a7328-f81f-11d2-ba4b-00a0c93ec93b'
# A disk with its own EFI System Partition holds an operating system: its Linux partitions are that
# system's (another SparkOS, Bazzite...), not drives to open. Its NTFS ones are Windows drives.
LINUX_FS = {'ext2', 'ext3', 'ext4', 'btrfs', 'xfs', 'f2fs'}
SKIP_PARTTYPES = {
    ESP_TYPE,                                  # EFI system
    'e3c9e316-0b5c-4db8-817d-f92df00215ae',   # Microsoft reserved
    'de94bba4-06d1-4d40-a16a-bfd50179d6ac',   # Windows Recovery
    '21686148-6449-6e6f-744e-656564454649',   # BIOS boot
    '0657fd6d-a4ab-43c4-84e5-0933c84b4f4f',   # Linux swap
}
SYSTEM_MOUNTS = {'/', '/boot', '/boot/efi', '/efi', '/var', '/home', '/sysroot', '/usr', '/etc',
                 '/sysroot/ostree/deploy', '[SWAP]'}
SKIP_DEVICE_TYPES = {'loop', 'rom', 'crypt', 'lvm'}


# ─── Windows drives (opened by SparkOS at boot) ──────────────

@dataclass
class WindowsDrive:
    letter: str
    label: str
    device: str
    mountpoint: str
    mode: str          # rw, ro, off
    problem: str

    @property
    def name(self) -> str:
        return f"{self.letter}:" if self.letter else (self.label or os.path.basename(self.device))

    @property
    def by_choice(self) -> bool:
        """Read-only because the conf says so, not because read-write failed."""
        return self.mode == 'ro' and not self.problem

    @property
    def locked(self) -> bool:
        return 'bitlocker' in self.problem.lower()

    @property
    def hibernated(self) -> bool:
        return self.mode == 'ro' and 'read-write failed' in self.problem


def parse_windows_drives(text: str) -> List[WindowsDrive]:
    try:
        data = json.loads(text)
    except ValueError:
        return []
    out = []
    for e in data if isinstance(data, list) else []:
        if not isinstance(e, dict):
            continue
        out.append(WindowsDrive(str(e.get('letter') or ''), str(e.get('label') or ''),
                                str(e.get('device') or ''), str(e.get('mountpoint') or ''),
                                str(e.get('mode') or 'off'), str(e.get('problem') or '')))
    out.sort(key=lambda d: (d.letter == '', d.letter, d.label))
    return out


def windows_drives(path: Optional[str] = None) -> Optional[List[WindowsDrive]]:
    """None when SparkOS hasn't reported (the service isn't there or hasn't run) or the report
    can't be read."""
    try:
        with open(path or STATE, encoding='utf-8') as f:
            text = f.read()
        json.loads(text)
    except (OSError, ValueError):          # ValueError: not JSON, or not UTF-8
        return None
    return parse_windows_drives(text)


# ─── Other drives (added to /etc/fstab here) ─────────────────

@dataclass
class OtherDrive:
    name: str
    path: str
    fstype: str
    label: str
    uuid: str
    partuuid: str
    size: int
    mountpoints: Tuple[str, ...]
    added: bool = False            # already in /etc/fstab
    target: str = ''               # the folder it will open at, once picked

    @property
    def title(self) -> str:
        return self.label or os.path.basename(self.path)

    @property
    def open_now(self) -> str:
        return self.mountpoints[0] if self.mountpoints else ''


def _fstab_sources(text: str) -> Set[str]:
    out = set()
    for line in text.splitlines():
        fields = line.split()
        if fields and not fields[0].startswith('#'):
            out.add(fields[0])
    return out


def _source_keys(drive: OtherDrive) -> Set[str]:
    keys = {drive.path}
    if drive.uuid:
        keys |= {f'UUID={drive.uuid}', f'/dev/disk/by-uuid/{drive.uuid}'}
    if drive.partuuid:
        keys |= {f'PARTUUID={drive.partuuid}', f'/dev/disk/by-partuuid/{drive.partuuid}'}
    if drive.label:
        keys |= {f'LABEL={drive.label}', f'/dev/disk/by-label/{drive.label}'}
    return keys


def in_fstab(drive: OtherDrive, fstab_text: str) -> bool:
    return bool(_fstab_sources(fstab_text) & _source_keys(drive))


def fstab_has(drive: OtherDrive, point: str, fstab_text: str) -> bool:
    """A line for this drive that opens it at this folder (fstab writes a space as \\040)."""
    keys = _source_keys(drive)
    for line in fstab_text.splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[0] in keys and fields[1].replace('\\040', ' ') == point:
            return True
    return False


def parse_other_drives(lsblk_json: str, fstab_text: str = '') -> List[OtherDrive]:
    """Partitions with files on them that aren't Windows drives, aren't part of SparkOS itself,
    and aren't plugged in by USB (those open by themselves when plugged in)."""
    try:
        devices = json.loads(lsblk_json).get('blockdevices') or []
    except (ValueError, AttributeError):
        return []
    out: List[OtherDrive] = []

    def walk(devs: Iterable[dict], hotplug: bool) -> None:
        devs = [d for d in devs or [] if isinstance(d, dict)]
        system_disk = any((d.get('parttype') or '').lower() == ESP_TYPE for d in devs)
        for d in devs:
            plugged = hotplug or bool(d.get('hotplug'))
            name = d.get('name') or ''
            kind = (d.get('type') or '').lower()
            if name.startswith(('zram', 'loop', 'sr')) or kind in SKIP_DEVICE_TYPES:
                continue
            walk(d.get('children'), plugged)
            fstype = (d.get('fstype') or '').lower()
            if plugged or fstype not in DATA_FS or (system_disk and fstype in LINUX_FS):
                continue
            if (d.get('parttype') or '').lower() in SKIP_PARTTYPES:
                continue
            points = tuple(p for p in (d.get('mountpoints') or []) if p)
            if any(p in SYSTEM_MOUNTS or p.startswith(('/sysroot', '/boot', '/usr')) for p in points):
                continue
            drive = OtherDrive(name, d.get('path') or f'/dev/{name}', fstype, d.get('label') or '',
                               d.get('uuid') or '', d.get('partuuid') or '', int(d.get('size') or 0),
                               points)
            drive.added = in_fstab(drive, fstab_text)
            out.append(drive)

    walk(devices, False)
    return out


def list_other_drives() -> Tuple[List[OtherDrive], str]:
    code, out, err = run(LSBLK_CMD, timeout=15)
    if code != 0:
        return [], err.strip() or out.strip()
    return parse_other_drives(out, read_fstab()), ''


def read_fstab() -> str:
    """/etc/fstab as text. A damaged line (bytes that aren't UTF-8) never stops the page."""
    try:
        with open(FSTAB, encoding='utf-8', errors='replace') as f:
            return f.read()
    except OSError:
        return ''


def safe_name(text: str) -> str:
    """Same rule as sparkos-windows-drives: one safe folder name, or ''."""
    name = re.sub(r'[^a-z0-9._-]+', '-', text.lower()).strip('-.')
    return name if re.fullmatch(r'[a-z0-9][a-z0-9._-]*', name) else ''


def folder_for(drive: OtherDrive, taken: Set[str]) -> str:
    name = safe_name(drive.label) or safe_name(drive.uuid[:8]) or safe_name(drive.name) or 'drive'
    base, n = name, 2
    while name in taken:
        name, n = f'{base}-{n}', n + 1
    taken.add(name)
    return os.path.join(BASE, name)


def taken_names(base: str = BASE) -> Set[str]:
    try:
        return {n.lower() for n in os.listdir(base)}
    except OSError:
        return set()


def mount_options(fstype: str, uid: int, gid: int) -> str:
    opts = ['nosuid', 'nodev', 'nofail', 'x-gvfs-show', 'x-mount.mkdir', 'x-systemd.device-timeout=10s']
    if fstype in OWNER_FS:
        opts += [f'uid={uid}', f'gid={gid}', 'umask=077']
    return ','.join(opts)


def source_for(drive: OtherDrive) -> str:
    if drive.uuid:
        return f'UUID={drive.uuid}'
    if drive.partuuid:
        return f'PARTUUID={drive.partuuid}'
    return drive.path


def fstab_details(drive: OtherDrive, point: str, opts: str) -> Dict[str, Any]:
    """The fstab item UDisks writes: its text fields are NUL-terminated byte strings ("ay")."""
    def z(text: str) -> bytes:
        return text.encode('utf-8') + b'\0'
    return {'fsname': z(source_for(drive)), 'dir': z(point), 'type': z(drive.fstype),
            'opts': z(opts), 'freq': 0, 'passno': 0}


# Through Gio, not the gdbus command-line tool: GLib 2.90.2's gdbus corrupts <b'...'> arguments
# (UDisks received fragments of gdbus's own argv as fsname and dir, and wrote them to /etc/fstab).
# Gio sends the bytes as they are. See docs/superpowers/specs/2026-12-18-post-migration-fixes-design.md.
def _udisks_add(block_name: str, details: Dict[str, Any]) -> None:
    """Ask UDisks to add the line to /etc/fstab (it asks for the password). Raises RuntimeError."""
    import gi
    gi.require_version('Gio', '2.0')
    from gi.repository import Gio, GLib
    item = {k: GLib.Variant('ay', v) if isinstance(v, bytes) else GLib.Variant('i', v)
            for k, v in details.items()}
    params = GLib.Variant('((sa{sv})a{sv})', (('fstab', item), {}))
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        bus.call_sync('org.freedesktop.UDisks2', f'/org/freedesktop/UDisks2/block_devices/{block_name}',
                      'org.freedesktop.UDisks2.Block', 'AddConfigurationItem', params, None,
                      Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION, 300000, None)
    except GLib.Error as exc:
        raise RuntimeError(exc.message) from exc


def explain_error(text: str) -> str:
    low = text.lower()
    if 'notauthorized' in low or 'not authorized' in low or 'dismissed' in low or 'cancel' in low:
        return t('drives.err.password')
    if 'wrong fs type' in low or 'bad superblock' in low or 'needs repair' in low:
        return t('drives.err.damaged')
    line = next((ln for ln in reversed(text.strip().splitlines()) if ln.strip()), '')
    return f"{t('drives.err.generic')} {line}".strip()


def add_drive(drive: OtherDrive, point: str) -> Tuple[str, str]:
    """(where it is open now or '', problem or ''). Adds the line, then opens it there."""
    opts = mount_options(drive.fstype, os.getuid(), os.getgid())
    if not drive.added:
        try:
            _udisks_add(drive.name, fstab_details(drive, point, opts))
        except RuntimeError as exc:
            log.warning("fstab add for %s failed: %s", drive.path, exc)
            return '', explain_error(str(exc))
        if not fstab_has(drive, point, read_fstab()):
            log.warning("fstab add for %s reported success but the line isn't there", drive.path)
            return '', t('drives.err.not_written')
        log.info("added %s to fstab at %s (%s)", drive.path, point, opts)
        drive.added = True
    if drive.open_now and drive.open_now != point:
        run(['udisksctl', 'unmount', '-b', drive.path], timeout=60)
    code, out, err = run(['udisksctl', 'mount', '-b', drive.path], timeout=180)
    if code == 0 or 'already mounted' in (err + out).lower():
        where = point if os.path.ismount(point) else (_mounted_at(out) or point)
        drive.mountpoints = (where,)
        if not os.access(where, os.W_OK):
            return where, t('drives.not_writable')
        return where, ''
    log.warning("mount %s failed (%s): %s %s", drive.path, code, out.strip(), err.strip())
    return '', t('drives.added_next_start')


_MOUNTED = re.compile(r'Mounted \S+ at (.+?)\.?\s*$', re.M)


def _mounted_at(text: str) -> str:
    m = _MOUNTED.search(text)
    return m.group(1).strip() if m else ''
