"""Appearance: wallpaper, cursor and window animations. The wallpaper goes to shell.json (the
Spark shell redraws it), the cursor to a line in compositor.conf (the compositor draws it), and
the animation switch stays in ~/.config/spark/appearance.json ("animations", a bool) where every
Spark app reads it. Text size and fonts: Spark Fonts."""

import glob
import json
import os
import threading
from typing import Dict, List, Tuple

from . import core

CURSOR_SIZES = (24, 32, 36, 48, 64)
THEMES = ('dark', 'light')
SYSTEM_PATH = '/etc/spark/appearance.json'         # the sign-in default; see the helper below
HELPER = '/usr/libexec/spark-appearance-helper'    # root, through polkit (files/system)
# Each write below reads, changes and rewrites appearance.json. The page runs them on worker
# threads, so two clicks at once would lose one unless the writes take turns.
_WRITE = threading.Lock()


def _dirs(sub: str) -> List[str]:
    env = os.environ.get('SPARK_SETTINGS_SHARE_DIRS')
    if env:
        return [os.path.join(d, sub) for d in env.split(os.pathsep) if d]
    data = os.environ.get('XDG_DATA_HOME') or os.path.join(os.path.expanduser('~'), '.local', 'share')
    return [os.path.join(data, sub), f'/usr/share/{sub}']


def wallpapers() -> List[Tuple[str, str]]:
    """(name, picture path) from /usr/share/wallpapers/<name>/contents/images/ (the largest)."""
    found = []
    for d in _dirs('wallpapers'):
        for folder in sorted(glob.glob(os.path.join(d, '*'))):
            pics = [p for p in glob.glob(os.path.join(folder, 'contents', 'images', '*'))
                    if p.lower().endswith(('.jpg', '.jpeg', '.png', '.webp', '.svg'))]
            if pics:
                found.append((os.path.basename(folder), max(pics, key=_pixels)))
    return found


def _pixels(path: str) -> int:
    import re
    m = re.search(r'(\d+)x(\d+)', os.path.basename(path))
    return int(m.group(1)) * int(m.group(2)) if m else 0


def cursor_themes() -> List[str]:
    names = set()
    for d in _dirs('icons') + [os.path.join(os.path.expanduser('~'), '.icons')]:
        for p in glob.glob(os.path.join(d, '*', 'cursors')):
            names.add(os.path.basename(os.path.dirname(p)))
    return sorted(names, key=str.lower)


def _system() -> Dict[str, object]:
    """The sign-in default in /etc/spark/appearance.json ({} when missing or unreadable)."""
    path = os.environ.get('SPARK_APPEARANCE_SYSTEM') or SYSTEM_PATH
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def get() -> Dict[str, object]:
    saved = core.spark_load('appearance')
    system = _system()
    system_theme = system.get('theme') if system.get('theme') in THEMES else 'dark'
    system_glitch = system.get('glitch') is not False
    # the user's own choice wins key by key over the sign-in default
    theme = saved.get('theme') if saved.get('theme') in THEMES else system_theme
    glitch = saved.get('glitch') if isinstance(saved.get('glitch'), bool) else system_glitch
    return {'wallpaper': core.spark_load('shell').get('wallpaper') or saved.get('wallpaper', ''),
            'cursor': saved.get('cursor') or os.environ.get('XCURSOR_THEME') or 'SparkOS-cursors',
            'cursor_size': int(saved.get('cursor_size') or os.environ.get('XCURSOR_SIZE') or 24),
            'animations': saved.get('animations', True),
            'theme': theme, 'glitch': glitch,
            'system_theme': system_theme, 'system_glitch': system_glitch}


def set_wallpaper(path: str) -> bool:
    if not os.path.isfile(path):
        return False
    with _WRITE:
        ok = core.spark_save('appearance', wallpaper=path)
    return core.spark_save('shell', wallpaper=path) and ok      # the shell redraws every screen


def set_cursor(theme: str, size: int) -> bool:
    with _WRITE:
        ok = core.spark_save('appearance', cursor=theme, cursor_size=size)
    from . import inputdev      # a cursor line in compositor.conf, then SIGHUP
    return inputdev.compositor_cursor(theme, size) and ok


def set_animations(on: bool) -> bool:
    with _WRITE:
        return core.spark_save('appearance', animations=bool(on))


def set_theme(theme: str) -> bool:
    if theme not in THEMES:
        return False
    with _WRITE:
        return core.spark_save('appearance', theme=theme)


def set_glitch(on: bool) -> bool:
    with _WRITE:
        return core.spark_save('appearance', glitch=bool(on))


def set_system_default(theme: str, glitch: bool) -> str:
    """The sign-in default: asks for the administrator's password (polkit) and writes
    /etc/spark/appearance.json through the helper. Returns 'saved', 'cancelled' (the password
    prompt was dismissed or not allowed: pkexec exits 126, or 127) or 'failed'."""
    if theme not in THEMES:
        return 'failed'
    rc, _out, err = core.run(['pkexec', HELPER, 'set-default', '--theme', theme,
                              '--glitch', 'on' if glitch else 'off'], timeout=180)
    if rc == 0:
        return 'saved'
    if rc in (126, 127) and 'not installed' not in err:    # 127 "not installed" is a real failure
        return 'cancelled'
    return 'failed'
