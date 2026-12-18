"""The sidebar's places: your folders, the Windows drives SparkOS mounts in /var/mnt,
removable drives, the Trash and the folders you pinned."""

import json
import os
import re
import shutil
from typing import Dict, List, Optional

from .core import home
from .network import is_remote

TRASH = 'trash:///'                 # the Trash isn't a real folder; the view lists it itself


class Place:
    __slots__ = ('key', 'label', 'path', 'icon', 'removable', 'device', 'unmounted', 'uuid')

    def __init__(self, key: str, label: str, path: str, icon: str = 'folder',
                 removable: bool = False, device: str = '', unmounted: bool = False,
                 uuid: str = ''):
        self.key, self.label, self.path, self.icon = key, label, path, icon
        self.removable, self.device, self.unmounted, self.uuid = \
            removable, device, unmounted, uuid

    def __repr__(self) -> str:
        return f"Place({self.key!r}, {self.path!r})"


def user_dirs() -> Dict[str, str]:
    """XDG_*_DIR from ~/.config/user-dirs.dirs (the names change with the language: a French
    desktop has ~/Bureau and ~/Téléchargements)."""
    h = home()
    out = {'DESKTOP': os.path.join(h, 'Desktop'), 'DOCUMENTS': os.path.join(h, 'Documents'),
           'DOWNLOAD': os.path.join(h, 'Downloads'), 'PICTURES': os.path.join(h, 'Pictures'),
           'MUSIC': os.path.join(h, 'Music'), 'VIDEOS': os.path.join(h, 'Videos')}
    base = os.environ.get('XDG_CONFIG_HOME') or os.path.join(h, '.config')
    try:
        with open(os.path.join(base, 'user-dirs.dirs'), encoding='utf-8') as f:
            for line in f:
                m = re.match(r'^\s*XDG_([A-Z]+)_DIR\s*=\s*"(.*)"\s*$', line)
                if m:
                    value = m.group(2).replace('$HOME', h)
                    if os.path.isabs(value) and os.path.normpath(value) != os.path.normpath(h):
                        out[m.group(1)] = value
    except OSError:
        pass
    return out


def home_places(t) -> List[Place]:
    dirs = user_dirs()
    places = [Place('home', t('place.home'), home(), 'home')]
    for key, name, icon in (('DESKTOP', 'place.desktop', 'desktop'),
                            ('DOCUMENTS', 'place.documents', 'document'),
                            ('DOWNLOAD', 'place.downloads', 'download'),
                            ('PICTURES', 'place.pictures', 'image'),
                            ('MUSIC', 'place.music', 'audio'),
                            ('VIDEOS', 'place.videos', 'video')):
        path = dirs.get(key)
        if path and os.path.isdir(path):
            places.append(Place(key.lower(), t(name), path, icon))
    games = os.path.join(home(), 'Games')
    if os.path.isdir(games):
        places.append(Place('games', t('place.games'), games, 'game'))
    return places


def _mounts() -> List[List[str]]:
    out = []
    try:
        with open('/proc/self/mounts', encoding='utf-8', errors='replace') as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 3:
                    out.append([p.replace('\\040', ' ').replace('\\011', '\t')
                                for p in parts[:4]])
    except OSError:
        pass
    return out


def _labels() -> Dict[str, str]:
    """/dev/sdb1 -> 'Games', from /dev/disk/by-label."""
    out = {}
    folder = '/dev/disk/by-label'
    try:
        for name in os.listdir(folder):
            target = os.path.realpath(os.path.join(folder, name))
            label = re.sub(r'\\x([0-9a-fA-F]{2})', lambda m: chr(int(m.group(1), 16)), name)
            out[target] = label
    except OSError:
        pass
    return out


STATE = os.environ.get('SPARKOS_WINDOWS_DRIVES_STATE', '/run/sparkos/windows-drives.json')


def _reported_drives(t, state: str, mounted: Dict[str, str]) -> Optional[List[Place]]:
    """The drives the Windows drives service mounted, from its report: "D: Scrap" for a
    lettered drive; one with no known letter (letter "", mounted as /var/mnt/<label>) shows its
    label, or its folder's name. None when there is no readable report."""
    try:
        with open(state, encoding='utf-8') as f:
            entries = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(entries, list):
        return None
    out = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        path = str(entry.get('mountpoint') or '')
        letter = str(entry.get('letter') or '')
        if not path or (path not in mounted and not os.path.ismount(path)):
            continue
        label = str(entry.get('label') or '')
        folder = os.path.basename(path.rstrip('/'))
        if re.fullmatch(r'[A-Za-z]', letter):
            text = t('place.drive', letter=letter.upper()) + (f' {label}' if label else '')
        else:
            text = label or folder
        out.append(Place(f'drive-{(letter or folder).lower()}', text, path, 'drive',
                         device=str(entry.get('device') or mounted.get(path, ''))))
    return out


