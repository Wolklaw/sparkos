"""The hub, the agent's checks, the hub transport and the protocol, all on 127.0.0.1 with throwaway
keys. Nothing here touches a real machine, a network or a display.

    env -u DISPLAY -u WAYLAND_DISPLAY python3 tests/test_hub.py"""

import argparse
import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(HERE)
sys.path.insert(0, APP_DIR)
sys.path.insert(0, os.path.join(APP_DIR, 'hub'))
sys.path.insert(0, os.path.join(APP_DIR, 'agent'))
for var in ('XDG_STATE_HOME', 'XDG_CONFIG_HOME', 'XDG_CACHE_HOME'):
    os.environ[var] = tempfile.mkdtemp(prefix=f'spark-connect-{var.lower()}-')

from sparkconnect import config, hubproto as proto, hubtransport  # noqa: E402
from sparkconnect.probe import ERROR, UNREACHABLE, parse_probe  # noqa: E402
from sparkconnect.transport import DONE, FAILED, REFUSED, RoutingTransport  # noqa: E402
import spark_agent  # noqa: E402
import spark_hub  # noqa: E402

with open(os.path.join(HERE, 'fixtures', 'all-fine.json'), encoding='utf-8') as _f:
    PROBE = json.load(_f)

LINUX_ONLY = unittest.skipIf(os.name == 'nt', "the hub and the agent are Linux services")

HUB_MACHINE = '[[machine]]\nname = "Venue"\ntransport = "hub"\ndevice = "venue"\n' \
              'units = ["nginx", "app"]\nrestartable = ["app"]\n'


def load_machine(text=HUB_MACHINE):
    path = os.path.join(tempfile.mkdtemp(), 'machines.toml')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    return config.load(path).machines[0]


class Protocol(unittest.TestCase):
    KEY = proto.new_key()

    def signed(self, body=b'{"a":1}', **kw):
        return proto.sign_request('dev', self.KEY, 'POST', '/v1/poll', body, **kw)

    def test_roundtrip(self):
        self.assertTrue(proto.check_request(self.KEY, 'POST', '/v1/poll', self.signed(), b'{"a":1}'))

    def test_every_part_is_covered(self):
        h = self.signed()
        self.assertFalse(proto.check_request(self.KEY, 'POST', '/v1/poll', h, b'{"a":2}'))
        self.assertFalse(proto.check_request(self.KEY, 'POST', '/v1/other', h, b'{"a":1}'))
        self.assertFalse(proto.check_request(self.KEY, 'GET', '/v1/poll', h, b'{"a":1}'))
        self.assertFalse(proto.check_request(proto.new_key(), 'POST', '/v1/poll', h, b'{"a":1}'))
        for name in (proto.H_KEY, proto.H_TIME, proto.H_NONCE):
            bad = dict(h, **{name: h[name] + '0'})
            self.assertFalse(proto.check_request(self.KEY, 'POST', '/v1/poll', bad, b'{"a":1}'))
        self.assertFalse(proto.check_request(self.KEY, 'POST', '/v1/poll', {}, b''))

    def test_response_is_bound_to_request_nonce_and_status(self):
        sig = proto.sign_response(self.KEY, 200, 'n' * 16, b'{}')
        self.assertTrue(proto.check_response(self.KEY, 200, 'n' * 16, b'{}', sig))
        self.assertFalse(proto.check_response(self.KEY, 200, 'm' * 16, b'{}', sig))
        self.assertFalse(proto.check_response(self.KEY, 500, 'n' * 16, b'{}', sig))
        self.assertFalse(proto.check_response(self.KEY, 200, 'n' * 16, b'{"x":1}', sig))
        self.assertFalse(proto.check_response(self.KEY, 200, 'n' * 16, b'{}', ''))

    def test_credential(self):
        blob = proto.make_credential('https://hub.example.org/', 'venue', self.KEY)
        cred = proto.parse_credential(blob)
        self.assertEqual((cred['url'], cred['id'], cred['key']),
                         ('https://hub.example.org', 'venue', self.KEY))
        for bad in ('', 'x', 'sc1.!!!', proto.make_credential('http://example.org', 'venue', self.KEY),
                    proto.make_credential('https://h', 'Bad Name', self.KEY),
                    proto.make_credential('https://h', 'venue', 'ab')):
            with self.assertRaises(proto.ProtoError):
                proto.parse_credential(bad)

    def test_allowlist(self):
        self.assertEqual(proto.check_command({'action': 'restart', 'unit': 'nginx.service'}),
                         {'action': 'restart', 'unit': 'nginx'})
        self.assertEqual(proto.check_command({'action': 'logs', 'unit': 'app'})['lines'], 100)
        for bad in ({'action': 'reboot', 'unit': 'x'}, {'action': 'exec', 'unit': 'x'},
                    {'action': 'restart'}, {'action': 'restart', 'unit': 'a; rm -rf /'},
                    {'action': 'restart', 'unit': '-oProxyCommand=x'},
                    {'action': 'restart', 'unit': '../x'},
                    {'action': 'logs', 'unit': 'x', 'lines': 0},
                    {'action': 'logs', 'unit': 'x', 'lines': 301},
                    {'action': 'logs', 'unit': 'x', 'lines': True},
                    {'action': 'logs', 'unit': 'x', 'cursor': 's=1;$(id)'}, 'restart', None):
            with self.assertRaises(proto.ProtoError, msg=bad):
                proto.check_command(bad)


