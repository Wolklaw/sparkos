"""Printers through CUPS' own commands (lpstat, cancel, cupsenable), which the image has in
cups-client. They are read-only except cancelling a job and pausing or resuming a printer.
`runner(argv)` runs a program and returns a CompletedProcess (core.run, or a fake in tests)."""

import re
import subprocess
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from . import core


@dataclass
class Printer:
    name: str
    state: str                 # 'idle', 'printing', 'stopped'
    default: bool = False
    detail: str = ''           # "Paused", "Out of paper", ...
    job: str = ''              # the job it is printing now, e.g. "Office-12"


@dataclass
class Job:
    id: str                    # "Office-12", what `cancel` takes
    printer: str
    user: str
    size: str
    when: str


@dataclass
class PrintState:
    available: bool = False
    printers: List[Printer] = field(default_factory=list)
    jobs: List[Job] = field(default_factory=list)


_PRINTER = re.compile(r'^printer (\S+) (?:is (idle)|now printing (\S+?)|disabled)(?:\.|\s|$)\s*(.*)$')
_JOB = re.compile(r'^(\S+-\d+)\s+(\S+)\s+(\d+)\s+(.*)$')


def parse_printers(text: str) -> List[Printer]:
    printers: Dict[str, Printer] = {}
    default = ''
    for line in text.splitlines():
        m = _PRINTER.match(line.strip())
        if m:
            name, idle, printing, rest = m.groups()
            if printing:
                state = 'printing'
            elif idle:
                state = 'idle'
            else:
                state = 'stopped'
            detail = ''
            if state == 'stopped':
                detail = rest.split(' - ', 1)[-1].strip() if ' - ' in rest else ''
                if not detail or detail == '-':
                    detail = 'Paused'
            elif 'disabled' in rest:
                state, detail = 'stopped', 'Paused'
            printers[name] = Printer(name, state, detail=detail, job=printing or '')
            continue
        m = re.match(r'^system default destination: (\S+)', line.strip())
        if m:
            default = m.group(1)
    if default in printers:
        printers[default].default = True
    return list(printers.values())


def parse_jobs(text: str) -> List[Job]:
    jobs = []
    for line in text.splitlines():
        m = _JOB.match(line.strip())
        if m:
            job_id, user, size, when = m.groups()
            jobs.append(Job(job_id, job_id.rsplit('-', 1)[0], user, size, when.strip()))
    return jobs


def run_async(cmd: List[str], done: Callable, timeout: int = 5) -> None:
    """Run a program without blocking the main loop. done(CompletedProcess) is called from the
    main loop, with returncode 127 / 124 / 126 for missing / timed out / failed like core.run."""
    from gi.repository import Gio, GLib
    launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE |
                                          Gio.SubprocessFlags.STDERR_PIPE)
    launcher.setenv('LC_ALL', 'C', True)
    launcher.setenv('LANG', 'C', True)
    try:
        proc = launcher.spawnv(list(cmd))
    except GLib.Error as e:
        missing = e.matches(GLib.spawn_error_quark(), GLib.SpawnError.NOENT)
        done(subprocess.CompletedProcess(cmd, 127 if missing else 126, '', f"{cmd[0]}: {e.message}"))
        return
    state = {'timed_out': False, 'timer': 0}

    def on_timeout():
        state['timer'] = 0
        state['timed_out'] = True
        proc.force_exit()
        return False

    def finished(_proc, result):
        if state['timer']:
            GLib.source_remove(state['timer'])
        try:
            _ok, out, err = proc.communicate_utf8_finish(result)
        except GLib.Error:
            out = err = ''
        if state['timed_out']:
            done(subprocess.CompletedProcess(cmd, 124, '', f"{cmd[0]}: timed out"))
            return
        code = proc.get_exit_status() if proc.get_if_exited() else -1
        done(subprocess.CompletedProcess(cmd, code, out or '', err or ''))

    state['timer'] = GLib.timeout_add_seconds(timeout, on_timeout)
    proc.communicate_utf8_async(None, None, finished)


def _state_from(r, jobs_out=None) -> PrintState:
    s = PrintState()
    if r.returncode == 127:
        return s
    if r.returncode != 0 and 'not running' in (r.stderr or '').lower():
        return s
    s.available = True
    s.printers = parse_printers(r.stdout)
    if jobs_out is not None and jobs_out.returncode == 0:
        s.jobs = parse_jobs(jobs_out.stdout)
    return s


class Printing:
    def __init__(self, runner: Callable = core.run):
        self.run = runner

    def state(self) -> PrintState:
        r = self.run(['lpstat', '-p', '-d'])
        if r.returncode == 127 or (r.returncode != 0 and
                                   'not running' in (r.stderr or '').lower()):
            return _state_from(r)
        return _state_from(r, self.run(['lpstat', '-o']))

    def state_async(self, done: Callable[[PrintState], None]) -> None:
        """Like state() but off the main loop. A runner given by a test stays synchronous."""
        if self.run is not core.run:
            done(self.state())
            return

        def got_printers(r):
            s = _state_from(r)
            if not s.available:
                done(s)
                return
            run_async(['lpstat', '-o'], lambda j: done(_state_from(r, j)))

        run_async(['lpstat', '-p', '-d'], got_printers)

    def cancel(self, job_id: str) -> bool:
        return self.run(['cancel', job_id]).returncode == 0

    def set_paused(self, printer: str, paused: bool) -> bool:
        return self.run(['cupsdisable' if paused else 'cupsenable', printer]).returncode == 0


def add_printer_command(which: Callable[[str], Optional[str]] = core.which) -> Optional[List[str]]:
    """Spark Settings' printers page when this PC has it, else system-config-printer."""
    if which('spark-settings'):
        return ['spark-settings', '--page', 'printers']
    if which('system-config-printer'):
        return ['system-config-printer']
    return None
