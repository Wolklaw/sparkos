#!/usr/bin/env python3
"""Spark Connect agent: the small service on a machine that cannot be reached from outside.

It dials out to the hub over HTTPS (port 443, the Cloudflare tunnel in front of the hub), sends
the same probe JSON the SSH transport reads, and does only what a fixed list allows:

    restart UNIT   systemctl restart, for the units named in /etc/spark-agent/agent.json only
    logs UNIT      the last lines of that unit's journal (and later lines, by cursor)

It listens on nothing, runs as the unprivileged spark-agent user, and gets its one permission
(restarting those units) from a sudoers file listing those exact commands. Standard library only,
Python 3.8 or newer. See docs/spark-connect-hub-protocol.md.

    spark_agent.py enroll CREDENTIAL      store the credential `spark-hub enroll` printed (root)
    spark_agent.py run                    the service
    spark_agent.py check                  one probe and one poll, then exit; prints what happened
"""

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (HERE, os.path.join(os.path.dirname(HERE), 'sparkconnect')):   # installed / checkout
    if os.path.exists(os.path.join(_p, 'hubproto.py')):
        sys.path.insert(0, _p)
        break
import hubproto as proto  # noqa: E402

CONF_DIR = os.environ.get('SPARK_AGENT_CONF', '/etc/spark-agent')
PROBE_SH = os.environ.get('SPARK_AGENT_PROBE', os.path.join(HERE, 'probe.sh'))
SYSTEMCTL = '/usr/bin/systemctl'
PROBE_EVERY_S = 20
PROBE_TIMEOUT_S = 40
ACTION_TIMEOUT_S = 60
MAX_LOG_BYTES = 60_000


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def load_json(name: str) -> Dict[str, Any]:
    with open(os.path.join(CONF_DIR, name), encoding='utf-8') as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(f"{name} should be an object")
    return data


def load_cred() -> Dict[str, str]:
    c = load_json('credentials.json')
    return proto.parse_credential(proto.make_credential(str(c.get('url')), str(c.get('id')),
                                                        str(c.get('key'))))


def load_config() -> Dict[str, Any]:
    """agent.json, cleaned. Missing file means: report only, restart nothing."""
    try:
        raw = load_json('agent.json')
    except FileNotFoundError:
        raw = {}
    def units(key: str) -> List[str]:
        out = []
        for u in raw.get(key, []):
            if isinstance(u, str) and proto.UNIT.match(u):
                out.append(u[:-8] if u.endswith('.service') else u)
        return out
    return {'units': units('units'), 'restartable': units('restartable'),
            'tunnel': raw.get('tunnel', '') if isinstance(raw.get('tunnel', ''), str) else '',
            'log_lines': int(raw.get('log_lines', 5))}


# ─── the hub's side of the conversation ───────────────────────

class HubError(Exception):
    def __init__(self, message: str, fatal: bool = False):
        super().__init__(message)
        self.fatal = fatal


