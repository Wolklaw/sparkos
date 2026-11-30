"""The hub protocol, shared by the hub, the agent and Spark Connect
(docs/spark-connect-hub-protocol.md).

Standard library only, no Tk, no imports from this package: the hub and the agent install this
one file next to themselves and import it as a top-level module.

Every request is signed with HMAC-SHA256 under the sender's own key, and so is every response
that carries data. A signature covers the protocol tag, the method, the path with its query, the
key id, a timestamp, a random nonce and the SHA-256 of the body, so nothing in a message can be
changed, moved to another path or replayed. TLS (Cloudflare's, in front of the hub) is a second
layer; this one does not depend on it."""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import shlex
import time
from typing import Any, Dict, List, Optional, Tuple

PROTO = 'SCHUB1'
SKEW_S = 120                    # how far a request's time may be from the hub's clock
NONCE_BYTES = 16
MAX_BODY = 256 * 1024           # a probe is about 10 KB; nothing legitimate comes near this
POLL_MAX_S = 25                 # a long-poll holds the connection this long at most
COMMAND_TTL_S = 90              # a command nobody picked up by then is dropped
ROLES = ('device', 'owner')
STALE_S = 75                    # a device that has not reported for this long counts as silent

H_KEY, H_TIME, H_NONCE, H_SIG = 'X-SC-Key', 'X-SC-Time', 'X-SC-Nonce', 'X-SC-Sig'

# what a device may be asked to do: this list is the whole of it. The agent checks it again
# with its own config; the hub never sends anything else and the agent refuses anything else.
ACTIONS = ('restart', 'logs')
# a tablet (kiosk app) is a device of kind 'tablet', fixed when its key is enrolled. Its list is
# separate and nothing is shared: a PC refuses these, a tablet refuses the ones above.
KINDS = ('pc', 'tablet')
TABLET_ACTIONS = ('reload', 'generic', 'restart_app', 'banner')

KEY_ID = re.compile(r'^[a-z0-9][a-z0-9-]{0,31}$')
UNIT = re.compile(r'^[A-Za-z0-9][A-Za-z0-9@._\-]{0,127}$')
CURSOR = re.compile(r'^[A-Za-z0-9=;:_\-.]{1,300}$')
LOG_LINES_MAX = 300


class ProtoError(ValueError):
    pass


def new_key() -> str:
    """A fresh 256-bit key, as 64 hex characters."""
    return secrets.token_hex(32)


