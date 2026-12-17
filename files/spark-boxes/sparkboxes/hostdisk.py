"""A whole drive of this PC, given to a machine as its disk: a Windows installed on its own drive
runs in a machine where it is, without being copied (`spark-boxes --import /dev/nvme0n1`).

The drive is refused when it holds the running system or a protected Windows drive (a letter set to
ro in /etc/sparkos/windows-drives.conf: SparkOS never writes to it, and neither may a machine). While any part of it is
mounted on this PC, the machine may be made but not started: two systems writing one file system
destroys it, and a read-only mount here still reads stale data while Windows writes. Everything
reads sysfs, /dev/disk/by-id, udev's database and /proc/self/mountinfo, so the tests point it at a
made-up tree."""

import json
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set

from . import usbdev

WINDOWS_DRIVES = '/run/sparkos/windows-drives.json'
WINDOWS_DRIVES_CONF = '/etc/sparkos/windows-drives.conf'
WINDOWS_LETTERS = '/var/lib/sparkos/windows-drive-letters.json'


@dataclass
class HostDrive:
    name: str                 # nvme0n1, sda
    path: str                 # the stable /dev/disk/by-id link, else /dev/<name>
    model: str = ''
    serial: str = ''
    size: int = 0             # bytes
    parts: List[str] = field(default_factory=list)        # nvme0n1p1 ...
    mounts: List[str] = field(default_factory=list)       # where the drive or its parts are mounted
    fs_types: Dict[str, str] = field(default_factory=dict)  # part -> udev's ID_FS_TYPE
    refused: str = ''         # '', 'system' or 'protected' (usbdev.refusal without 'mounted')

    @property
    def nvme(self) -> bool:
        return self.name.startswith('nvme')

    @property
    def bitlocker(self) -> bool:
        return any(t.lower() == 'bitlocker' for t in self.fs_types.values())

    @property
    def windows_like(self) -> bool:
        """An NTFS partition and an EFI one (vfat), the way Windows installs itself."""
        types = {t.lower() for t in self.fs_types.values()}
        return bool(types & {'ntfs', 'bitlocker'}) and 'vfat' in types

    def label(self) -> str:
        gb = self.size / 1e9
        return f"{self.model or self.name} ({gb:.0f} GB, {self.name})"


def _read(path: str) -> str:
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            return f.read().strip()
    except OSError:
        return ''


def _udev(udev: str, numbers: str) -> Dict[str, str]:
    """udev's properties for a block device (E: lines of /run/udev/data/b<major>:<minor>)."""
    props = {}
    for line in _read(os.path.join(udev, f"b{numbers}")).splitlines():
        if line.startswith('E:') and '=' in line:
            key, value = line[2:].split('=', 1)
            props[key] = value
    return props


def _stable_path(name: str, dev: str) -> str:
    """The /dev/disk/by-id link with the model and serial in it, so the machine keeps the same
    drive when the kernel numbers them differently at the next boot."""
    by_id = os.path.join(dev, 'disk', 'by-id')
    target = os.path.join(dev, name)
    found = []
    try:
        links = os.listdir(by_id)
    except OSError:
        links = []
    for link in links:
        full = os.path.join(by_id, link)
        try:
            real = os.path.realpath(full)
        except OSError:
            continue
        if real != target and os.path.basename(real) != name:
            continue
        generic = link.startswith(('nvme-eui.', 'nvme-nvme.', 'wwn-')) or link.endswith('_1')
        found.append((generic, len(link), link))
    return os.path.join(by_id, sorted(found)[0][2]) if found else target


def protected_partuuids(letters: Optional[Set[str]] = None, drives_json: str = WINDOWS_DRIVES,
                        letters_json: str = WINDOWS_LETTERS) -> Set[str]:
    """The partition GUIDs of the protected letters (usbdev.protected_letters), from what
    sparkos-windows-drives found this boot and the letters it keeps across boots: a protected
    drive is recognised even when it is off, locked or unmounted."""
    letters = usbdev.protected_letters() if letters is None else letters
    found: Set[str] = set()
    if not letters:
        return found
    try:
        with open(drives_json, 'r', encoding='utf-8') as f:
            for e in json.load(f):
                if isinstance(e, dict) and e.get('letter') in letters and e.get('partuuid'):
                    found.add(str(e['partuuid']).lower())
    except (OSError, ValueError, TypeError):
        pass
    try:
        with open(letters_json, 'r', encoding='utf-8') as f:
            saved = json.load(f)
        if isinstance(saved, dict):
            found.update(str(g).lower() for l, g in saved.items() if l in letters and g)
    except (OSError, ValueError):
        pass
    return found


