"""How Spark Connect reaches a machine: SSH (the system ssh client, so the owner's key,
~/.ssh/config aliases and known_hosts work as they do in a terminal), or the hub for a machine
that dials out (hubtransport.py). Both return the same Result, so the screens don't change;
RoutingTransport picks one per machine from its `transport` setting.

Every SSH call uses BatchMode (never a password prompt) and strict host key checking (an unknown
or changed host key stops the call; Spark Connect never accepts one)."""

import os
import shlex
import shutil
import subprocess
import threading
from dataclasses import dataclass
from typing import Callable, List, Optional

from . import LOG_LINES, SSH_TIMEOUT_S
from .config import SYSTEM, USER, Machine
from .core import WINDOWS, cache_dir, log
from .probe import (BAD_OUTPUT, NO_SSH, PROBE_FILE, TIMEOUT, ProbeError, Result,
                    classify_ssh_failure, has_probe_output, parse_probe)

# what a restart came to
DONE, NEEDS_PASSWORD, REFUSED, FAILED = 'done', 'needs_password', 'refused', 'failed'

_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
# systemctl --user needs the user's runtime folder; a non-interactive SSH login may not set it
USER_ENV = 'XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}" '


@dataclass
class ActionResult:
    outcome: str
    message: str = ''


def ssh_path() -> Optional[str]:
    return shutil.which('ssh')


def probe_text() -> str:
    with open(PROBE_FILE, encoding='utf-8') as f:
        return f.read()


def probe_script(machine: Machine, log_lines: int = LOG_LINES) -> str:
    """The probe with this machine's settings set above it, each quoted for sh. Sent on stdin,
    so nothing from the config is ever parsed as part of a remote command line."""
    def scoped(pair) -> str:
        return f"{pair[0]}:{pair[1]}" if pair else ''

    fo = machine.failover
    values = {
        'SC_UNITS': ' '.join(machine.units),
        'SC_USER_UNITS': ' '.join(machine.user_units),
        'SC_TUNNEL': scoped(machine.tunnel),
        'SC_FAILOVER_DIR': fo.dir if fo else '',
        'SC_ACTIVE_UNIT': scoped(fo.active_unit) if fo else '',
        'SC_NETMON_LOG': fo.netmon_log if fo else '',
        'SC_LOCAL_URLS': ' '.join(f"{n}={u}" for n, u in machine.local_checks),
        'SC_LOG_LINES': str(int(log_lines)),
        'SC_DESKTOP': '1' if machine.desktop else '',
    }
    head = ''.join(f"{k}={shlex.quote(v)}\n" for k, v in values.items())
    return head + probe_text()


