"""The hub transport: machines that dial out are reached through the hub (hub/spark_hub.py)
instead of SSH. It returns the same Result and ActionResult as the SSH transport, so no screen
changes. The owner's key lives in ~/.config/spark-connect/hub.json (mode 0600), written by
`spark-connect --hub-key CREDENTIAL`. Protocol: docs/spark-connect-hub-protocol.md."""

import json
import os
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, Optional, Tuple

from . import hubproto as proto
from .config import SYSTEM, Machine
from .core import config_dir, log
from .probe import ERROR, TIMEOUT, UNREACHABLE, ProbeError, Result, parse_probe

HUB_FILE_ENV = 'SPARK_CONNECT_HUB_FILE'
RESTART_WAIT_S = 55
TAIL_EVERY_S = 3


class HubFailure(Exception):
    def __init__(self, problem: str, message: str):
        super().__init__(message)
        self.problem, self.message = problem, message


def hub_file() -> str:
    return os.environ.get(HUB_FILE_ENV) or os.path.join(config_dir(), 'hub.json')


def save_credential(blob: str) -> str:
    """Store an owner credential from `spark-hub enroll --role owner`. Returns its key id."""
    cred = proto.parse_credential(blob)
    os.makedirs(os.path.dirname(hub_file()), mode=0o700, exist_ok=True)
    proto.write_private(hub_file(), json.dumps(cred, indent=1) + '\n')
    return cred['id']


def load_credential() -> Optional[Dict[str, str]]:
    try:
        with open(hub_file(), encoding='utf-8') as f:
            data = json.load(f)
        return proto.parse_credential(proto.make_credential(
            str(data.get('url')), str(data.get('id')), str(data.get('key'))))
    except (OSError, ValueError):
        return None


def _outcomes():
    from .transport import DONE, FAILED, REFUSED, ActionResult   # transport imports us: late
    return DONE, FAILED, REFUSED, ActionResult


class HubClient:
    def __init__(self, cred: Dict[str, str]):
        self.url, self.id, self.key = cred['url'], cred['id'], cred['key']

    def call(self, method: str, path: str, payload: Optional[Dict[str, Any]] = None,
             timeout: float = 20) -> Tuple[int, Dict[str, Any]]:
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
                    raise HubFailure(ERROR, "this PC's clock and the hub's differ by more than "
                                     f"{proto.SKEW_S} s: fix the time")
                raise HubFailure(ERROR, "the hub refused this key (revoked, or the credential is "
                                 "wrong): run spark-connect --hub-key again")
        except TimeoutError:
            raise HubFailure(TIMEOUT, f"the hub did not answer in {int(timeout)} s")
        except (urllib.error.URLError, OSError) as exc:
            raise HubFailure(UNREACHABLE, f"cannot reach the hub: {getattr(exc, 'reason', exc)}")
        if not proto.check_response(self.key, status, headers[proto.H_NONCE], data, sig):
            raise HubFailure(ERROR, "the hub's answer is not signed with this key; ignored")
        try:
            parsed = json.loads(data)
        except ValueError:
            raise HubFailure(ERROR, "the hub sent something that is not JSON")
        return status, parsed if isinstance(parsed, dict) else {}