def _btrfs_siblings(sysfs: str, part: str) -> List[str]:
    """The other devices of a mounted multi-device btrfs that `part` belongs to: a mount names
    only one of them."""
    root = os.path.join(sysfs, 'fs', 'btrfs')
    for fs in _listdir(root):
        members = _listdir(os.path.join(root, fs, 'devices'))
        if part in members:
            return [m for m in members if m != part]
    return []


def inspect(source: str, sysfs: str = '/sys', dev: str = '/dev', udev: str = '/run/udev/data',
            mountinfo: Optional[str] = None, protected_uuids: Optional[Set[str]] = None) -> HostDrive:
    """The whole drive behind `source` (/dev/nvme0n1 or one of its /dev/disk/by-id links).
    Raises ValueError for anything that isn't a whole drive of this PC. A part held by something
    else (LUKS, LVM, RAID) counts as in use even when nothing on it is mounted."""
    real = os.path.realpath(source)
    name = os.path.basename(real)
    if not real.startswith(os.path.realpath(dev) + '/') and not real.startswith(dev + '/'):
        raise ValueError(f"{source} isn't a drive under {dev}")
    block = os.path.join(sysfs, 'class', 'block', name)
    if not os.path.isdir(block):
        raise ValueError(f"{source} isn't a drive of this PC")
    if os.path.exists(os.path.join(block, 'partition')):
        parent = os.path.basename(os.path.dirname(os.path.realpath(block)))
        raise ValueError(f"{source} is a partition: give the whole drive ({os.path.join(dev, parent)}), "
                         "the way Windows boots from it")
    if name.startswith(('loop', 'zram', 'dm-', 'md', 'sr')):
        raise ValueError(f"{source} isn't a physical drive")
    if mountinfo is None:
        mountinfo = _read('/proc/self/mountinfo')
    by_numbers = usbdev.mounts_by_device(mountinfo)
    by_source = mounts_by_source(mountinfo)
    parts = sorted((p for p in _listdir(block)
                    if p.startswith(name) and os.path.exists(os.path.join(block, p, 'partition'))),
                   key=lambda p: (len(p), p))
    if protected_uuids is None:
        protected_uuids = protected_partuuids()
    mounts: List[str] = []
    fs_types: Dict[str, str] = {}
    holds_protected = False

    def add(found):
        if found not in mounts:
            mounts.append(found)
    for part in [name] + parts:
        here = block if part == name else os.path.join(block, part)
        numbers = _read(os.path.join(here, 'dev'))
        holders = _holders(sysfs, part)
        siblings = [(s, _read(os.path.join(sysfs, 'class', 'block', s, 'dev')))
                    for s in _btrfs_siblings(sysfs, part)]
        for user in [(part, numbers)] + holders + siblings:
            for found in by_numbers.get(user[1], []) + by_source.get(user[0], []):
                add(found)
        for holder, _numbers in holders:
            add(f"[used by {holder}]")
        props_part = _udev(udev, numbers) if numbers else {}
        if props_part.get('ID_PART_ENTRY_UUID', '').lower() in protected_uuids:
            holds_protected = True
        fs_type = props_part.get('ID_FS_TYPE', '')
        if fs_type:
            fs_types[part] = fs_type
        if fs_type == 'swap' and _swapped_on(os.path.join(dev, part)):
            mounts.append('[SWAP]')
    props = _udev(udev, _read(os.path.join(block, 'dev')))
    serial = (props.get('ID_SERIAL_SHORT') or _read(os.path.join(block, 'device', 'serial'))).strip()
    model = (_read(os.path.join(block, 'device', 'model')) or props.get('ID_MODEL', '')).strip()
    size = int(_read(os.path.join(block, 'size')) or 0) * 512
    refused = 'protected' if holds_protected else usbdev.refusal(mounts)
    return HostDrive(name=name, path=_stable_path(name, dev), model=model, serial=serial, size=size,
                     parts=parts, mounts=mounts, fs_types=fs_types,
                     refused='' if refused == 'mounted' else refused)