def body_hash(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def _mac(key_hex: str, text: str) -> str:
    return hmac.new(bytes.fromhex(key_hex), text.encode('utf-8'), hashlib.sha256).hexdigest()


def request_text(method: str, path: str, key_id: str, ts: str, nonce: str, body: bytes) -> str:
    return '\n'.join((PROTO, method.upper(), path, key_id, ts, nonce, body_hash(body)))


def response_text(status: int, nonce: str, body: bytes) -> str:
    """Bound to the request's nonce, so a recorded response can't answer a later request."""
    return '\n'.join((PROTO + 'R', str(status), nonce, body_hash(body)))


def sign_request(key_id: str, key_hex: str, method: str, path: str, body: bytes = b'',
                 now: Optional[float] = None, nonce: Optional[str] = None) -> Dict[str, str]:
    ts = str(int(time.time() if now is None else now))
    nonce = nonce or secrets.token_hex(NONCE_BYTES)
    return {H_KEY: key_id, H_TIME: ts, H_NONCE: nonce,
            H_SIG: _mac(key_hex, request_text(method, path, key_id, ts, nonce, body))}


def check_request(key_hex: str, method: str, path: str, headers: Dict[str, str],
                  body: bytes) -> bool:
    """True when the signature matches. Time and nonce are the hub's job (it keeps state)."""
    try:
        want = _mac(key_hex, request_text(method, path, headers[H_KEY], headers[H_TIME],
                                          headers[H_NONCE], body))
    except (KeyError, ValueError):
        return False
    return hmac.compare_digest(want, headers.get(H_SIG, ''))


def sign_response(key_hex: str, status: int, nonce: str, body: bytes) -> str:
    return _mac(key_hex, response_text(status, nonce, body))


def check_response(key_hex: str, status: int, nonce: str, body: bytes, sig: str) -> bool:
    try:
        return hmac.compare_digest(_mac(key_hex, response_text(status, nonce, body)), sig or '')
    except ValueError:
        return False


# ─── credentials: what enrollment gives a device or an owner's PC ─────────────

def make_credential(url: str, key_id: str, key_hex: str) -> str:
    """The one-line blob the hub prints once at enrollment: 'sc1.' + base64url of JSON."""
    raw = json.dumps({'url': url, 'id': key_id, 'key': key_hex}, separators=(',', ':'))
    return 'sc1.' + base64.urlsafe_b64encode(raw.encode()).decode().rstrip('=')


def parse_credential(blob: str) -> Dict[str, str]:
    blob = blob.strip()
    if not blob.startswith('sc1.'):
        raise ProtoError("not a Spark Connect hub credential (it starts with sc1.)")
    try:
        text = blob[4:]
        data = json.loads(base64.urlsafe_b64decode(text + '=' * (-len(text) % 4)))
        url, key_id, key = data['url'], data['id'], data['key']
        bytes.fromhex(key)
    except (ValueError, KeyError, TypeError) as exc:
        raise ProtoError("the credential is damaged") from exc
    if not (isinstance(url, str)
            and url.startswith(('https://', 'http://127.0.0.1', 'http://localhost'))):
        raise ProtoError("the credential's hub address must be https:// (or a local test address)")
    if not (isinstance(key_id, str) and KEY_ID.match(key_id)) or len(key) != 64:
        raise ProtoError("the credential is damaged")
    return {'url': url.rstrip('/'), 'id': key_id, 'key': key}


def write_private(path: str, text: str) -> None:
    """Write a secret file readable by its owner only, replacing it atomically."""
    tmp = f"{path}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(text)
    os.replace(tmp, path)


# ─── command parameters, checked by the hub and again by the agent ────────────

def check_command(cmd: Any, kind: str = 'pc') -> Dict[str, Any]:
    """The command as a clean dict, or ProtoError. Only the fixed actions of that kind of
    device, only plain names."""
    if not isinstance(cmd, dict):
        raise ProtoError("a command is an object")
    action = cmd.get('action')
    if kind == 'tablet':
        if action not in TABLET_ACTIONS:
            raise ProtoError(f"unknown action {action!r} for a tablet")
        if action == 'banner':
            on = cmd.get('on')
            if not isinstance(on, bool):
                raise ProtoError("banner needs on: true or false")
            return {'action': 'banner', 'on': on}
        return {'action': action}
    if action not in ACTIONS:
        raise ProtoError(f"unknown action {action!r}")
    unit = cmd.get('unit')
    if not isinstance(unit, str) or not UNIT.match(unit):
        raise ProtoError("unit is not a plain unit name")
    if unit.endswith('.service'):
        unit = unit[:-8]
    clean: Dict[str, Any] = {'action': action, 'unit': unit}
    if action == 'logs':
        lines = cmd.get('lines', 100)
        if not isinstance(lines, int) or isinstance(lines, bool) \
                or not 1 <= lines <= LOG_LINES_MAX:
            raise ProtoError(f"lines should be 1 to {LOG_LINES_MAX}")
        clean['lines'] = lines
        cursor = cmd.get('cursor')
        if cursor is not None:
            if not isinstance(cursor, str) or not CURSOR.match(cursor):
                raise ProtoError("cursor is not a journal cursor")
            clean['cursor'] = cursor
    return clean


# ─── the probe's settings, set above probe.sh (the ones the SSH transport sets) ──────

def probe_head(units: List[str], tunnel: str = '', log_lines: int = 5) -> str:
    values = {'SC_UNITS': ' '.join(units), 'SC_USER_UNITS': '', 'SC_TUNNEL': tunnel,
              'SC_FAILOVER_DIR': '', 'SC_ACTIVE_UNIT': '', 'SC_NETMON_LOG': '',
              'SC_LOCAL_URLS': '', 'SC_LOG_LINES': str(int(log_lines)), 'SC_DESKTOP': ''}
    return ''.join(f"{k}={shlex.quote(v)}\n" for k, v in values.items())


def split_path(path: str) -> Tuple[str, Dict[str, str]]:
    """'/v1/x?wait=5' -> ('/v1/x', {'wait': '5'}); plain, no escapes (the protocol uses none)."""
    base, _, query = path.partition('?')
    pairs = [p.partition('=') for p in query.split('&') if p]
    return base, {k: v for k, _, v in pairs}