class Config(unittest.TestCase):
    def test_hub_machine(self):
        m = load_machine()
        self.assertEqual((m.transport, m.device, m.host), ('hub', 'venue', 'via hub: venue'))
        self.assertTrue(m.can_restart('system', 'app'))
        self.assertFalse(m.can_restart('system', 'nginx'))

    def test_what_a_hub_machine_cannot_have(self):
        for extra in ('allow = ["reboot"]', 'desktop = true', 'user_units = ["x"]',
                      'console = true', 'host = "x"'):
            with self.assertRaises(config.ConfigError, msg=extra):
                load_machine(HUB_MACHINE + extra + '\n')


class HubCase(unittest.TestCase):
    """A hub on a free loopback port with an enrolled device and an enrolled owner."""

    def setUp(self):
        self.state = tempfile.mkdtemp(prefix='spark-hub-')
        self.server = spark_hub.make_server('127.0.0.1:0', self.state)
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.dev = self.enroll('venue', 'device')
        self.owner = self.enroll('owner-pc', 'owner')
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.server_close)

    def enroll(self, name, role, kind='pc'):
        with mock.patch('builtins.print') as p:
            rc = spark_hub.cmd_enroll(argparse.Namespace(name=name, role=role, url=self.url,
                                                         kind=kind, state=self.state))
        self.assertEqual(rc, 0)
        return proto.parse_credential(p.call_args_list[0][0][0])

    def revoke(self, name):
        with mock.patch('builtins.print'):
            self.assertEqual(spark_hub.cmd_revoke(argparse.Namespace(name=name, state=self.state)), 0)

    def raw(self, cred, method, path, payload=None, headers=None):
        """One request; returns (status, parsed body, signature header valid?)."""
        body = json.dumps(payload).encode() if payload is not None else b''
        h = headers or proto.sign_request(cred['id'], cred['key'], method, path, body)
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=30)
        c.request(method, path, body=body or None, headers=h)
        r = c.getresponse()
        data = r.read()
        sig = r.getheader(proto.H_SIG, '')
        c.close()
        ok = proto.check_response(cred['key'], r.status, h[proto.H_NONCE], data, sig)
        return r.status, json.loads(data), ok, h

    def poll(self, **kw):
        return self.raw(self.dev, 'POST', '/v1/poll', dict({'probe': PROBE, 'wait': 0}, **kw))