def _listdir(path: str) -> List[str]:
    try:
        return os.listdir(path)
    except OSError:
        return []


def mounts_by_source(mountinfo: str) -> Dict[str, List[str]]:
    """device name (nvme1n1p4, dm-0) -> mount points, from the mount source after ' - '. A btrfs
    subvolume's mount carries an anonymous device number, so the numbers alone miss it."""
    found: Dict[str, List[str]] = {}
    for line in mountinfo.splitlines():
        head, sep, tail = line.partition(' - ')
        fields, extra = head.split(), tail.split()
        if not sep or len(fields) < 5 or len(extra) < 2 or not extra[1].startswith('/dev/'):
            continue
        try:
            name = os.path.basename(os.path.realpath(extra[1]))
        except OSError:
            continue
        found.setdefault(name, []).append(fields[4].replace('\\040', ' '))
    return found


def _holders(sysfs: str, name: str, depth: int = 0) -> List[tuple]:
    """(name, 'major:minor') of what sits on top of a device (LUKS, LVM), all the way up."""
    if depth > 8:
        return []
    found = []
    for holder in _listdir(os.path.join(sysfs, 'class', 'block', name, 'holders')):
        found.append((holder, _read(os.path.join(sysfs, 'class', 'block', holder, 'dev'))))
        found += _holders(sysfs, holder, depth + 1)
    return found


def _swapped_on(path: str, swaps: str = '/proc/swaps') -> bool:
    return any(line.split()[0] == path for line in _read(swaps).splitlines()[1:] if line.split())


def drives(sysfs: str = '/sys', dev: str = '/dev', udev: str = '/run/udev/data',
           mountinfo: Optional[str] = None, protected_uuids: Optional[Set[str]] = None) -> List[HostDrive]:
    """This PC's whole physical drives (not USB sticks' CD part, loop, zram or RAM disks)."""
    found = []
    for name in sorted(_listdir(os.path.join(sysfs, 'class', 'block'))):
        try:
            found.append(inspect(os.path.join(dev, name), sysfs, dev, udev, mountinfo, protected_uuids))
        except ValueError:
            continue
    return found


def windows_letters(path: str = WINDOWS_DRIVES) -> Dict[str, str]:
    """mount point -> Windows drive letter, from what sparkos-windows-drives wrote at boot."""
    try:
        with open(path, 'r', encoding='utf-8') as f:
            entries = json.load(f)
    except (OSError, ValueError):
        return {}
    return {e['mountpoint']: e['letter'] for e in entries
            if isinstance(e, dict) and e.get('mountpoint') and e.get('letter')}


def mounted_message(drive: HostDrive, letters_path: str = WINDOWS_DRIVES) -> str:
    """What to tell the person when the drive is mounted here: which mounts, and how to turn the
    SparkOS Windows drives off for good (they come back at every boot otherwise)."""
    letters = windows_letters(letters_path)
    ours = sorted({letters[m] for m in drive.mounts if m in letters})
    where = ', '.join(drive.mounts)
    text = (f"{drive.label()} is open on this PC ({where}). Two systems using one drive at once "
            "destroy its files, so the machine can't start until nothing here uses it.")
    if ours:
        lines = '\n'.join(f"  {letter} off" for letter in ours)
        text += (f"\nSparkOS opens it as {', '.join(l + ':' for l in ours)} at every start. Add to "
                 f"{WINDOWS_DRIVES_CONF}:\n{lines}\nthen run: sudo systemctl restart "
                 "sparkos-windows-drives")
    else:
        plain = [m for m in drive.mounts if not m.startswith('[')]
        if plain:
            text += "\nUnmount it first (Spark Disks, or: sudo umount " + ' '.join(plain) + ")."
        else:
            text += "\nClose what holds it first (an unlocked encrypted volume, LVM, RAID or swap)."
    return text
