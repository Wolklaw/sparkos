#!/usr/bin/env python3
"""Spark Connect hub: the one place every device and the owner's PC meet.

Devices (the dial-out agent, later the tablets) call it; nothing here calls out, and it listens
on loopback only: the Cloudflare tunnel (or a WireGuard peer) is the way in from outside, so no
port is open to the internet. Standard library only.

    spark_hub.py serve  [--listen 127.0.0.1:8787]       run the hub
    spark_hub.py enroll NAME --role device|owner [--kind pc|tablet] --url https://HUB   make a key, print its credential once
    spark_hub.py revoke NAME                            cut one key off, at once (no restart)
    spark_hub.py list                                   keys, who has been seen and when

Messages are signed with each caller's own key (hubproto.py, docs/spark-connect-hub-protocol.md).
The hub holds the keys in $SPARK_HUB_STATE/keys.json (default /var/lib/spark-hub), mode 0600.
Nothing else is stored: probes and commands live in memory, and a device sends a fresh probe
within seconds of a restart."""

import hmac
import json
import os
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (HERE, os.path.join(os.path.dirname(HERE), 'sparkconnect')):   # installed / checkout
    if os.path.exists(os.path.join(_p, 'hubproto.py')):
        sys.path.insert(0, _p)
        break
import hubproto as proto  # noqa: E402

STATE_DIR = os.environ.get('SPARK_HUB_STATE', '/var/lib/spark-hub')
MAX_QUEUE = 10                   # commands waiting for one device
MAX_COMMANDS = 500               # command records kept in memory
MAX_RESULT_LINES = 400
NONCE_KEEP_S = proto.SKEW_S * 2 + 10
DUMMY_KEY = '00' * 32


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


# ─── the key file ─────────────────────────────────────────────