class SshTransport:
    name = 'ssh'

    def __init__(self, ssh: Optional[str] = None, extra_options: Optional[List[str]] = None,
                 multiplex: Optional[bool] = None):
        self.ssh = ssh or ssh_path()
        self.extra = list(extra_options or [])
        # Windows' OpenSSH has no ControlMaster; elsewhere one connection per host is reused
        self.multiplex = (not WINDOWS) if multiplex is None else multiplex

    def base_argv(self, machine: Machine, tty: bool = False, mux: Optional[bool] = None,
                  opts: Optional[List[str]] = None) -> List[str]:
        """ssh with the safe options. mux=False gives a connection of its own (a screen share's
        request and forward must end when we end them, which a shared one wouldn't); opts go in
        before the host (for example -N and -L)."""
        argv = [self.ssh or 'ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
                '-o', 'ConnectTimeout=8', '-o', 'ServerAliveInterval=10',
                '-o', 'ServerAliveCountMax=2']
        if (self.multiplex if mux is None else mux):
            argv += ['-o', 'ControlMaster=auto',
                     '-o', f"ControlPath={os.path.join(cache_dir(), 'cm-%C')}",
                     '-o', 'ControlPersist=300']
        if self.multiplex and mux is False:
            argv += ['-o', 'ControlMaster=no', '-o', 'ControlPath=none']
        argv += self.extra
        argv += list(opts or [])
        if machine.port:
            argv += ['-p', str(machine.port)]
        argv.append('-t' if tty else '-T')
        argv += ['--', machine.host]
        return argv

    def _run(self, machine: Machine, remote: str, stdin: Optional[str] = None,
             timeout: float = SSH_TIMEOUT_S):
        return subprocess.run(self.base_argv(machine) + [remote], input=stdin,
                              capture_output=True, text=True, encoding='utf-8',
                              errors='replace', timeout=timeout, creationflags=_NO_WINDOW)

    def fetch(self, machine: Machine) -> Result:
        """One refresh: the probe over one SSH call."""
        if not self.ssh:
            return Result(machine.name, False, problem=NO_SSH, message="ssh is not installed")
        try:
            script = probe_script(machine)
        except OSError as exc:
            return Result(machine.name, False, problem=BAD_OUTPUT,
                          message=f"probe.sh is missing: {exc}")
        try:
            done = self._run(machine, 'sh -s', stdin=script)
        except subprocess.TimeoutExpired:
            log.info("%s: timed out", machine.name)
            return Result(machine.name, False, problem=TIMEOUT,
                          message=f"no answer in {SSH_TIMEOUT_S} s")
        except OSError as exc:
            return Result(machine.name, False, problem=NO_SSH, message=str(exc))
        return result_from_ssh(machine.name, done.returncode, done.stdout, done.stderr)

    def restart(self, machine: Machine, scope: str, unit: str) -> ActionResult:
        """Restart one unit the config marks restartable. A system unit goes through sudo -n:
        if sudo wants a password, nothing runs and the outcome says so."""
        if not machine.can_restart(scope, unit):
            return ActionResult(REFUSED, f"{scope}:{unit} is not restartable in the config")
        if scope == USER:
            remote = f"{USER_ENV}systemctl --user restart -- {shlex.quote(unit)}"
        else:
            remote = f"sudo -n systemctl restart -- {shlex.quote(unit)}"
        log.info("%s: restart %s:%s", machine.name, scope, unit)
        try:
            done = self._run(machine, remote, timeout=60)
        except subprocess.TimeoutExpired:
            return ActionResult(FAILED, "no answer in 60 s; the restart may still be running")
        except OSError as exc:
            return ActionResult(FAILED, str(exc))
        err = (done.stderr or '').strip()
        if done.returncode == 0:
            return ActionResult(DONE)
        low = err.lower()
        if scope == SYSTEM and ('password is required' in low or 'terminal is required' in low
                                or 'askpass' in low):
            return ActionResult(NEEDS_PASSWORD, err)
        if done.returncode == 255:
            problem, message, _ = classify_ssh_failure(255, err)
            return ActionResult(FAILED, message)
        return ActionResult(FAILED, err.splitlines()[-1] if err else
                            f"exited with {done.returncode}")

    def reboot(self, machine: Machine) -> ActionResult:
        """Reboot a machine whose config allows it, through sudo -n: if sudo wants a password,
        nothing runs and the outcome says so. The connection may drop as the machine goes
        down; that counts as done."""
        if 'reboot' not in machine.allow:
            return ActionResult(REFUSED, "reboot is not allowed in the config")
        log.info("%s: reboot", machine.name)
        try:
            done = self._run(machine, 'sudo -n systemctl reboot', timeout=30)
        except subprocess.TimeoutExpired:
            return ActionResult(DONE, "no answer in 30 s; it is probably going down")
        except OSError as exc:
            return ActionResult(FAILED, str(exc))
        err = (done.stderr or '').strip()
        low = err.lower()
        if done.returncode == 0:
            return ActionResult(DONE)
        if 'password is required' in low or 'terminal is required' in low or 'askpass' in low:
            return ActionResult(NEEDS_PASSWORD, err)
        if done.returncode == 255 and ('closed by remote host' in low
                                       or 'connection reset' in low or 'broken pipe' in low):
            return ActionResult(DONE)
        if done.returncode == 255:
            _problem, message, _ = classify_ssh_failure(255, err)
            return ActionResult(FAILED, message)
        return ActionResult(FAILED, err.splitlines()[-1] if err else
                            f"exited with {done.returncode}")

    def pause_failover(self, standby: Machine, minutes: int) -> ActionResult:
        """Before its primary reboots: set the standby's failover maintenance flag
        (maintenance.sh in its failover dir), so it doesn't take the sites over while the
        primary is down. The flag expires on its own after minutes."""
        if not standby.failover:
            return ActionResult(REFUSED, f"{standby.name} has no failover in the config")
        script = f"{standby.failover.dir.rstrip('/')}/maintenance.sh"
        if script.startswith('~/'):
            script = '"$HOME"/' + shlex.quote(script[2:])
        else:
            script = shlex.quote(script)
        log.info("%s: pause failover for %d min", standby.name, minutes)
        try:
            done = self._run(standby, f"{script} on {int(minutes)}", timeout=SSH_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            return ActionResult(FAILED, f"no answer in {SSH_TIMEOUT_S} s")
        except OSError as exc:
            return ActionResult(FAILED, str(exc))
        if done.returncode == 0:
            return ActionResult(DONE, (done.stdout or '').strip())
        err = (done.stderr or '').strip()
        if done.returncode == 255:
            _problem, message, _ = classify_ssh_failure(255, err)
            return ActionResult(FAILED, message)
        return ActionResult(FAILED, err.splitlines()[-1] if err else
                            f"exited with {done.returncode}")

    def tail(self, machine: Machine, scope: str, unit: str, on_line: Callable[[str], None],
             lines: int = 200) -> 'Tail':
        remote = ((USER_ENV + "journalctl --user " if scope == USER else "journalctl ") +
                  f"-u {shlex.quote(unit)} -f -n {int(lines)} -o short-iso --no-pager")
        return Tail(self.base_argv(machine) + [remote], on_line)


class RoutingTransport:
    """Sends each call to the transport the machine's config names: ssh, or the hub for a
    machine that dials out. Anything else (the screen share's ssh argv, for one) is SSH's."""

    def __init__(self, ssh: Optional[SshTransport] = None, hub=None):
        from .hubtransport import HubTransport
        self.ssh = ssh or SshTransport()
        self.hub = hub or HubTransport()

    def _for(self, machine: Machine):
        return self.hub if machine.transport == 'hub' else self.ssh

    def fetch(self, machine: Machine) -> Result:
        return self._for(machine).fetch(machine)

    def restart(self, machine: Machine, scope: str, unit: str) -> ActionResult:
        return self._for(machine).restart(machine, scope, unit)

    def reboot(self, machine: Machine) -> ActionResult:
        return self._for(machine).reboot(machine)

    def pause_failover(self, standby: Machine, minutes: int) -> ActionResult:
        if standby.transport == 'hub':
            return ActionResult(FAILED, f"{standby.name} is reached through the hub, which "
                                        "can't run maintenance.sh")
        return self.ssh.pause_failover(standby, minutes)

    def tail(self, machine: Machine, scope: str, unit: str, on_line, lines: int = 200):
        return self._for(machine).tail(machine, scope, unit, on_line, lines)

    def __getattr__(self, name):      # base_argv and the rest of SshTransport
        return getattr(self.ssh, name)


def result_from_ssh(name: str, returncode: Optional[int], stdout: str, stderr: str) -> Result:
    if returncode == 0 or has_probe_output(stdout):
        try:
            return Result(name, True, data=parse_probe(stdout))
        except ProbeError as exc:
            if returncode == 0:
                return Result(name, False, problem=BAD_OUTPUT, message=str(exc))
    problem, message, fingerprint = classify_ssh_failure(returncode, stderr)
    log.info("%s: %s (%s)", name, problem, message)
    return Result(name, False, problem=problem, message=message, fingerprint=fingerprint)


class Tail:
    """A live journalctl -f over SSH. Lines arrive on a thread and go to on_line, which must
    hand them to Tk's thread itself. stop() ends the ssh process."""

    def __init__(self, argv: List[str], on_line: Callable[[str], None]):
        self.on_line = on_line
        self.proc: Optional[subprocess.Popen] = None
        try:
            self.proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, text=True, encoding='utf-8',
                                         errors='replace', creationflags=_NO_WINDOW)
        except OSError as exc:
            on_line(f"[{exc}]")
            return
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        assert self.proc is not None and self.proc.stdout is not None
        for line in self.proc.stdout:
            self.on_line(line.rstrip('\n'))

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