class HubTransport:
    name = 'hub'

    def __init__(self, cred: Optional[Dict[str, str]] = None):
        self._cred = cred

    def client(self) -> HubClient:
        cred = self._cred or load_credential()
        if not cred:
            raise HubFailure(ERROR, "no hub key on this PC: run spark-connect --hub-key "
                             "'sc1....' (from `spark-hub enroll NAME --role owner`)")
        return HubClient(cred)

    def fetch(self, machine: Machine) -> Result:
        try:
            status, data = self.client().call('GET', f"/v1/devices/{machine.device}/probe")
        except HubFailure as exc:
            return Result(machine.name, False, problem=exc.problem, message=exc.message)
        if status == 404:
            return Result(machine.name, False, problem=UNREACHABLE,
                          message="the hub has not heard from this device yet" if
                          'report' in data.get('error', '') else
                          f"the hub has no device '{machine.device}'")
        if status != 200:
            return Result(machine.name, False, problem=ERROR, message=f"the hub answered {status}")
        age = int(data.get('age_s', 0))
        if age > proto.STALE_S:
            mins = max(1, age // 60)
            return Result(machine.name, False, problem=UNREACHABLE,
                          message=f"the device last reported {mins} min ago")
        try:
            parsed = parse_probe(json.dumps(data.get('probe')))
        except ProbeError as exc:
            return Result(machine.name, False, problem='bad_output', message=str(exc))
        return Result(machine.name, True, data=parsed, at=time.time() - age)

    def _command(self, machine: Machine, params: Dict[str, Any], wait: float):
        client = self.client()
        status, data = client.call('POST', f"/v1/devices/{machine.device}/commands", params)
        if status != 200:
            raise HubFailure(ERROR, data.get('error', f"the hub answered {status}"))
        cid = data_id(data)
        end = time.time() + wait
        while True:
            left = end - time.time()
            status, data = client.call('GET', f"/v1/commands/{cid}?wait="
                                       f"{int(max(1, min(left, proto.POLL_MAX_S)))}",
                                       timeout=proto.POLL_MAX_S + 15)
            if status != 200:
                raise HubFailure(ERROR, data.get('error', f"the hub answered {status}"))
            if data.get('state') in ('done', 'expired'):
                return data
            if left <= 0:
                return data

    def restart(self, machine: Machine, scope: str, unit: str):
        DONE, FAILED, REFUSED, ActionResult = _outcomes()
        if scope != SYSTEM or not machine.can_restart(scope, unit):
            return ActionResult(REFUSED, f"{scope}:{unit} is not restartable in the config")
        log.info("%s: restart %s over the hub", machine.name, unit)
        try:
            got = self._command(machine, {'action': 'restart', 'unit': unit}, RESTART_WAIT_S)
        except HubFailure as exc:
            return ActionResult(FAILED, exc.message)
        result = got.get('result')
        if got.get('state') == 'expired':
            return ActionResult(FAILED, "the device did not pick the command up in time")
        if not result:
            return ActionResult(FAILED, "no answer yet; the restart may still be running")
        return ActionResult(DONE if result.get('ok') else FAILED, result.get('message', ''))

    def reboot(self, machine: Machine):
        _DONE, _FAILED, REFUSED, ActionResult = _outcomes()
        return ActionResult(REFUSED, "reboot is not offered over the hub")

    def tail(self, machine: Machine, scope: str, unit: str, on_line: Callable[[str], None],
             lines: int = 200) -> 'HubTail':
        return HubTail(self, machine, unit, on_line, min(lines, proto.LOG_LINES_MAX))


def data_id(payload: Dict[str, Any]) -> str:
    cid = payload.get('id', '')
    if not isinstance(cid, str) or not cid.isalnum():
        raise HubFailure(ERROR, "the hub sent a bad command id")
    return cid


class HubTail:
    """Follows a journal by asking for the lines after the last cursor every few seconds."""

    def __init__(self, transport: HubTransport, machine: Machine, unit: str,
                 on_line: Callable[[str], None], lines: int):
        self.stop_event = threading.Event()
        self.stopped = False
        threading.Thread(target=self._run, args=(transport, machine, unit, on_line, lines),
                         daemon=True).start()

    def _run(self, transport, machine, unit, on_line, lines):
        cursor: Optional[str] = None
        said = ''
        while not self.stop_event.is_set():
            params: Dict[str, Any] = {'action': 'logs', 'unit': unit, 'lines': lines}
            if cursor:
                params['cursor'] = cursor
            try:
                got = transport._command(machine, params, 30)
                result = got.get('result')
                if result and result.get('ok'):
                    for line in result.get('lines', []):
                        on_line(line)
                    cursor = result.get('cursor') or cursor
                    lines = 100
                    said = ''
                else:
                    msg = (result or {}).get('message') or "no answer from the device"
                    if msg != said:
                        on_line(f"[{msg}]")
                        said = msg
            except HubFailure as exc:
                if exc.message != said:
                    on_line(f"[{exc.message}]")
                    said = exc.message
            self.stop_event.wait(TAIL_EVERY_S)

    def stop(self):
        self.stop_event.set()
