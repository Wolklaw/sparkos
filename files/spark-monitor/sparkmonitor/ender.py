"""End task: ask politely (SIGTERM), wait, then force it (SIGKILL) if it's still running.

pidfds (Linux 5.3+) pin each process, so a PID that is reused by a new process while we wait
is never signalled by mistake. Without them, the start time from /proc/<pid>/stat does it.

When ending an app or process tree, Ender also follows live descendants from /proc, process
groups owned by the target tree (so reparented orphans are caught after a parent exits), and
dedicated app/Flatpak cgroups (reading cgroup.procs recursively and using cgroup.kill on
SIGKILL escalation when safe)."""

import errno
import os
import re
import select
import signal
import time
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

from .source import Source, listdir, read_bytes

RUNNING, ENDED, FORCED, FAILED, PARTLY = 'running', 'ended', 'forced', 'failed', 'partly'

_UNSAFE_CGROUP_LEAF = re.compile(
    r'^(session-\w+\.scope|init\.scope|user@\d+\.service|'
    r'spark-compositor.*|spark-shell.*|spark-session.*|greetd.*)$', re.I)


def _stat_info(src: Source, pid: int) -> Optional[Tuple[int, int, int, int]]:
    """(ppid, pgid, sid, start_time) for a live non-zombie process, or None."""
    data = read_bytes(f'{src.proc}/{pid}/stat')
    if not data:
        return None
    right = data.rfind(b')')
    if right < 0:
        return None
    fields = data[right + 2:].split(None, 20)
    if len(fields) < 20 or fields[0] == b'Z':
        return None                       # a zombie has exited; it only waits to be reaped
    try:
        return int(fields[1]), int(fields[2]), int(fields[3]), int(fields[19])
    except ValueError:
        return None


def _start_time(src: Source, pid: int) -> Optional[int]:
    info = _stat_info(src, pid)
    return info[3] if info is not None else None


def _proc_cgroup(src: Source, pid: int) -> str:
    """The cgroup v2 path ("0::/user.slice/...") for a PID, or empty string."""
    data = read_bytes(f'{src.proc}/{pid}/cgroup')
    if not data:
        return ""
    for line in data.decode('utf-8', 'replace').splitlines():
        if line.startswith('0::'):
            return line[3:].strip()
    return ""


def _cgroup_scope(cgroup: str) -> str:
    """Normalize a cgroup v2 path to its enclosing unit/scope root (stripping sub-cgroups)."""
    if not cgroup or not cgroup.startswith('/'):
        return ""
    segs = [s for s in cgroup.split('/') if s]
    if not segs:
        return ""
    if segs == ['init.scope']:
        return '/init.scope'
    if segs[0] == 'system.slice' and len(segs) > 1:
        return '/' + '/'.join(segs[:2])
    for i, seg in enumerate(segs):
        if re.fullmatch(r'session-\w+\.scope', seg):
            return '/' + '/'.join(segs[:i + 1])
        if seg.startswith('user@') and seg.endswith('.service'):
            rest = segs[i + 1:]
            if not rest:
                return '/' + '/'.join(segs[:i + 1])
            for j, sub in enumerate(rest):
                if not sub.endswith('.slice'):
                    return '/' + '/'.join(segs[:i + 1] + rest[:j + 1])
            return '/' + '/'.join(segs)
    return '/' + '/'.join(segs)


def _is_safe_cgroup(cgroup_path: Optional[str]) -> bool:
    """True only for a dedicated app/service scope, never for a login session or root."""
    if not cgroup_path or not cgroup_path.startswith('/'):
        return False
    segs = [s for s in cgroup_path.split('/') if s]
    if len(segs) < 2:
        return False
    leaf = segs[-1]
    if not leaf.endswith(('.scope', '.service')):
        return False
    if _UNSAFE_CGROUP_LEAF.match(leaf):
        return False
    return True


def _cgroup_pids(cgroup_path: str) -> List[int]:
    """Every live PID in a cgroup v2 directory and its sub-cgroups."""
    root = os.path.join('/sys/fs/cgroup', cgroup_path.lstrip('/'))
    if not os.path.isdir(root):
        return []
    out: List[int] = []
    seen: Set[int] = set()
    stack = [root]
    while stack:
        folder = stack.pop()
        data = read_bytes(os.path.join(folder, 'cgroup.procs'))
        if data:
            for tok in data.split():
                if tok.isdigit():
                    pid = int(tok)
                    if pid not in seen:
                        seen.add(pid)
                        out.append(pid)
        for name in listdir(folder):
            sub = os.path.join(folder, name)
            if os.path.isdir(sub):
                stack.append(sub)
    return out


