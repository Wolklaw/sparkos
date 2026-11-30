"""Hub end to end, the Python half (see e2e_hub.sh, which builds the containers and starts them).
Never point this at a real hub: it revokes keys.

Needs: HUB_PORT, SC_E2E_OWNER (owner credential), SC_E2E_SPARE (a second device credential),
PODMAN. Checks, through the app's own HubTransport against a hub container and an agent
container that dialled out to it:
  - a refresh gives the probe JSON the agent sent, with the dummy unit running
  - restart of a listed unit goes through; an unlisted one is refused by the app, and a command
    forced past the app is refused by the hub and by the agent's own list
  - a journal tail returns lines
  - a forged signature, an unknown key, a tampered body and a replayed request are refused
  - a device key cannot use the owner endpoints, an owner key cannot poll as a device
  - revoking the device cuts it off (the hub refuses it, the agent stops) and leaves the
    other device alone; revoking the owner key cuts the app off
"""

import http.client
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from sparkconnect import config, hubproto as proto  # noqa: E402
from sparkconnect.hubtransport import HubTransport  # noqa: E402
from sparkconnect.probe import ERROR, UNREACHABLE  # noqa: E402
from sparkconnect.transport import DONE, FAILED, REFUSED  # noqa: E402

PORT = int(os.environ['HUB_PORT'])
PODMAN = os.environ.get('PODMAN', 'podman').split()
OWNER = proto.parse_credential(os.environ['SC_E2E_OWNER'])
SPARE = proto.parse_credential(os.environ['SC_E2E_SPARE'])
UNIT = 'spark-dummy'


def podman(*args) -> str:
    return subprocess.run(PODMAN + list(args), check=True, capture_output=True,
                          text=True).stdout


def hub_cli(*args) -> str:
    return podman('exec', 'sc-hub', 'python3', '-I', '/opt/spark_hub.py', '--state', '/state',
                  *args)


def raw(cred, method, path, payload=None, headers=None):
    body = json.dumps(payload).encode() if payload is not None else b''
    h = headers if headers is not None else proto.sign_request(cred['id'], cred['key'], method, path, body)
    c = http.client.HTTPConnection('127.0.0.1', PORT, timeout=40)
    c.request(method, path, body=body or None, headers=h)
    r = c.getresponse()
    data = r.read()
    c.close()
    try:
        parsed = json.loads(data)
    except ValueError:
        parsed = {}
    return r.status, parsed


def until(what, fn, seconds=60):
    end = time.time() + seconds
    last = None
    while time.time() < end:
        last = fn()
        if last:
            return last
        time.sleep(1)
    raise AssertionError(f"timed out waiting for {what} (last: {last!r})")


