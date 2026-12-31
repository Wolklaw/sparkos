"""Games installed by Epic's own Linux launcher (read only): shown as installed, and Play hands
them to that launcher, which signs in and runs the anti-cheat.

It keeps one JSON object per line in installations.jsonl. The last line for an installationId
is its current state.
"""

import glob
import json
import os
from typing import Any, Dict, List

from . import stores
from .core import Game, home

PROGRAM = 'epic-games-launcher'                  # Epic's .deb
APPIMAGE = 'Applications/EpicGamesLauncher*.AppImage'


def records_path(base: str) -> str:
    return os.path.join(base, '.local', 'share', 'com.epicgames.eglv2', 'installations.jsonl')


def records(path: str) -> List[Dict[str, Any]]:
    """Finished installs whose folder is still there."""
    latest: Dict[str, Dict[str, Any]] = {}
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            for line in f:
                try:
                    item = json.loads(line)
                except ValueError:
                    continue                       # a line still being written
                if isinstance(item, dict) and item.get('installationId'):
                    latest[str(item['installationId'])] = item
    except OSError:
        return []
    return [r for r in latest.values()
            if r.get('complete') is True and r.get('namespace') != 'ue'      # Unreal Engine tools
            and all(isinstance(r.get(k), str) and r[k] for k in ('dir', 'itemId', 'artifactId'))
            and os.path.isdir(r['dir'])]


def scan(base: str, watch: List[str]) -> List[Game]:
    path = records_path(base)
    watch.append(path)
    found = records(path)
    if not found:
        return []
    owned = stores.load_owned('epic')
    titles = {g['app']: g.get('title') for g in owned['games']}
    games = []
    for rec in found:
        app = rec['artifactId']
        uri = f'com.epicgames.launcher://apps/{rec.get("namespace", "")}:{rec["itemId"]}:{app}?action=launch'
        games.append(Game(key=f'epic:{app}', title=titles.get(app) or app, source='epic',
                          install_dir=rec['dir'], cover=stores._cover_for('epic', app, owned),
                          store_id=app, launch={'egl': uri}))
    return games


def program(which) -> str:
    """Epic's launcher: the installed package, else the newest AppImage in ~/Applications."""
    found = which(PROGRAM)
    if found:
        return found
    images = [p for p in glob.glob(os.path.join(home(), APPIMAGE)) if os.access(p, os.X_OK)]
    return max(images, key=os.path.getmtime) if images else ''