def _scan_proc(src: Source) -> Tuple[Dict[int, List[int]], Dict[int, List[int]],
                                     Dict[int, int], Dict[int, int], Dict[int, int]]:
    """Live (children_by_ppid, pids_by_pgid, ppid_by_pid, pgid_by_pid, sid_by_pid) from /proc."""
    children: Dict[int, List[int]] = {}
    by_pgid: Dict[int, List[int]] = {}
    ppid_of: Dict[int, int] = {}
    pgid_of: Dict[int, int] = {}
    sid_of: Dict[int, int] = {}
    for name in listdir(src.proc):
        if not name.isdigit():
            continue
        pid = int(name)
        if pid == 2:
            continue
        info = _stat_info(src, pid)
        if info is None:
            continue
        ppid, pgid, sid, _start = info
        if ppid == 2:
            continue
        children.setdefault(ppid, []).append(pid)
        by_pgid.setdefault(pgid, []).append(pid)
        ppid_of[pid] = ppid
        pgid_of[pid] = pgid
        sid_of[pid] = sid
    return children, by_pgid, ppid_of, pgid_of, sid_of


def _descendants(roots: Iterable[int], children: Dict[int, List[int]],
                 skip: Optional[Callable[[int], bool]] = None) -> List[int]:
    """All descendants of roots (deepest first), followed by the roots themselves.
    Never includes or descends into any PID for which skip(pid) is True."""
    out: List[int] = []
    seen: Set[int] = set()

    def walk(q: int, depth: int = 0) -> None:
        if q in seen or depth > 64:
            return
        seen.add(q)
        if skip is not None and skip(q):
            return
        for c in children.get(q, ()):
            walk(c, depth + 1)
        out.append(q)

    for r in roots:
        walk(r)
    return out