@LINUX_ONLY
class HubServer(HubCase):
    def test_refuses_to_leave_loopback(self):
        with self.assertRaises(SystemExit):
            spark_hub.make_server('0.0.0.0:0', self.state)

    def test_keys_file_is_private(self):
        mode = os.stat(os.path.join(self.state, 'keys.json')).st_mode & 0o777
        self.assertEqual(mode, 0o600)

    def test_good_poll_is_signed(self):
        status, body, signed, _ = self.poll()
        self.assertEqual((status, signed, body['commands']), (200, True, []))

    def test_forged_signature_refused(self):
        h = proto.sign_request('venue', proto.new_key(), 'POST', '/v1/poll', b'{}')
        status, body, _, _ = self.raw(self.dev, 'POST', '/v1/poll', {}, headers=h)
        self.assertEqual((status, body), (401, {'error': 'unauthorized'}))

    def test_unknown_key_refused_the_same_way(self):
        h = proto.sign_request('ghost', proto.new_key(), 'POST', '/v1/poll', b'{}')
        self.assertEqual(self.raw(self.dev, 'POST', '/v1/poll', {}, headers=h)[:2],
                         (401, {'error': 'unauthorized'}))

    def test_tampered_body_refused(self):
        h = proto.sign_request('venue', self.dev['key'], 'POST', '/v1/poll', b'{"wait":0}')
        status, _, _, _ = self.raw(self.dev, 'POST', '/v1/poll', {'wait': 1}, headers=h)
        self.assertEqual(status, 401)

    def test_replay_refused(self):
        first = self.poll()
        self.assertEqual(first[0], 200)
        status, body, _, _ = self.raw(self.dev, 'POST', '/v1/poll', {'probe': PROBE, 'wait': 0},
                                      headers=first[3])
        self.assertEqual((status, body['error']), (401, 'replay'))

    def test_old_and_future_timestamps_refused(self):
        for skew in (-proto.SKEW_S - 30, proto.SKEW_S + 30):
            h = proto.sign_request('venue', self.dev['key'], 'POST', '/v1/poll', b'{}',
                                   now=time.time() + skew)
            status, body, _, _ = self.raw(self.dev, 'POST', '/v1/poll', {}, headers=h)
            self.assertEqual((status, body['error']), (401, 'clock'))

    def test_request_recorded_before_a_restart_is_refused(self):
        h = proto.sign_request('venue', self.dev['key'], 'POST', '/v1/poll', b'{}',
                               now=self.server.hub.started - 20)
        status, body, _, _ = self.raw(self.dev, 'POST', '/v1/poll', {}, headers=h)
        self.assertEqual((status, body['error']), (401, 'restart'))

    def test_revoke_takes_effect_without_restart(self):
        self.assertEqual(self.poll()[0], 200)
        self.revoke('venue')
        self.assertEqual(self.poll()[0], 401)
        # the owner's key still works, and the revoked device is gone from the list
        status, body, _, _ = self.raw(self.owner, 'GET', '/v1/devices')
        self.assertEqual((status, body['devices']), (200, []))

    def test_revoked_name_is_never_reused(self):
        self.revoke('venue')
        with mock.patch('builtins.print'), mock.patch('sys.stderr'):
            rc = spark_hub.cmd_enroll(argparse.Namespace(name='venue', role='device',
                                                         url=self.url, state=self.state))
        self.assertEqual(rc, 1)

    def test_roles_are_separate(self):
        self.assertEqual(self.raw(self.owner, 'POST', '/v1/poll', {})[0], 404)
        self.assertEqual(self.raw(self.dev, 'GET', '/v1/devices')[0], 404)
        self.assertEqual(self.raw(self.dev, 'GET', '/v1/devices/venue/probe')[0], 404)

    def test_owner_reads_probe_and_commands_are_validated(self):
        self.assertEqual(self.raw(self.owner, 'GET', '/v1/devices/venue/probe')[0], 404)  # none yet
        self.poll()
        status, body, signed, _ = self.raw(self.owner, 'GET', '/v1/devices/venue/probe')
        self.assertEqual((status, signed, body['probe']['probe']), (200, True, 1))
        for bad in ({'action': 'reboot', 'unit': 'x'}, {'action': 'restart', 'unit': 'a b'}):
            self.assertEqual(self.raw(self.owner, 'POST', '/v1/devices/venue/commands', bad)[0], 400)
        self.assertEqual(self.raw(self.owner, 'POST', '/v1/devices/nobody/commands',
                                  {'action': 'restart', 'unit': 'app'})[0], 404)

    def test_command_to_a_silent_device_is_refused(self):
        self.assertEqual(self.raw(self.owner, 'POST', '/v1/devices/venue/commands',
                                  {'action': 'restart', 'unit': 'app'})[0], 409)

    def test_command_reaches_device_once_and_result_returns(self):
        self.poll()
        status, body, _, _ = self.raw(self.owner, 'POST', '/v1/devices/venue/commands',
                                      {'action': 'restart', 'unit': 'app'})
        self.assertEqual(status, 200)
        cid = body['id']
        got = self.poll()[1]['commands']
        self.assertEqual([(c['id'], c['action'], c['unit']) for c in got],
                         [(cid, 'restart', 'app')])
        self.assertEqual(self.poll()[1]['commands'], [])               # not handed out twice
        self.poll(results=[{'id': cid, 'ok': True, 'message': 'app restarted'}])
        status, body, _, _ = self.raw(self.owner, 'GET', f'/v1/commands/{cid}?wait=1')
        self.assertEqual((body['state'], body['result']['ok']), ('done', True))

    def test_other_devices_cannot_answer_a_command(self):
        other = self.enroll('other', 'device')
        self.poll()
        cid = self.raw(self.owner, 'POST', '/v1/devices/venue/commands',
                       {'action': 'restart', 'unit': 'app'})[1]['id']
        self.poll()                                                    # venue takes it
        self.raw(other, 'POST', '/v1/poll', {'results': [{'id': cid, 'ok': True}], 'wait': 0})
        body = self.raw(self.owner, 'GET', f'/v1/commands/{cid}')[1]
        self.assertEqual(body['state'], 'sent')

    def test_tablet_probe_is_stored_and_shown(self):
        tab = self.enroll('tab-1', 'device', 'tablet')
        probe = {'probe': 1, 'kind': 'tablet', 'time': 1, 'app_version': '0.1', 'url_reachable': True,
                 'battery': {'percent': 80, 'charging': True}, 'wifi': {'connected': True, 'rssi_dbm': -50},
                 'mode': 'generic', 'banner': False, 'device_owner': True, 'lock_task': True,
                 'last_error': None, 'last_load': 1.5}
        self.assertEqual(self.raw(tab, 'POST', '/v1/poll', {'probe': probe, 'wait': 0})[0], 200)
        body = self.raw(self.owner, 'GET', '/v1/devices/tab-1/probe')[1]
        self.assertEqual(body['probe']['kind'], 'tablet')
        devs = {d['id']: d for d in self.raw(self.owner, 'GET', '/v1/devices')[1]['devices']}
        self.assertEqual((devs['tab-1']['kind'], devs['tab-1']['online']), ('tablet', True))
        self.assertEqual(devs['tab-1']['status']['battery']['percent'], 80)
        self.assertEqual(devs['venue']['kind'], 'pc')
        self.assertNotIn('status', devs['venue'])

    def test_probe_kind_must_match_the_key(self):
        tab = self.enroll('tab-1', 'device', 'tablet')
        self.raw(tab, 'POST', '/v1/poll', {'probe': PROBE, 'wait': 0})             # a PC probe from a tablet key
        self.assertEqual(self.raw(self.owner, 'GET', '/v1/devices/tab-1/probe')[0], 404)
        self.raw(self.dev, 'POST', '/v1/poll', {'probe': {'probe': 1, 'kind': 'tablet'}, 'wait': 0})
        self.assertEqual(self.raw(self.owner, 'GET', '/v1/devices/venue/probe')[0], 404)

    def test_tablet_actions_reach_a_tablet_only(self):
        tab = self.enroll('tab-1', 'device', 'tablet')
        self.raw(tab, 'POST', '/v1/poll', {'probe': {'probe': 1, 'kind': 'tablet'}, 'wait': 0})
        self.poll()
        send = lambda dev, cmd: self.raw(self.owner, 'POST', f'/v1/devices/{dev}/commands', cmd)  # noqa: E731
        sent = []
        for cmd in ({'action': 'reload'}, {'action': 'generic'}, {'action': 'restart_app'},
                    {'action': 'banner', 'on': True}, {'action': 'banner', 'on': False}):
            status, body, _, _ = send('tab-1', cmd)
            self.assertEqual(status, 200, cmd)
            sent.append(cmd)
        got = self.raw(tab, 'POST', '/v1/poll', {'wait': 0})[1]['commands']
        self.assertEqual([{k: v for k, v in c.items() if k not in ('id', 'expires')} for c in got], sent)
        # a tablet refuses PC actions and malformed tablet ones
        for bad in ({'action': 'restart', 'unit': 'app'}, {'action': 'logs', 'unit': 'app'},
                    {'action': 'banner'}, {'action': 'banner', 'on': 'yes'}, {'action': 'reboot'},
                    {'action': 'reload', 'unit': 'x'}):
            status = send('tab-1', bad)[0]
            if bad == {'action': 'reload', 'unit': 'x'}:
                self.assertEqual(status, 200)          # extra fields are dropped, not forwarded
                self.assertEqual(self.raw(tab, 'POST', '/v1/poll', {'wait': 0})[1]['commands'][0].keys()
                                 - {'id', 'expires'}, {'action'})
            else:
                self.assertEqual(status, 400, bad)
        # a PC refuses every tablet action
        for cmd in ({'action': 'reload'}, {'action': 'generic'}, {'action': 'restart_app'},
                    {'action': 'banner', 'on': True}):
            self.assertEqual(send('venue', cmd)[0], 400, cmd)

    def test_check_command_is_strict_per_kind(self):
        self.assertEqual(proto.check_command({'action': 'banner', 'on': True}, 'tablet'),
                         {'action': 'banner', 'on': True})
        with self.assertRaises(proto.ProtoError):
            proto.check_command({'action': 'reload'})
        with self.assertRaises(proto.ProtoError):
            proto.check_command({'action': 'restart', 'unit': 'app'}, 'tablet')

    def test_tablet_kind_only_for_device_keys(self):
        with mock.patch('builtins.print'), mock.patch('sys.stderr'):
            rc = spark_hub.cmd_enroll(argparse.Namespace(name='bad', role='owner', url=self.url,
                                                         kind='tablet', state=self.state))
        self.assertEqual(rc, 2)

    def test_oversize_body_refused(self):
        h = {proto.H_KEY: 'venue', 'Content-Length': str(proto.MAX_BODY + 1)}
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        c.request('POST', '/v1/poll', body=b'', headers=h)
        self.assertIn(c.getresponse().status, (401, 413))