def windows_drives(t, mounts_root: str = '/var/mnt', state: str = STATE) -> List[Place]:
    """Every Windows partition SparkOS mounted at boot, from the Windows drives service's report.
    Without one: one-letter folders in /var/mnt. Shown while mounted."""
    mounted = {m[1]: m[0] for m in _mounts()}
    reported = _reported_drives(t, state, mounted)
    if reported is not None:
        return reported
    out = []
    try:
        names = sorted(os.listdir(mounts_root))
    except OSError:
        return out
    labels = _labels()
    for name in names:
        if not re.fullmatch(r'[a-z]', name):
            continue
        path = os.path.join(mounts_root, name)
        if path not in mounted and not os.path.ismount(path):
            continue
        device = mounted.get(path, '')
        label = labels.get(os.path.realpath(device), '') if device else ''
        text = t('place.drive', letter=name.upper())
        if label:
            text = f"{text} {label}"
        out.append(Place(f'drive-{name}', text, path, 'drive', device=device))
    return out


def drives(t, mounts_root: str = '/var/mnt', state: str = STATE) -> List[Place]:
    """The sidebar's Drives: SparkOS's own disk ("C: SparkOS", opening /), the Windows drives,
    then every other drive mounted directly in /var/mnt (a Linux games drive, a drive Spark
    Welcome added), shown while mounted. The system disk keeps its letter only while no
    Windows drive is C:."""
    listed = windows_drives(t, mounts_root, state)
    seen = {p.path for p in listed}
    root = mounts_root.rstrip('/')
    labels: Optional[Dict[str, str]] = None
    others = []
    for device, target, *_rest in _mounts():
        if os.path.dirname(target.rstrip('/')) != root or target in seen \
                or not device.startswith('/dev/'):
            continue
        seen.add(target)
        if labels is None:
            labels = _labels()
        name = os.path.basename(target.rstrip('/'))
        label = labels.get(os.path.realpath(device), '')
        if re.fullmatch(r'[A-Za-z]', name):
            text = t('place.drive', letter=name.upper()) + (f' {label}' if label else '')
        else:
            text = label or name
        others.append(Place(f'drive-{name.lower()}', text, target, 'drive', device=device))
    others.sort(key=lambda p: (len(os.path.basename(p.path)) != 1, p.label.lower()))
    c_taken = any(p.key == 'drive-c' for p in listed + others)
    system = Place('drive-sparkos', 'SparkOS' if c_taken else
                   t('place.drive', letter='C') + ' SparkOS', '/', 'drive')
    return [system] + listed + others


def removable_drives(t) -> List[Place]:
    """USB sticks, SD cards and other drives the desktop mounted for you
    (/run/media/<you>/<label>)."""
    out = []
    user = os.environ.get('USER') or os.path.basename(home())
    roots = (f'/run/media/{user}/', '/media/')
    for device, target, _fstype, *_rest in _mounts():
        if target.startswith(roots) and target.count('/') >= 3:
            label = os.path.basename(target)
            out.append(Place(f'mount-{target}', label, target, 'usb', removable=True,
                             device=device))
    return out


def pinned_places(paths: List[str]) -> List[Place]:
    out = []
    for path in paths:
        label = os.path.basename(path.rstrip('/')) or path
        out.append(Place(f'pin-{path}', label, path, 'pin'))
    return out


def free_space(path: str) -> Optional[tuple]:
    """(free, total) bytes, or None. Never asks a network place (it could take a minute)."""
    if is_remote(path):
        return None
    try:
        usage = shutil.disk_usage(_measured_at(path))
        return usage.free, usage.total
    except OSError:
        return None


def _measured_at(path: str) -> str:
    """Where to measure free space for path. SparkOS's / is a read-only image (composefs, an
    overlay) that always reads as full; the disk it lives on is mounted at /sysroot."""
    if mount_point(path) != '/':
        return path
    entries = _mounts()
    root = next((m for m in reversed(entries) if m[1] == '/'), None)
    if root and root[2] in ('overlay', 'composefs') and any(m[1] == '/sysroot' for m in entries):
        return '/sysroot'
    return path


def network_places(t, servers: List[Dict[str, str]], gdrive: str) -> List[Place]:
    """The sidebar's Network group. A place here isn't a folder: its key starts with 'net-'
    and the sidebar connects to it when clicked. gdrive: 'none' | 'no-account' | 'ready'."""
    out = [Place(f"net-server-{b['url']}", b['name'], b['url'], 'network') for b in servers]
    out.append(Place('net-connect', t('net.connect'), '', 'network'))
    if gdrive == 'ready':
        out.append(Place('net-gdrive', t('net.gdrive'), '', 'network'))
    elif gdrive == 'no-account':
        out.append(Place('net-gdrive-add', t('net.gdrive_add'), '', 'network'))
    return out


def mount_point(path: str) -> str:
    path = os.path.realpath(path)
    while not os.path.ismount(path):
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return path