class Keys:
    """keys.json, re-read whenever its modification time changes, so a revoke made by the
    command line takes effect on the running hub with no restart."""

    def __init__(self, state_dir: str):
        self.path = os.path.join(state_dir, 'keys.json')
        self._stamp: Optional[Tuple[float, int]] = None
        self._data: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()

    def get(self, key_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            try:
                st = os.stat(self.path)
                stamp = (st.st_mtime, st.st_size)
            except OSError:
                self._data, self._stamp = {}, None
                return None
            if stamp != self._stamp:
                try:
                    with open(self.path, encoding='utf-8') as f:
                        self._data = json.load(f).get('keys', {})
                    self._stamp = stamp
                except (OSError, ValueError) as exc:
                    log(f"keys.json unreadable: {exc}")
                    return None
            return self._data.get(key_id)

    def all(self) -> Dict[str, Dict[str, Any]]:
        self.get('')
        with self._lock:
            return dict(self._data)


def load_file(state_dir: str) -> Dict[str, Any]:
    try:
        with open(os.path.join(state_dir, 'keys.json'), encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return {'keys': {}}


def save_file(state_dir: str, data: Dict[str, Any]) -> None:
    os.makedirs(state_dir, mode=0o700, exist_ok=True)
    proto.write_private(os.path.join(state_dir, 'keys.json'), json.dumps(data, indent=1) + '\n')


# ─── the hub's memory ─────────────────────────────────────────

class Hub:
    def __init__(self, state_dir: str):
        self.keys = Keys(state_dir)
        self.started = time.time()          # a request signed before this is refused (restart replay)
        self.cond = threading.Condition()
        self.nonces: Dict[Tuple[str, str], float] = {}
        self.probes: Dict[str, Dict[str, Any]] = {}      # device -> {'probe', 'received'}
        self.seen: Dict[str, float] = {}                  # any key -> last signed request
        self.queues: Dict[str, list] = {}                 # device -> command ids waiting
        self.commands: Dict[str, Dict[str, Any]] = {}

    # — replay protection —
    def fresh(self, key_id: str, ts: str, nonce: str, now: float) -> str:
        """'' if the message may be used; otherwise why not. Records the nonce."""
        try:
            sent = int(ts)
        except ValueError:
            return 'clock'
        if abs(now - sent) > proto.SKEW_S:
            return 'clock'
        if sent < int(self.started):
            return 'restart'
        if not (8 <= len(nonce) <= 64):
            return 'replay'
        with self.cond:
            for k in [k for k, exp in self.nonces.items() if exp < now]:
                del self.nonces[k]
            if (key_id, nonce) in self.nonces:
                return 'replay'
            self.nonces[(key_id, nonce)] = now + NONCE_KEEP_S
        return ''

    # — commands —
    def expire(self, now: float) -> None:
        for cid, c in self.commands.items():
            if c['state'] in ('queued', 'sent') and now > c['created'] + proto.COMMAND_TTL_S:
                c['state'] = 'expired'
                q = self.queues.get(c['device'], [])
                if cid in q:
                    q.remove(cid)

    def add_command(self, device: str, params: Dict[str, Any], now: float) -> Optional[str]:
        with self.cond:
            self.expire(now)
            q = self.queues.setdefault(device, [])
            if len(q) >= MAX_QUEUE:
                return None
            if len(self.commands) >= MAX_COMMANDS:
                old = sorted(self.commands, key=lambda c: self.commands[c]['created'])
                for cid in old[:50]:
                    if self.commands[cid]['state'] in ('done', 'expired'):
                        del self.commands[cid]
            cid = secrets.token_hex(8)
            self.commands[cid] = {'device': device, 'params': params, 'created': now,
                                  'state': 'queued', 'result': None}
            q.append(cid)
            self.cond.notify_all()
            return cid

    def forget_device(self, device: str) -> None:
        with self.cond:
            self.probes.pop(device, None)
            for cid in self.queues.pop(device, []):
                self.commands[cid]['state'] = 'expired'
            self.cond.notify_all()

    def kind_of(self, device: str) -> str:
        rec = self.keys.get(device) or {}
        return rec['kind'] if rec.get('kind') in proto.KINDS else 'pc'

    def summary(self, device: str) -> Dict[str, Any]:
        """The few fields of a tablet's report the device view shows (PCs have their probe)."""
        p = self.probes.get(device, {}).get('probe')
        if self.kind_of(device) != 'tablet' or not isinstance(p, dict):
            return {}
        pick = ('app_version', 'url_reachable', 'battery', 'wifi', 'mode', 'banner',
                'device_owner', 'lock_task', 'last_error', 'last_load')
        return {'status': {k: p.get(k) for k in pick}}

    def poll(self, device: str, probe: Any, results: Any, wait: float, now: float) -> list:
        """One device poll: take its probe and results, then hold for commands up to wait."""
        with self.cond:
            if isinstance(probe, dict) and probe.get('probe') == 1 \
                    and probe.get('kind', 'pc') == self.kind_of(device):
                # a probe that claims another kind than the key was enrolled for is dropped
                self.probes[device] = {'probe': probe, 'received': now}
            for r in results if isinstance(results, list) else []:
                c = self.commands.get(r.get('id')) if isinstance(r, dict) else None
                if c and c['device'] == device and c['state'] == 'sent':
                    lines = r.get('lines')
                    c['result'] = {
                        'ok': r.get('ok') is True,
                        'message': str(r.get('message', ''))[:400],
                        'lines': [str(x)[:400] for x in lines[:MAX_RESULT_LINES]]
                        if isinstance(lines, list) else [],
                        'cursor': r.get('cursor') if isinstance(r.get('cursor'), str) else None,
                    }
                    c['state'] = 'done'
            self.cond.notify_all()
            deadline = time.time() + wait
            while True:
                self.expire(time.time())
                q = self.queues.setdefault(device, [])
                if q:
                    out = []
                    for cid in list(q):
                        c = self.commands[cid]
                        c['state'] = 'sent'
                        out.append({'id': cid, 'expires': int(c['created'] + proto.COMMAND_TTL_S),
                                    **c['params']})
                    q.clear()
                    return out
                left = deadline - time.time()
                if left <= 0:
                    return []
                self.cond.wait(min(left, 1.0))

    def wait_result(self, cid: str, wait: float) -> Optional[Dict[str, Any]]:
        deadline = time.time() + wait
        with self.cond:
            while True:
                self.expire(time.time())
                c = self.commands.get(cid)
                if c is None:
                    return None
                if c['state'] in ('done', 'expired') or time.time() >= deadline:
                    return {'state': c['state'], 'result': c['result']}
                self.cond.wait(min(deadline - time.time(), 1.0))


# ─── HTTP ─────────────────────────────────────────────────────

class Handler(BaseHTTPRequestHandler):
    server_version = 'SparkHub'
    sys_version = ''
    protocol_version = 'HTTP/1.1'
    timeout = 40
    hub: Hub

    def log_message(self, fmt, *args):      # request lines carry nothing secret, but stay quiet
        pass

    # — plumbing —
    def _send(self, status: int, payload: Dict[str, Any], key_hex: Optional[str] = None,
              nonce: str = '') -> None:
        body = json.dumps(payload, separators=(',', ':')).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Connection', 'close')
        if key_hex:
            self.send_header(proto.H_SIG, proto.sign_response(key_hex, status, nonce, body))
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def _auth(self, body: bytes) -> Optional[Tuple[str, str, Dict[str, Any]]]:
        """(key id, key hex, key record) for a good message, else the answer is already sent."""
        h = {k: self.headers.get(k, '') for k in (proto.H_KEY, proto.H_TIME, proto.H_NONCE,
                                                  proto.H_SIG)}
        key_id = h[proto.H_KEY]
        rec = self.hub.keys.get(key_id) if proto.KEY_ID.match(key_id) else None
        key_hex = rec['key'] if rec else DUMMY_KEY     # same work whether or not the id exists
        good = proto.check_request(key_hex, self.command, self.path, h, body)
        if not (rec and good):
            log(f"refused {self.client_address[0]}: bad signature or unknown key")
            self._send(401, {'error': 'unauthorized'})
            return None
        if rec.get('revoked'):
            log(f"refused {key_id}: key revoked")
            self._send(401, {'error': 'unauthorized'})
            return None
        now = time.time()
        why = self.hub.fresh(key_id, h[proto.H_TIME], h[proto.H_NONCE], now)
        if why:
            log(f"refused {key_id}: {why}")
            self._send(401, {'error': why, 'hub_time': int(now)} if why == 'clock'
                       else {'error': why})
            return None
        self.hub.seen[key_id] = now
        return key_id, key_hex, rec

    def _read_body(self) -> Optional[bytes]:
        try:
            n = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            n = -1
        if n < 0 or n > proto.MAX_BODY:
            self._send(413, {'error': 'too large'})
            return None
        return self.rfile.read(n) if n else b''

    def _json(self, body: bytes, key_hex: str, nonce: str) -> Optional[Dict[str, Any]]:
        try:
            data = json.loads(body) if body else {}
            if isinstance(data, dict):
                return data
        except ValueError:
            pass
        self._send(400, {'error': 'bad json'}, key_hex, nonce)
        return None

    def do_GET(self):
        self._handle(b'')

    def do_POST(self):
        body = self._read_body()
        if body is not None:
            self._handle(body)

    # — routes —
    def _handle(self, body: bytes) -> None:
        auth = self._auth(body)
        if auth is None:
            return
        key_id, key_hex, rec = auth
        nonce = self.headers.get(proto.H_NONCE, '')
        path, query = proto.split_path(self.path)
        role = rec.get('role')
        try:
            wait = max(0.0, min(float(query.get('wait', '0')), proto.POLL_MAX_S))
        except ValueError:
            wait = 0.0
        reply = lambda status, payload: self._send(status, payload, key_hex, nonce)  # noqa: E731
        hub = self.hub

        if role == 'device' and (self.command, path) == ('POST', '/v1/poll'):
            data = self._json(body, key_hex, nonce)
            if data is None:
                return
            try:
                wait = max(0.0, min(float(data.get('wait', 0)), proto.POLL_MAX_S))
            except (TypeError, ValueError):
                wait = 0.0
            cmds = hub.poll(key_id, data.get('probe'), data.get('results'), wait, time.time())
            return reply(200, {'commands': cmds, 'time': int(time.time())})

        if role == 'owner':
            if (self.command, path) == ('GET', '/v1/devices'):
                now = time.time()
                devices = [{'id': k, 'kind': hub.kind_of(k), 'online': now - hub.probes.get(k, {}).get('received', 0)
                            < proto.STALE_S, 'last_seen': hub.seen.get(k),
                            **hub.summary(k)}
                           for k, v in sorted(hub.keys.all().items())
                           if v.get('role') == 'device' and not v.get('revoked')]
                return reply(200, {'devices': devices, 'time': int(now)})
            parts = path.strip('/').split('/')
            if len(parts) == 4 and parts[:2] == ['v1', 'devices'] and parts[3] in ('probe', 'commands'):
                device = parts[2]
                drec = hub.keys.get(device) if proto.KEY_ID.match(device) else None
                if not drec or drec.get('role') != 'device' or drec.get('revoked'):
                    return reply(404, {'error': 'no such device'})
                if (self.command, parts[3]) == ('GET', 'probe'):
                    got = hub.probes.get(device)
                    if not got:
                        return reply(404, {'error': 'no report yet'})
                    return reply(200, {'probe': got['probe'], 'received': int(got['received']),
                                       'age_s': int(time.time() - got['received'])})
                if (self.command, parts[3]) == ('POST', 'commands'):
                    data = self._json(body, key_hex, nonce)
                    if data is None:
                        return
                    try:
                        params = proto.check_command(data, hub.kind_of(device))
                    except proto.ProtoError as exc:
                        return reply(400, {'error': str(exc)})
                    online = time.time() - hub.probes.get(device, {}).get('received', 0)
                    if online > proto.STALE_S:
                        return reply(409, {'error': 'device offline'})
                    cid = hub.add_command(device, params, time.time())
                    if cid is None:
                        return reply(429, {'error': 'too many waiting commands'})
                    log(f"command {cid} for {device}: {params['action']} {params.get('unit', '')} "
                        f"(by {key_id})")
                    return reply(200, {'id': cid})
            if len(parts) == 3 and parts[:2] == ['v1', 'commands'] and self.command == 'GET':
                got = hub.wait_result(parts[2], wait)
                if got is None:
                    return reply(404, {'error': 'no such command'})
                return reply(200, got)
        return reply(404, {'error': 'not found'})


def make_server(listen: str, state_dir: str, allow_non_loopback: bool = False) -> ThreadingHTTPServer:
    host, _, port = listen.rpartition(':')
    if host not in ('127.0.0.1', 'localhost', '::1') and not allow_non_loopback:
        raise SystemExit(f"spark-hub: refusing to listen on {host}: the hub is reached through "
                         "the tunnel and stays on loopback (--allow-non-loopback for a test)")
    hub = Hub(state_dir)
    handler = type('H', (Handler,), {'hub': hub})
    server = ThreadingHTTPServer((host or '127.0.0.1', int(port)), handler)
    server.daemon_threads = True
    server.hub = hub                                   # type: ignore[attr-defined]
    return server


# ─── the command line ─────────────────────────────────────────

def cmd_enroll(args) -> int:
    name = args.name
    if not proto.KEY_ID.match(name):
        print("name: lowercase letters, digits and dashes, 1 to 32 characters", file=sys.stderr)
        return 2
    url = (args.url or os.environ.get('SPARK_HUB_URL', '')).rstrip('/')
    if not url:
        print("--url https://HUB is needed (or SPARK_HUB_URL): it goes inside the credential",
              file=sys.stderr)
        return 2
    data = load_file(args.state)
    if name in data['keys']:
        print(f"{name} already exists (revoked names are never reused: pick another)",
              file=sys.stderr)
        return 1
    key = proto.new_key()
    if args.kind == 'tablet' and args.role != 'device':
        print("--kind tablet is for device keys", file=sys.stderr)
        return 2
    data['keys'][name] = {'role': args.role, 'key': key, 'created': int(time.time()),
                          'revoked': None}
    if args.role == 'device':
        data['keys'][name]['kind'] = args.kind
    save_file(args.state, data)
    print(proto.make_credential(url, name, key))
    print(f"enrolled {args.role} '{name}'. The line above is its credential and is shown once.",
          file=sys.stderr)
    return 0


def cmd_revoke(args) -> int:
    data = load_file(args.state)
    rec = data['keys'].get(args.name)
    if not rec:
        print(f"no key called {args.name}", file=sys.stderr)
        return 1
    if rec.get('revoked'):
        print(f"{args.name} is already revoked")
        return 0
    rec['revoked'] = int(time.time())
    save_file(args.state, data)
    print(f"revoked {args.name}: it is refused from its next message on")
    return 0


def cmd_list(args) -> int:
    for name, rec in sorted(load_file(args.state)['keys'].items()):
        state = 'REVOKED' if rec.get('revoked') else 'ok'
        kind = rec.get('kind', 'pc') if rec['role'] == 'device' else '-'
        print(f"{name:<24} {rec['role']:<7} {kind:<6} {state}  created {time.strftime('%Y-%m-%d', time.localtime(rec['created']))}")
    return 0


def cmd_serve(args) -> int:
    server = make_server(args.listen, args.state, args.allow_non_loopback)
    log(f"spark-hub listening on {args.listen}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog='spark-hub', description=__doc__.split('\n')[0])
    ap.add_argument('--state', default=STATE_DIR, help="folder with keys.json")
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('serve')
    s.add_argument('--listen', default='127.0.0.1:8787')
    s.add_argument('--allow-non-loopback', action='store_true', help=argparse.SUPPRESS)
    s.set_defaults(fn=cmd_serve)
    e = sub.add_parser('enroll')
    e.add_argument('name')
    e.add_argument('--role', choices=proto.ROLES, required=True)
    e.add_argument('--kind', choices=proto.KINDS, default='pc',
                   help="what the device is: pc (the agent) or tablet (the kiosk app)")
    e.add_argument('--url')
    e.set_defaults(fn=cmd_enroll)
    r = sub.add_parser('revoke')
    r.add_argument('name')
    r.set_defaults(fn=cmd_revoke)
    sub.add_parser('list').set_defaults(fn=cmd_list)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == '__main__':
    sys.exit(main())