@LINUX_ONLY
class AgentChecks(unittest.TestCase):
    CFG = {'units': ['nginx', 'app'], 'restartable': ['app'], 'tunnel': '', 'log_lines': 5}

    def run_cmd(self, cmd, **patch):
        with mock.patch('subprocess.run', **patch) as run:
            return spark_agent.execute(cmd, self.CFG), run

    def test_restart_only_what_the_list_names(self):
        ok = mock.Mock(returncode=0, stdout='', stderr='')
        res, run = self.run_cmd({'id': 'c1', 'action': 'restart', 'unit': 'app'}, return_value=ok)
        self.assertTrue(res['ok'])
        self.assertEqual(run.call_args[0][0],
                         ['sudo', '-n', '/usr/bin/systemctl', 'restart', 'app.service'])
        res, run = self.run_cmd({'id': 'c2', 'action': 'restart', 'unit': 'nginx'}, return_value=ok)
        self.assertFalse(res['ok'])
        self.assertIn('restart list', res['message'])
        run.assert_not_called()

    def test_everything_else_refused_without_running_anything(self):
        for cmd in ({'id': 'a', 'action': 'reboot', 'unit': 'app'},
                    {'id': 'b', 'action': 'exec', 'unit': 'app', 'argv': ['id']},
                    {'id': 'c', 'action': 'restart', 'unit': 'app; id'},
                    {'id': 'd', 'action': 'logs', 'unit': 'ssh'},
                    {'id': 'e', 'action': 'restart', 'unit': 'app', 'expires': 1}):
            res, run = self.run_cmd(cmd)
            self.assertFalse(res['ok'], cmd)
            run.assert_not_called()

    def test_logs_use_the_cursor(self):
        out = mock.Mock(returncode=0, stderr='',
                        stdout='2026-01-01T00:00:00 h app[1]: hello\n-- cursor: s=abc;i=1\n')
        res, run = self.run_cmd({'id': 'l', 'action': 'logs', 'unit': 'app', 'lines': 50,
                                 'cursor': 's=prev;i=0'}, return_value=out)
        self.assertEqual((res['ok'], res['lines'], res['cursor']),
                         (True, ['2026-01-01T00:00:00 h app[1]: hello'], 's=abc;i=1'))
        argv = run.call_args[0][0]
        self.assertEqual(argv[0], 'journalctl')
        self.assertIn('--after-cursor', argv)