class Ender:
    """Ends a set of processes without blocking: call poll() every few hundred ms until it
    returns something other than RUNNING."""

    def __init__(self, src: Source, pids: Iterable[int], grace: float = 5.0,
                 more: Optional[Callable[[], List[int]]] = None,
                 clock: Callable[[], float] = time.monotonic,
                 tree: bool = False,
                 cgroup: Optional[str] = None,
                 starts: Optional[Dict[int, int]] = None,
                 protected: Optional[Callable[[int], bool]] = None,
                 exclude: Optional[Callable[[int], bool]] = None,
                 cross_apps: bool = False):
        self.src, self.grace, self.more, self.clock = src, grace, more, clock
        self.tree = tree
        self.cgroup = cgroup if _is_safe_cgroup(cgroup) else None
        self.starts: Dict[int, int] = dict(starts) if starts else {}
        self.protected = protected
        self.exclude = exclude
        self.cross_apps = cross_apps
        self.pids = [p for p in dict.fromkeys(pids) if p != os.getpid()]
        self._initial_set: Set[int] = set(self.pids)
        self._seen_pids: Set[int] = set(self.pids)
        self._external_parents: Set[int] = set()
        self._allowed_scopes: Set[str] = set()
        self.owned_pgids: Set[int] = set()
        self.handles: Dict[int, Tuple[str, object]] = {}    # pid -> ('fd', fd) or ('start', t)
        self.denied: List[int] = []
        self._killed_pids: Set[int] = set()
        self.deadline = 0.0
        self.killed = False
        self.result = RUNNING

    def _is_protected(self, pid: int) -> bool:
        if pid == os.getpid() or pid == 1:
            return True
        return bool(self.protected and self.protected(pid))

    def _is_excluded_direct(self, pid: int, cgroup_cache: Optional[Dict[int, str]] = None) -> bool:
        if pid in self._initial_set:
            return False
        if self._is_protected(pid):
            return True
        if self.exclude and self.exclude(pid):
            return True
        if not self.cross_apps:
            cg = cgroup_cache.get(pid) if cgroup_cache is not None else None
            if cg is None:
                cg = _proc_cgroup(self.src, pid)
                if cgroup_cache is not None:
                    cgroup_cache[pid] = cg
            if cg:
                if self.cgroup:
                    if not (cg == self.cgroup or cg.startswith(self.cgroup + '/')):
                        return True
                else:
                    sc = _cgroup_scope(cg)
                    if sc and self._allowed_scopes and sc not in self._allowed_scopes:
                        return True
                    if not self._allowed_scopes and _is_safe_cgroup(sc):
                        return True
        return False

    def _is_excluded(self, pid: int, cgroup_cache: Optional[Dict[int, str]] = None,
                     ppid_of: Optional[Dict[int, int]] = None) -> bool:
        if pid in self._initial_set:
            return False
        if self._is_excluded_direct(pid, cgroup_cache):
            return True
        if ppid_of is not None:
            # Also exclude unsampled descendants of an excluded app/scope below our target tree.
            cur = ppid_of.get(pid)
            seen = {pid}
            for _ in range(64):
                if not cur or cur <= 1 or cur in seen:
                    break
                if cur in self._seen_pids or cur in self._initial_set or cur in self._external_parents:
                    break
                seen.add(cur)
                if self._is_excluded_direct(cur, cgroup_cache):
                    return True
                cur = ppid_of.get(cur)
        return False

    def _mark_denied(self, pid: int) -> None:
        if pid not in self.denied:
            self.denied.append(pid)

    def _open(self, pid: int, expected_start: Optional[int] = None) -> bool:
        if pid == os.getpid() or pid in self.denied:
            return False
        if pid in self.handles:
            return True
        perm_err = False
        if hasattr(os, 'pidfd_open'):
            try:
                fd = os.pidfd_open(pid)
            except OSError as exc:
                if exc.errno == errno.ESRCH:
                    return False
                if exc.errno in (errno.EPERM, errno.EACCES):
                    perm_err = True
            else:
                if expected_start is not None:
                    actual = _start_time(self.src, pid)
                    if actual is None or actual != expected_start:
                        try:
                            os.close(fd)
                        except OSError:
                            pass
                        return False
                self.handles[pid] = ('fd', fd)
                return True
        start = _start_time(self.src, pid)
        if start is None:
            if perm_err:
                self._mark_denied(pid)
            return False
        if expected_start is not None and start != expected_start:
            return False
        self.handles[pid] = ('start', start)
        return True

    def _send(self, pid: int, sig: int) -> None:
        entry = self.handles.get(pid)
        if entry is None:
            return
        kind, handle = entry
        try:
            if kind == 'fd':
                signal.pidfd_send_signal(handle, sig)
            elif kind == 'start' and _start_time(self.src, pid) == handle:
                os.kill(pid, sig)
        except ProcessLookupError:
            pass
        except PermissionError:
            self._mark_denied(pid)

    def _alive(self, pid: int) -> bool:
        entry = self.handles.get(pid)
        if entry is None:
            return False
        kind, handle = entry
        if kind == 'fd':
            # a pidfd becomes readable when the process exits (including zombies)
            if hasattr(select, 'poll'):
                p = select.poll()
                p.register(handle, select.POLLIN)
                return not p.poll(0)
            ready, _, _ = select.select([handle], [], [], 0)
            return not ready
        if kind == 'start':
            return _start_time(self.src, pid) == handle
        return False

    def _discover(self, initial: bool = False) -> List[int]:
        """Find any live processes in the target tree, owned process groups, cgroup, or more()."""
        found: List[int] = []
        seen: Set[int] = set()
        cgroup_cache: Dict[int, str] = {}

        need_proc = self.tree or bool(self.cgroup)
        if need_proc:
            children, by_pgid, ppid_of, pgid_of, sid_of = _scan_proc(self.src)
        else:
            children, by_pgid, ppid_of, pgid_of, sid_of = {}, {}, {}, {}, {}

        if initial and not self.cross_apps:
            if self.cgroup:
                sc = _cgroup_scope(self.cgroup)
                if sc:
                    self._allowed_scopes.add(sc)
            for pid in self.pids:
                cg = _proc_cgroup(self.src, pid)
                cgroup_cache[pid] = cg
                sc = _cgroup_scope(cg)
                if sc:
                    self._allowed_scopes.add(sc)

        def is_excluded(pid: int) -> bool:
            return self._is_excluded(pid, cgroup_cache, ppid_of if need_proc else None)

        def add(pid: int) -> None:
            if pid == os.getpid() or pid in seen or pid in self.handles or pid in self.denied:
                return
            if is_excluded(pid):
                return
            seen.add(pid)
            self._seen_pids.add(pid)
            found.append(pid)

        cg_pids: List[int] = []
        if self.cgroup:
            for pid in _cgroup_pids(self.cgroup):
                if not is_excluded(pid):
                    cg_pids.append(pid)
                    add(pid)

        if self.tree:
            roots = list(dict.fromkeys(list(self.pids) + list(self.handles.keys()) + cg_pids))
            desc = _descendants(roots, children, skip=is_excluded)
            target_set = set(desc) | self._initial_set | set(cg_pids)
            self._seen_pids.update(target_set)
            if initial:
                for p in self._initial_set:
                    pp = ppid_of.get(p)
                    if pp and pp > 1 and pp not in target_set:
                        self._external_parents.add(pp)
                my_pid = os.getpid()
                my_pgid = os.getpgrp() if hasattr(os, 'getpgrp') else -1
                for p in list(target_set):
                    pgid = pgid_of.get(p)
                    if not pgid or pgid <= 1 or pgid == my_pgid:
                        continue
                    members = by_pgid.get(pgid, ())
                    if not members:
                        continue
                    if any(m == my_pid or (m not in self._initial_set and self._is_protected(m))
                           for m in members):
                        continue

                    def member_in_app(m: int) -> bool:
                        if m in target_set:
                            return True
                        if is_excluded(m):
                            return False
                        if ppid_of.get(m) in self._external_parents:
                            return False
                        return sid_of.get(m) in target_set

                    if all(member_in_app(m) for m in members):
                        self.owned_pgids.add(pgid)
            for pid in desc:
                add(pid)
            for pgid in self.owned_pgids:
                for pid in by_pgid.get(pgid, ()):
                    if ppid_of.get(pid) in self._external_parents:
                        continue
                    add(pid)

        if self.more:
            for pid in self.more():
                add(pid)

        return found

    def _kill_cgroup(self) -> None:
        if not self.cgroup:
            return
        # Double-check nothing protected, excluded, or ourselves is in the cgroup before cgroup.kill
        cg_pids = _cgroup_pids(self.cgroup)
        cgroup_cache: Dict[int, str] = {}
        _, _, ppid_of, _, _ = _scan_proc(self.src)
        if any(p == os.getpid() or self._is_excluded(p, cgroup_cache, ppid_of) for p in cg_pids):
            return
        kill_file = os.path.join('/sys/fs/cgroup', self.cgroup.lstrip('/'), 'cgroup.kill')
        try:
            fd = os.open(kill_file, os.O_WRONLY | getattr(os, 'O_CLOEXEC', 0))
            try:
                os.write(fd, b'1')
            finally:
                os.close(fd)
        except OSError:
            pass

    def start(self) -> str:
        if not self.src.can_signal():
            self.result = FAILED
            return self.result
        for pid in self.pids:
            self._open(pid, expected_start=self.starts.get(pid))
        for pid in self._discover(initial=True):
            self._open(pid)
        for pid in list(self.handles):
            self._send(pid, signal.SIGTERM)
        self.deadline = self.clock() + self.grace
        return self.poll()

    def alive(self) -> List[int]:
        return [p for p in self.handles if p not in self.denied and self._alive(p)]

    def _signal_new(self, sig: int) -> List[int]:
        added: List[int] = []
        for pid in self._discover(initial=False):
            if self._open(pid):
                self._send(pid, sig)
                if sig == signal.SIGKILL:
                    self._killed_pids.add(pid)
                added.append(pid)
        return added

    def poll(self) -> str:
        if self.result != RUNNING:
            return self.result
        self._signal_new(signal.SIGKILL if self.killed else signal.SIGTERM)
        living = self.alive()
        if living and not self.killed and self.clock() >= self.deadline:
            # still here after the grace period: force it, and anything it started meanwhile
            self.killed = True
            self._signal_new(signal.SIGKILL)
            self._kill_cgroup()
            for pid in list(dict.fromkeys(self.alive())):
                if self._is_excluded(pid):
                    continue
                self._send(pid, signal.SIGKILL)
                self._killed_pids.add(pid)
            living = [p for p in self.alive() if not self._is_excluded(p)]
            if living:
                return RUNNING           # SIGKILL takes a moment to land
        if living:
            if self.killed:
                for pid in living:
                    if pid not in self._killed_pids and not self._is_excluded(pid):
                        self._send(pid, signal.SIGKILL)
                        self._killed_pids.add(pid)
                if self.clock() >= self.deadline + 3:
                    self.result = PARTLY     # stuck in the kernel (state D); nothing more to do
                    self.close()
            return self.result
        # One last check in case a child was spawned right as the last parent exited
        if self._signal_new(signal.SIGKILL if self.killed else signal.SIGTERM):
            if self.alive():
                return RUNNING
        total = len(set(self.handles) | set(self.denied))
        if self.denied and len(self.denied) >= total > 0:
            self.result = FAILED
        elif self.denied:
            self.result = PARTLY
        else:
            self.result = FORCED if self.killed else ENDED
        self.close()
        return self.result

    def close(self) -> None:
        for kind, handle in self.handles.values():
            if kind == 'fd':
                try:
                    os.close(handle)
                except OSError:
                    pass
        self.handles = {pid: ('gone', None) for pid in self.handles}

    def __del__(self):
        try:
            self.close()
        except Exception:     # noqa: BLE001
            pass