def main() -> int:
    toml = os.path.join(tempfile.mkdtemp(), 'machines.toml')
    with open(toml, 'w', encoding='utf-8') as f:
        f.write('[[machine]]\nname = "Venue"\ntransport = "hub"\ndevice = "venue"\n'
                f'units = ["{UNIT}", "spark-other"]\nrestartable = ["{UNIT}"]\n')
    machine = config.load(toml).machines[0]
    tr = HubTransport(OWNER)

    # 1. the agent dialled out and the owner reads its report
    res = until("the first probe", lambda: (lambda r: r if r.ok else None)(tr.fetch(machine)))
    units = {u['name']: u for u in res.data['units']}
    print(f"refresh: {res.data['hostname']}, units "
          f"{[(n, u['state']) for n, u in units.items()]}")
    assert units[UNIT]['state'] == 'running', units
    assert res.data['systemd'], res.data

    # 2. restart a listed unit: it comes back with a fresh start time
    before = until("dummy running long enough",
                   lambda: (lambda u: u if (u['since_s'] or 0) >= 6 else None)(
                       {u['name']: u for u in tr.fetch(machine).data['units']}[UNIT])
                   if tr.fetch(machine).ok else None, 30)
    out = tr.restart(machine, 'system', UNIT)
    print("restart:", out)
    assert out.outcome == DONE, out
    after = until("a fresh start", lambda: (lambda r: r if r.ok and {u['name']: u for u in
                  r.data['units']}[UNIT]['since_s'] < before['since_s'] else None)(
                      tr.fetch(machine)), 60)
    print("after restart:", {u['name']: u['since_s'] for u in after.data['units']}[UNIT], "s up")

    # 3. an unlisted unit: the app refuses; forced past the app, the hub's allowlist and the
    #    agent's own list still say no
    out = tr.restart(machine, 'system', 'spark-other')
    print("restart unlisted:", out)
    assert out.outcome == REFUSED, out
    out = tr.reboot(machine)
    assert out.outcome == REFUSED, out
    status, body = raw(OWNER, 'POST', '/v1/devices/venue/commands',
                       {'action': 'reboot'})
    print("forced reboot:", status, body)
    assert status == 400, (status, body)
    status, body = raw(OWNER, 'POST', '/v1/devices/venue/commands',
                       {'action': 'restart', 'unit': 'spark-other'})
    assert status == 200, (status, body)
    cid = body['id']
    got = until("the agent's answer", lambda: (lambda s, b: b if b.get('state') == 'done' else None)(
        *raw(OWNER, 'GET', f'/v1/commands/{cid}?wait=5')), 40)
    print("forced restart of an unlisted unit:", got['result'])
    assert got['result']['ok'] is False, got
    status, body = raw(OWNER, 'POST', '/v1/devices/venue/commands',
                       {'action': 'run', 'cmd': 'id'})
    assert status == 400, (status, body)

    # 4. a journal tail
    lines = []
    tail = tr.tail(machine, 'system', UNIT, lines.append, lines=10)
    until("journal lines", lambda: lines, 30)
    tail.stop()
    print(f"tail: {len(lines)} lines, first: {lines[0][:80]!r}")

    # 5. forged, unknown, tampered, replayed
    h = proto.sign_request('owner-pc', proto.new_key(), 'GET', '/v1/devices')
    status, body = raw(OWNER, 'GET', '/v1/devices', headers=h)
    print("forged signature:", status, body)
    assert (status, body) == (401, {'error': 'unauthorized'})
    h = proto.sign_request('nobody', proto.new_key(), 'GET', '/v1/devices')
    assert raw(OWNER, 'GET', '/v1/devices', headers=h) == (401, {'error': 'unauthorized'})
    h = proto.sign_request(OWNER['id'], OWNER['key'], 'POST', '/v1/devices/venue/commands',
                           json.dumps({'action': 'restart', 'unit': UNIT}).encode())
    status, body = raw(OWNER, 'POST', '/v1/devices/venue/commands',
                       {'action': 'restart', 'unit': 'spark-other'}, headers=h)
    print("tampered body:", status, body)
    assert (status, body) == (401, {'error': 'unauthorized'})
    status, body = raw(OWNER, 'GET', '/v1/devices', headers={})
    assert status == 401, status
    h = proto.sign_request(OWNER['id'], OWNER['key'], 'GET', '/v1/devices')
    first = raw(OWNER, 'GET', '/v1/devices', headers=h)
    again = raw(OWNER, 'GET', '/v1/devices', headers=h)
    print("replay:", first[0], '->', again)
    assert first[0] == 200 and again == (401, {'error': 'replay'}), (first, again)
    old = proto.sign_request(OWNER['id'], OWNER['key'], 'GET', '/v1/devices',
                             now=time.time() - 3600)
    status, body = raw(OWNER, 'GET', '/v1/devices', headers=old)
    print("an hour-old message:", status, body)
    assert status == 401 and body.get('error') == 'clock', (status, body)
    # roles
    assert raw(SPARE, 'GET', '/v1/devices')[0] >= 400
    assert raw(OWNER, 'POST', '/v1/poll', {'wait': 0})[0] >= 400

    # 6. revoke the venue device: the hub refuses it and the agent stops, the spare is fine
    assert raw(SPARE, 'POST', '/v1/poll', {'probe': {}, 'wait': 0})[0] == 200
    venue = json.loads(podman('exec', 'sc-agent', 'cat', '/etc/spark-agent/credentials.json'))
    assert raw(venue, 'POST', '/v1/poll', {'wait': 0})[0] in (200, 400)   # still valid here
    print(hub_cli('revoke', 'venue').strip())
    status, body = raw(venue, 'POST', '/v1/poll', {'wait': 0})
    print("revoked device polls:", status, body)
    assert (status, body) == (401, {'error': 'unauthorized'})
    assert raw(SPARE, 'POST', '/v1/poll', {'probe': {}, 'wait': 0})[0] == 200
    gone = until("the agent to stop", lambda: 'refused this key' in podman(
        'exec', 'sc-agent', 'journalctl', '-u', 'spark-agent', '-n', '20', '--no-pager'), 60)
    print("agent stopped with a clear message:", bool(gone))
    res = tr.fetch(machine)
    print("fetch for a revoked device:", res.problem, res.message)
    assert not res.ok and res.problem in (UNREACHABLE, ERROR), res
    out = tr.restart(machine, 'system', UNIT)
    assert out.outcome == FAILED, out

    # 7. revoke the owner key: the app is cut off, not crashed
    hub_cli('revoke', 'owner-pc')
    res = tr.fetch(machine)
    print("fetch with a revoked owner key:", res.problem, res.message)
    assert not res.ok and res.problem == ERROR, res
    print("hub end to end passed")
    return 0


if __name__ == '__main__':
    sys.exit(main())