@LINUX_ONLY
class EndToEnd(HubCase):
    """The real agent loop against the real hub, with the owner's transport on top."""

    def setUp(self):
        super().setUp()
        # short long-polls; the hub and agent import hubproto by bare name, a second module object
        for mod in (proto, spark_agent.proto, spark_hub.proto):
            patcher = mock.patch.object(mod, 'POLL_MAX_S', 1)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.cfg = AgentChecks.CFG
        self.state_a = {'probed': 0.0, 'results': [], 'done': []}
        self.agent_hub = spark_agent.Hub(self.dev)
        self.transport = hubtransport.HubTransport(self.owner)
        self.machine = load_machine()

    def agent_poll(self, probe=PROBE):
        with mock.patch.object(spark_agent, 'run_probe', return_value=probe):
            spark_agent.poll_once(self.agent_hub, self.cfg, self.state_a)

    def test_probe_arrives_as_a_normal_result(self):
        res = self.transport.fetch(self.machine)
        self.assertFalse(res.ok)
        self.assertIn('not heard', res.message)
        self.state_a['probed'] = 0
        with mock.patch.object(spark_agent, 'PROBE_EVERY_S', 0):
            self.agent_poll()
        res = self.transport.fetch(self.machine)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(res.data, parse_probe(json.dumps(PROBE)))

    def test_restart_roundtrip(self):
        self.agent_poll()
        results = []
        ok = mock.Mock(returncode=0, stdout='', stderr='')
        with mock.patch('subprocess.run', return_value=ok):
            t = threading.Thread(target=lambda: results.append(
                self.transport.restart(self.machine, 'system', 'app')))
            t.start()
            for _ in range(20):
                self.agent_poll()          # the agent's long-poll picks it up, then reports back
                if not t.is_alive():
                    break
            t.join(30)
        self.assertEqual((results[0].outcome, results[0].message), (DONE, 'app restarted'))

    def test_unit_outside_the_config_is_refused_before_the_hub(self):
        self.assertEqual(self.transport.restart(self.machine, 'system', 'nginx').outcome, REFUSED)
        self.assertEqual(self.transport.reboot(self.machine).outcome, REFUSED)

    def test_agent_refuses_a_unit_its_own_list_lacks(self):
        self.agent_poll()
        m2 = load_machine(HUB_MACHINE.replace('restartable = ["app"]', 'restartable = ["nginx"]'))
        results = []
        with mock.patch('subprocess.run') as run:
            t = threading.Thread(target=lambda: results.append(
                self.transport.restart(m2, 'system', 'nginx')))
            t.start()
            for _ in range(20):
                self.agent_poll()
                if not t.is_alive():
                    break
            t.join(30)
            run.assert_not_called()
        self.assertEqual(results[0].outcome, FAILED)

    def test_stale_probe_is_unreachable(self):
        self.agent_poll()
        self.server.hub.probes['venue']['received'] -= 600
        res = self.transport.fetch(self.machine)
        self.assertEqual((res.ok, res.problem), (False, UNREACHABLE))
        self.assertIn('10 min', res.message)

    def test_revoked_owner_key_is_an_error_not_a_crash(self):
        self.agent_poll()
        self.revoke('owner-pc')
        res = self.transport.fetch(self.machine)
        self.assertEqual((res.ok, res.problem), (False, ERROR))

    def test_unsigned_hub_answer_is_ignored(self):
        self.agent_poll()
        client = hubtransport.HubClient(self.owner)
        with mock.patch('sparkconnect.hubproto.check_response', return_value=False):
            with self.assertRaises(hubtransport.HubFailure):
                client.call('GET', '/v1/devices')

    def test_revoked_device_agent_stops_with_a_clear_error(self):
        self.revoke('venue')
        with self.assertRaises(spark_agent.HubError) as cm:
            self.agent_poll()
        self.assertTrue(cm.exception.fatal)

    def test_tail_polls_with_a_cursor(self):
        self.agent_poll()
        seen = []
        out = mock.Mock(returncode=0, stderr='',
                        stdout='2026-01-01T00:00:00 h app[1]: one\n-- cursor: s=1\n')
        stop = threading.Event()

        def pump():
            while not stop.is_set():
                self.agent_poll()

        with mock.patch('subprocess.run', return_value=out) as run:
            threading.Thread(target=pump, daemon=True).start()
            tail = self.transport.tail(self.machine, 'system', 'app', seen.append)
            deadline = time.time() + 20
            while not seen and time.time() < deadline:
                time.sleep(0.1)
            tail.stop()
            stop.set()
        self.assertEqual(seen[:1], ['2026-01-01T00:00:00 h app[1]: one'])
        self.assertTrue(run.called)


class Routing(unittest.TestCase):
    def test_routes_by_transport(self):
        ssh, hub = mock.Mock(), mock.Mock()
        r = RoutingTransport(ssh=ssh, hub=hub)
        r.fetch(load_machine())
        hub.fetch.assert_called_once()
        r.fetch(config.load(os.path.join(APP_DIR, 'machines.example.toml')).machines[0])
        ssh.fetch.assert_called_once()


if __name__ == '__main__':
    unittest.main()