class Hub:
    def __init__(self, cred: Dict[str, str]):
        self.url, self.id, self.key = cred['url'], cred['id'], cred['key']

    def call(self, method: str, path: str, payload: Optional[Dict[str, Any]], timeout: float):
        body = json.dumps(payload, separators=(',', ':')).encode() if payload is not None else b''
        headers = proto.sign_request(self.id, self.key, method, path, body)
        headers['Content-Type'] = 'application/json'
        req = urllib.request.Request(self.url + path, data=body if method == 'POST' else None,
                                     headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status, data, sig = resp.status, resp.read(proto.MAX_BODY), resp.headers.get(proto.H_SIG, '')
        except urllib.error.HTTPError as exc:
            try:
                status, data, sig = exc.code, exc.read(proto.MAX_BODY), exc.headers.get(proto.H_SIG, '')
            finally:
                exc.close()
            if status == 401:
                try:
                    err = json.loads(data).get('error', '')
                except ValueError:
                    err = ''
                if err == 'clock':
                    raise HubError("the hub says this machine's clock is too far off "
                                   f"(over {proto.SKEW_S} s): fix the time (timedatectl)")
                raise HubError("the hub refused this key: it was revoked, or the credential is "
                               "wrong. Enroll again.", fatal=True)
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            raise HubError(f"cannot reach the hub: {getattr(exc, 'reason', exc)}")
        # a response nobody holding the key signed is not the hub, whatever its status
        if not proto.check_response(self.key, status, headers[proto.H_NONCE], data, sig):
            raise HubError("the hub's answer is not signed with this key; ignoring it")
        try:
            return status, json.loads(data)
        except ValueError:
            raise HubError("the hub sent something that is not JSON")


# ─── the probe and the two actions ────────────────────────────

def run_probe(cfg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    try:
        with open(PROBE_SH, encoding='utf-8') as f:
            script = proto.probe_head(cfg['units'], cfg['tunnel'], cfg['log_lines']) + f.read()
        out = subprocess.run(['sh', '-s'], input=script, capture_output=True, text=True,
                             timeout=PROBE_TIMEOUT_S).stdout
        data = json.loads(out[out.index('{'):out.rindex('}') + 1])
        return data if isinstance(data, dict) and data.get('probe') == 1 else None
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        log(f"probe failed: {exc}")
        return None


def do_restart(unit: str, cfg: Dict[str, Any]) -> Dict[str, Any]:
    if unit not in cfg['restartable']:
        return {'ok': False, 'message': f"{unit} is not on this machine's restart list"}
    try:
        r = subprocess.run(['sudo', '-n', SYSTEMCTL, 'restart', f"{unit}.service"],
                           capture_output=True, text=True, timeout=ACTION_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as exc:
        return {'ok': False, 'message': f"could not run systemctl: {exc}"}
    if r.returncode == 0:
        return {'ok': True, 'message': f"{unit} restarted"}
    return {'ok': False, 'message': (r.stderr.strip() or f"systemctl exit {r.returncode}")[:300]}


def do_logs(cmd: Dict[str, Any], cfg: Dict[str, Any]) -> Dict[str, Any]:
    unit = cmd['unit']
    if unit not in cfg['units'] and unit not in cfg['restartable']:
        return {'ok': False, 'message': f"{unit} is not a unit this agent reports"}
    argv = ['journalctl', '-u', f"{unit}.service", '--no-pager', '-o', 'short-iso',
            '--show-cursor', '-n', str(cmd['lines'])]
    if cmd.get('cursor'):
        argv += ['--after-cursor', cmd['cursor']]
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=ACTION_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as exc:
        return {'ok': False, 'message': f"could not run journalctl: {exc}"}
    if r.returncode != 0:
        return {'ok': False, 'message': (r.stderr.strip() or 'journalctl failed')[:300]}
    lines, cursor = [], cmd.get('cursor')
    for line in r.stdout[-MAX_LOG_BYTES:].splitlines():
        if line.startswith('-- cursor: '):
            cursor = line[len('-- cursor: '):].strip()
        elif not line.startswith('-- '):
            lines.append(line)
    return {'ok': True, 'message': '', 'lines': lines, 'cursor': cursor}


def execute(cmd: Any, cfg: Dict[str, Any]) -> Dict[str, Any]:
    """One command from the hub, checked again here: this is the second wall."""
    cid = cmd.get('id') if isinstance(cmd, dict) else None
    if not isinstance(cid, str):
        return {}
    try:
        expires = int(cmd.get('expires', 0))
        if expires and time.time() > expires:
            return {'id': cid, 'ok': False, 'message': 'expired before it ran'}
        clean = proto.check_command(cmd)
    except (ValueError, TypeError) as exc:
        return {'id': cid, 'ok': False, 'message': f"refused: {exc}"}
    log(f"command {cid}: {clean['action']} {clean['unit']}")
    if clean['action'] == 'restart':
        res = do_restart(clean['unit'], cfg)
    else:
        res = do_logs(clean, cfg)
    return {'id': cid, **res}


# ─── the loop ─────────────────────────────────────────────────

def poll_once(hub: Hub, cfg: Dict[str, Any], state: Dict[str, Any]) -> None:
    now = time.time()
    payload: Dict[str, Any] = {'wait': proto.POLL_MAX_S, 'results': state['results']}
    if now - state['probed'] >= PROBE_EVERY_S:
        probe = run_probe(cfg)
        if probe:
            payload['probe'] = probe
            state['probed'] = now
    sent = list(state['results'])
    status, data = hub.call('POST', '/v1/poll', payload, proto.POLL_MAX_S + 15)
    if status != 200:
        raise HubError(f"the hub answered {status}")
    state['results'] = [r for r in state['results'] if r not in sent]
    for cmd in data.get('commands', []):
        cid = cmd.get('id') if isinstance(cmd, dict) else None
        if cid in state['done']:
            continue                                  # a command runs once, however often it comes
        state['done'].append(cid)
        del state['done'][:-200]
        res = execute(cmd, cfg)
        if res:
            state['results'].append(res)


def run() -> int:
    cred = load_cred()
    hub = Hub(cred)
    state: Dict[str, Any] = {'probed': 0.0, 'results': [], 'done': []}
    delay = 2.0
    log(f"spark-agent {cred['id']} -> {cred['url']}")
    while True:
        cfg = load_config()
        try:
            poll_once(hub, cfg, state)
            delay = 2.0
        except HubError as exc:
            log(str(exc))
            time.sleep(delay)
            delay = min(delay * 2, 300.0 if exc.fatal else 60.0)
        except Exception as exc:                       # never let the loop die; systemd would only restart it
            log(f"unexpected: {exc!r}")
            time.sleep(delay)
            delay = min(delay * 2, 60.0)


def cmd_enroll(blob: str) -> int:
    try:
        cred = proto.parse_credential(blob)
    except proto.ProtoError as exc:
        print(f"enroll: {exc}", file=sys.stderr)
        return 2
    os.makedirs(CONF_DIR, exist_ok=True)
    path = os.path.join(CONF_DIR, 'credentials.json')
    proto.write_private(path, json.dumps(cred, indent=1) + '\n')
    try:
        import pwd
        u = pwd.getpwnam('spark-agent')
        os.chown(path, u.pw_uid, u.pw_gid)
    except (KeyError, ImportError, PermissionError):
        pass
    print(f"stored the credential for '{cred['id']}' in {path}")
    return 0


def cmd_check() -> int:
    hub = Hub(load_cred())
    cfg = load_config()
    probe = run_probe(cfg)
    print("probe:", 'ok' if probe else 'FAILED')
    try:
        status, data = hub.call('POST', '/v1/poll', {'probe': probe, 'wait': 0}, 20)
    except HubError as exc:
        print("hub:", exc)
        return 1
    print(f"hub: answered {status}, {len(data.get('commands', []))} waiting command(s)")
    return 0 if status == 200 and probe else 1


def main(argv: List[str]) -> int:
    if argv[:1] == ['enroll'] and len(argv) == 2:
        return cmd_enroll(argv[1])
    if argv == ['run']:
        return run()
    if argv == ['check']:
        return cmd_check()
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
