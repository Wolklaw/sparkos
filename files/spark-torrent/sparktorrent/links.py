"""What the app is handed: magnet: links, .torrent files (a path or a file:// URI, the way a
browser or the file manager passes them), and nothing else. No libtorrent here, so it is checked
before anything starts."""

import os
import re
from typing import List, NamedTuple, Optional
from urllib.parse import parse_qs, unquote, urlsplit

MAX_TORRENT_FILE = 32 * 1024 * 1024     # a .torrent bigger than this is not a .torrent

_HASH = re.compile(r'^urn:(btih:([0-9a-fA-F]{40}|[A-Za-z2-7]{32})|btmh:1220[0-9a-fA-F]{64})$')


class Item(NamedTuple):
    kind: str          # 'magnet', 'file' or 'bad'
    value: str         # the magnet link, the file's path, or what was given
    reason: str = ''   # for 'bad': 'not_magnet', 'no_hash', 'missing', 'too_big', 'web', 'unknown'


def classify(arg: str, cwd: Optional[str] = None) -> Item:
    arg = (arg or '').strip()
    low = arg.lower()
    if low.startswith('magnet:'):
        return Item('magnet', arg) if magnet_hashes(arg) else Item('bad', arg, 'no_hash')
    if low.startswith(('http://', 'https://')):
        return Item('bad', arg, 'web')
    path = arg
    if low.startswith('file://'):
        parts = urlsplit(arg)
        if parts.netloc not in ('', 'localhost'):
            return Item('bad', arg, 'unknown')
        path = unquote(parts.path)
    elif re.match(r'^[a-z][a-z0-9+.-]*:', low) and not os.path.exists(arg):
        return Item('bad', arg, 'unknown')
    if not path:
        return Item('bad', arg, 'unknown')
    path = os.path.abspath(os.path.join(cwd or os.getcwd(), os.path.expanduser(path)))
    if not os.path.isfile(path):
        return Item('bad', path, 'missing')
    try:
        if os.path.getsize(path) > MAX_TORRENT_FILE:
            return Item('bad', path, 'too_big')
    except OSError:
        return Item('bad', path, 'missing')
    return Item('file', path)


def classify_all(args: List[str], cwd: Optional[str] = None) -> List[Item]:
    return [classify(a, cwd) for a in args if a and a.strip()]


def _params(uri: str):
    query = uri.split('?', 1)[1] if '?' in uri else ''
    return parse_qs(query, keep_blank_values=False)


def magnet_hashes(uri: str) -> List[str]:
    """The info hashes (xt=urn:btih / urn:btmh) a magnet link names; [] if it names none."""
    return [xt for xt in _params(uri).get('xt', []) if _HASH.match(xt.strip())]


def magnet_name(uri: str) -> str:
    """The name the link carries (dn=), or the start of its hash; '' for neither."""
    params = _params(uri)
    for dn in params.get('dn', []):
        dn = dn.strip()
        if dn:
            return dn[:200]
    for xt in magnet_hashes(uri):
        return xt.rsplit(':', 1)[-1][:16].lower()
    return ''


def find_in_text(text: str) -> Optional[str]:
    """The first magnet link in some pasted text, if any."""
    m = re.search(r'magnet:\?[^\s"\'<>]+', text or '', re.IGNORECASE)
    return m.group(0) if m and magnet_hashes(m.group(0)) else None
