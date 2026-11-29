"""Folders, settings, the log, and numbers for people."""

import json
import logging
import os
import sys
import tempfile
from logging.handlers import RotatingFileHandler
from typing import Any, Dict, Optional

from . import APP_NAME, APP_SLUG, VERSION
from .lang import local_units, ui_language

log = logging.getLogger(APP_SLUG)

# Peers reach this PC on one fixed port, so the firewall rule (spark-torrent.xml) can name it.
PORT = 51413
RATIOS = ('0', '1', '2', 'none')          # stop sharing: when done, at 1.0, at 2.0, never
DOWN_LIMITS = (0, 1024, 5120, 20480)      # KB/s, 0 = no limit
UP_LIMITS = (0, 100, 500, 1024)

DEFAULTS: Dict[str, Any] = {
    'folder': '',              # '' = the Downloads folder
    'ask': True,               # show the add box for each new download
    'ratio': '1',
    'down_kb': 0,
    'up_kb': 0,
}


def home() -> str:
    return os.path.expanduser('~')


def _dir(variable: str, fallback: str, create: bool = True) -> str:
    base = os.environ.get(variable) or os.path.join(home(), fallback)
    path = os.path.join(base, APP_SLUG)
    if create:
        try:
            os.makedirs(path, mode=0o700, exist_ok=True)
        except OSError:
            pass
    return path


def config_dir(create: bool = True) -> str:
    return _dir('XDG_CONFIG_HOME', '.config', create)


def data_dir(create: bool = True) -> str:
    return _dir('XDG_DATA_HOME', os.path.join('.local', 'share'), create)


def state_dir(create: bool = True) -> str:
    return _dir('XDG_STATE_HOME', os.path.join('.local', 'state'), create)


def runtime_dir() -> str:
    """Where the single-window socket lives: XDG_RUNTIME_DIR (only you can read it)."""
    base = os.environ.get('XDG_RUNTIME_DIR')
    if base and os.path.isdir(base):
        return base
    return state_dir()


def downloads_dir() -> str:
    """The Downloads folder xdg-user-dirs set up (Téléchargements in French), else ~/Downloads."""
    config = os.environ.get('XDG_CONFIG_HOME') or os.path.join(home(), '.config')
    try:
        with open(os.path.join(config, 'user-dirs.dirs'), encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line.startswith('XDG_DOWNLOAD_DIR='):
                    value = line.split('=', 1)[1].strip().strip('"')
                    value = value.replace('$HOME', home())
                    if value and value.rstrip('/') != home().rstrip('/'):
                        return value
    except OSError:
        pass
    return os.path.join(home(), 'Downloads')


def setup_logging() -> None:
    if log.handlers:
        return
    log.setLevel(logging.INFO)
    try:
        handler = RotatingFileHandler(os.path.join(state_dir(), f'{APP_SLUG}.log'),
                                      maxBytes=256 * 1024, backupCount=1, encoding='utf-8')
        handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)-7s %(message)s'))
        log.addHandler(handler)
    except OSError:
        log.addHandler(logging.NullHandler())
    log.info("--- %s %s starting (python %s) ---", APP_NAME, VERSION, sys.version.split()[0])


def reduced_motion() -> bool:
    """True when animations are turned off in Spark Settings (appearance.json) or by env."""
    if os.environ.get('SPARK_TORRENT_REDUCED_MOTION', '').lower() in ('1', 'true', 'yes'):
        return True
    base = os.environ.get('XDG_CONFIG_HOME') or os.path.join(home(), '.config')
    try:
        with open(os.path.join(base, 'spark', 'appearance.json'), encoding='utf-8') as f:
            return json.load(f).get('animations', True) is False
    except (OSError, ValueError, AttributeError):
        return False


# ── settings ──

def _clean(raw: Any) -> Dict[str, Any]:
    out = dict(DEFAULTS)
    if not isinstance(raw, dict):
        return out
    if isinstance(raw.get('folder'), str):
        out['folder'] = raw['folder']
    if isinstance(raw.get('ask'), bool):
        out['ask'] = raw['ask']
    if raw.get('ratio') in RATIOS:
        out['ratio'] = raw['ratio']
    if raw.get('down_kb') in DOWN_LIMITS:
        out['down_kb'] = raw['down_kb']
    if raw.get('up_kb') in UP_LIMITS:
        out['up_kb'] = raw['up_kb']
    return out


def settings_path() -> str:
    return os.path.join(config_dir(), 'settings.json')


def load_settings() -> Dict[str, Any]:
    try:
        with open(settings_path(), encoding='utf-8') as f:
            return _clean(json.load(f))
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save_settings(settings: Dict[str, Any]) -> None:
    write_json(settings_path(), _clean(settings))


def write_json(path: str, value: Any) -> None:
    """Write through a temporary file, so a crash never leaves half a file."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix='.tmp-')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(value, f, indent=1, sort_keys=True)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def save_folder(settings: Dict[str, Any]) -> str:
    return settings.get('folder') or downloads_dir()


def free_space(folder: str) -> Optional[int]:
    """Bytes free on the drive that holds folder (or would hold it, if it doesn't exist yet)."""
    path = os.path.abspath(folder or '/')
    while not os.path.isdir(path):
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent
    try:
        st = os.statvfs(path)
    except OSError:
        return None
    return st.f_bavail * st.f_frsize


def ratio_limit(value: str) -> Optional[float]:
    """'1' -> 1.0, 'none' -> None (share for as long as the download is in the list)."""
    return None if value == 'none' else float(value)


# ── numbers ──

def human_size(n: float) -> str:
    """1536 -> '1.5 KB' (powers of 1024, the way file managers count), in the PC's language."""
    n = float(max(0, n))
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if n < 1024 or unit == 'TB':
            if unit == 'B':
                text = f"{int(n)} B"
            elif n < 10:
                text = f"{n:.1f} {unit}"
            else:
                text = f"{n:.0f} {unit}"
            return local_units(text)
        n /= 1024
    return local_units(f"{n:.0f} TB")


def human_rate(n: float) -> str:
    """Bytes per second -> '1.2 MB/s'; nothing moving -> ''."""
    if n < 512:
        return ''
    return human_size(n) + '/s'


def pct(fraction: float) -> str:
    value = 100.0 * max(0.0, min(1.0, fraction))
    text = f"{value:.1f}%" if 0 < value < 100 else f"{value:.0f}%"
    return local_units(text)


def ratio_text(value: float) -> str:
    text = f"{value:.2f}"
    return text.replace('.', ',') if ui_language() == 'fr' else text


def eta(seconds: Optional[float]) -> str:
    """Seconds left -> '42 s', '12 min', '3 h 20', '2 d'; unknown -> ''."""
    if seconds is None or seconds < 0 or seconds > 100 * 86400:
        return ''
    s = int(seconds)
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min"
    if s < 86400:
        return f"{s // 3600} h {s % 3600 // 60:02d}"
    day = 'j' if ui_language() == 'fr' else 'd'
    return f"{s // 86400} {day}"


def home_short(path: str) -> str:
    """'/home/me/x' (or the real '/var/home/me/x') -> '~/x'."""
    for h in (home(), os.path.realpath(home())):
        h = h.rstrip(os.sep)
        if path == h:
            return '~'
        if h and path.startswith(h + os.sep):
            return '~' + path[len(h):]
    return path
