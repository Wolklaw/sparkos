"""Starting games, and the play sessions Spark Games records.

Every game starts through the program that owns it:

  Steam    steam steam://rungameid/<appid>
           flatpak run com.valvesoftware.Steam steam://rungameid/<appid>
  Heroic   xdg-open heroic://launch/<runner>/<appName>      (runner: legendary, gog, nile)
  Lutris   lutris lutris:rungameid/<id>
           flatpak run net.lutris.Lutris lutris:rungameid/<id>
  itch     ~/.itch/itch-setup --appname itch --run-game <game id>   (no prompt)
           xdg-open itch://install?game_id=<game id>&launch         (the app asks first)
  Bottles  bottles-cli run -b <bottle> -p <program>
           flatpak run --command=bottles-cli com.usebottles.bottles run -b <bottle> -p <program>
  Minecraft  the launcher Spark Games added, else minecraft-launcher,
             or flatpak run com.mojang.Minecraft
  Prism    prismlauncher --launch <instance>
           flatpak run org.prismlauncher.PrismLauncher --launch <instance>
  Own      the program itself; a Windows .exe through umu-run (Proton), with MangoHud and
           GameMode when the game's options ask for them

The window doesn't wait for the game. A small helper process (spark-games --track) starts it
and records the session in ~/.local/share/spark-games/playtime.json: for your own games it
waits for the program to exit; for launcher games it looks every 10 s for a process running
from the game's folder, and stops when that is gone. It reads /proc only; nothing is injected.
"""

import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import quote

from . import (BOTTLES_FLATPAK, LUTRIS_FLATPAK, MINECRAFT_FLATPAK, PRISM_FLATPAK,
               STEAM_FLATPAK)
from .core import Game, data_dir, home, log, read_json, setup_logging, state_dir, write_json

try:
    import fcntl
except ImportError:                       # Windows dev runs only
    fcntl = None  # type: ignore[assignment]

ENTRY = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'spark_games.py')
MIN_SESSION = 30          # seconds; shorter runs (a crash at start) aren't counted
POLL = 10.0               # seconds between looks at /proc while a launcher game runs
APPEAR = 600.0            # how long to wait for a launcher game to show up (Steam may update it)
STEAM_RETRY_WAIT = 45.0   # seconds without Steam log activity before resending
STEAM_MAX_RETRIES = 2     # resend at most twice (3 attempts total)


class LaunchError(Exception):
    """code is a key in strings.py; detail is shown after it."""

    def __init__(self, code: str, detail: str = ''):
        super().__init__(code)
        self.code, self.detail = code, detail


@dataclass
class Plan:
    argv: List[str]
    env: Dict[str, str] = field(default_factory=dict)
    cwd: str = ''
    wait: bool = False            # the game is this process: wait for it to exit
    watch_dir: str = ''           # a launcher starts it: look for processes in this folder
    pre: List[Dict[str, Any]] = field(default_factory=list)    # {argv, env}: run before (cloud saves)
    post: List[Dict[str, Any]] = field(default_factory=list)   # ... and after the game ends
    session: Dict[str, Any] = field(default_factory=dict)      # an added launcher: screens.keep
    steam: Dict[str, Any] = field(default_factory=dict)        # installed Steam game: retry watch


def steam_paste_line(mangohud: bool, gamemode: bool) -> str:
    """What to paste into Steam's launch options for these settings."""
    parts = (['MANGOHUD=1'] if mangohud else []) + (['gamemoderun'] if gamemode else [])
    return ' '.join(parts + ['%command%'])


def plan(game: Game, options: Optional[Dict[str, Any]] = None,
         which: Callable[[str], Optional[str]] = None) -> Plan:
    """The command that starts this game. Raises LaunchError when something needed is missing."""
    from .core import which as real_which
    which = which or real_which
    options = options or {}
    info = game.launch or {}
    flatpak_cmd = ['flatpak', 'run']

    if game.source == 'steam':
        # owned but not installed: Steam's install dialog (it starts the game after)
        verb = 'rungameid' if game.installed else 'install'
        appid = str(info.get('appid') or game.store_id or '')
        url = f'steam://{verb}/{appid}'
        if info.get('flatpak'):
            if not which('flatpak'):
                raise LaunchError('missing_program', 'flatpak')
            argv = flatpak_cmd + [STEAM_FLATPAK, url]
        elif which('steam'):
            argv = ['steam', url]
        elif which('xdg-open'):
            argv = ['xdg-open', url]
        else:
            raise LaunchError('missing_program', 'steam')
        steam_info = {'appid': appid, 'flatpak': bool(info.get('flatpak'))} if (game.installed and appid) else {}
        return Plan(argv, watch_dir=game.install_dir, steam=steam_info)

    if game.launcher == 'spark':          # Epic, GOG, Amazon and added launchers (stores.py)
        from . import stores
        return stores.plan(game, options, which)

    if game.launcher == 'epicapp':
        from . import egl
        program = egl.program(which)
        if not program:
            raise LaunchError('missing_program', 'Epic Games Launcher')
        return Plan([program, str(info['egl'])], watch_dir=game.install_dir)

    if game.launcher == 'heroic':
        if not which('xdg-open'):
            raise LaunchError('missing_program', 'xdg-open')
        url = f'heroic://launch/{info.get("runner", "legendary")}/{quote(str(info.get("app", "")), safe="")}'
        return Plan(['xdg-open', url], watch_dir=game.install_dir)

    if game.source == 'lutris':
        url = f'lutris:rungameid/{info.get("id")}'
        if info.get('flatpak'):
            if not which('flatpak'):
                raise LaunchError('missing_program', 'flatpak')
            argv = flatpak_cmd + [LUTRIS_FLATPAK, url]
        elif which('lutris'):
            argv = ['lutris', url]
        elif which('xdg-open'):
            argv = ['xdg-open', url]
        else:
            raise LaunchError('missing_program', 'lutris')
        return Plan(argv, watch_dir=game.install_dir)

    if game.source == 'itch':
        setup = str(info.get('setup') or '')
        if setup and os.access(setup, os.X_OK):
            return Plan([setup, '--appname', 'itch', '--run-game', str(info.get('game_id'))],
                        watch_dir=game.install_dir)
        if not which('xdg-open'):
            raise LaunchError('missing_program', 'xdg-open')
        url = f'itch://install?game_id={quote(str(info.get("game_id", "")), safe="")}&launch'
        return Plan(['xdg-open', url], watch_dir=game.install_dir)

    if game.source == 'bottles':
        run = ['run', '-b', str(info.get('bottle', '')), '-p', str(info.get('program', ''))]
        if info.get('flatpak'):
            if not which('flatpak'):
                raise LaunchError('missing_program', 'flatpak')
            argv = flatpak_cmd + ['--command=bottles-cli', BOTTLES_FLATPAK] + run
        elif which('bottles-cli'):
            argv = ['bottles-cli'] + run
        else:
            raise LaunchError('missing_program', 'bottles-cli')
        return Plan(argv, watch_dir=game.install_dir)

    if game.source in ('minecraft', 'prism'):
        flatpak_id, command = (MINECRAFT_FLATPAK, 'minecraft-launcher')             if game.source == 'minecraft' else (PRISM_FLATPAK, 'prismlauncher')
        args = [] if game.source == 'minecraft' else ['--launch', str(info.get('instance', ''))]
        binary = str(info.get('binary') or '')
        if info.get('flatpak'):
            if not which('flatpak'):
                raise LaunchError('missing_program', 'flatpak')
            argv = flatpak_cmd + [flatpak_id] + args
        elif binary and os.path.isfile(binary):
            argv = [binary]
        elif which(command):
            argv = [command] + args
        else:
            raise LaunchError('missing_program', command)
        return Plan(argv, watch_dir=game.install_dir)

    if game.source == 'own':
        exe = str(info.get('exe') or '')
        if not os.path.isfile(exe):
            raise LaunchError('missing_file', exe)
        args = [str(a) for a in info.get('args') or []]
        env: Dict[str, str] = {}
        if options.get('mangohud'):
            env['MANGOHUD'] = '1'
        prefix = ['gamemoderun'] if options.get('gamemode') and which('gamemoderun') else []
        if info.get('windows'):
            if not which('umu-run'):
                raise LaunchError('no_umu')
            env['WINEPREFIX'] = os.path.join(data_dir(), 'prefixes', str(info.get('id', 'default')))
            env.setdefault('GAMEID', 'umu-default')
            argv = prefix + ['umu-run', exe] + args
        else:
            if not os.access(exe, os.X_OK):
                raise LaunchError('not_executable', exe)
            argv = prefix + [exe] + args
        return Plan(argv, env=env, cwd=os.path.dirname(exe), wait=True)

    raise LaunchError('unknown_source', game.source)


def start(game: Game, options: Optional[Dict[str, Any]] = None,
          plan_: Optional[Plan] = None) -> None:
    """Start the game through the helper process, which records the session. plan_ is a plan
    already made (store games make theirs in a thread, since it can ask the network)."""
    p = plan_ or plan(game, options)
    if not game.installed:
        # an install dialog, not a game: start it, but don't record a session
        log.info("installing %s", game.key)
        try:
            subprocess.Popen(p.argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as exc:
            raise LaunchError('start_failed', str(exc)) from exc
        return
    if p.env.get('WINEPREFIX'):
        os.makedirs(p.env['WINEPREFIX'], exist_ok=True)
    spec = {'key': game.key, 'title': game.title, 'argv': p.argv, 'env': p.env, 'cwd': p.cwd,
            'wait': p.wait, 'watch_dir': p.watch_dir, 'pre': p.pre, 'post': p.post,
            'session': p.session, 'steam': p.steam}
    # Store games carry a sign-in token in their arguments: log the program only.
    log.info("starting %s: %s", game.key, os.path.basename(p.argv[0]) if p.argv else '')
    try:
        subprocess.Popen([sys.executable, ENTRY, '--track', json.dumps(spec)],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as exc:
        raise LaunchError('start_failed', str(exc)) from exc


# ─── Watching a game (the --track helper) ─────────────────────

def _is_track_helper(cmdline: bytes) -> bool:
    """True for a spark-games --track helper process (its JSON arg holds watch_dir)."""
    args = cmdline.split(b'\0')
    try:
        idx = args.index(b'--track')
    except ValueError:
        return False
    return any(
        os.path.basename(a) in (b'spark_games.py', b'spark-games') or b'sparkgames' in a
        for a in args[:idx]
    )


def _matches_folder(cmdline: bytes, needle: bytes) -> bool:
    return needle in cmdline and not _is_track_helper(cmdline)


def _find_running(folder: str, proc: str, skip: Optional[set]) -> Optional[str]:
    """The pid (as text) of a process whose command line points into this folder."""
    if not folder or not os.path.isdir(proc):
        return None
    needle = os.path.normpath(folder).encode('utf-8', 'surrogateescape')
    skip = skip or set()
    try:
        pids = [p for p in os.listdir(proc) if p.isdigit() and p not in skip]
    except OSError:
        return None
    for pid in pids:
        try:
            with open(os.path.join(proc, pid, 'cmdline'), 'rb') as f:
                if _matches_folder(f.read(), needle):
                    return pid
        except OSError:
            continue
    return None


def running_from(folder: str, proc: str = '/proc', skip: Optional[set] = None) -> bool:
    """Whether any process's command line points into this folder."""
    return _find_running(folder, proc, skip) is not None


class RunningFrom:
    """running_from for a look every few seconds. The process found last time is checked on its
    own (its command line still points into the folder, which also rules out a new process that
    got its pid); the whole table is read only when it has gone, since another process of the
    game may have taken over."""

    def __init__(self, folder: str, proc: str = '/proc', skip: Optional[set] = None):
        self.folder, self.proc, self.skip = folder, proc, skip
        self.pid: Optional[str] = None

    def __call__(self) -> bool:
        if self.pid is not None:
            needle = os.path.normpath(self.folder).encode('utf-8', 'surrogateescape')
            try:
                with open(os.path.join(self.proc, self.pid, 'cmdline'), 'rb') as f:
                    if _matches_folder(f.read(), needle):
                        return True
            except OSError:
                pass
        self.pid = _find_running(self.folder, self.proc, self.skip)
        return self.pid is not None


# ─── Steam launch retry and helper-to-app notice ─────────────

def steam_running(proc: str = '/proc', skip: Optional[set] = None) -> bool:
    """Whether Steam itself is already running (native or Flatpak)."""
    if not os.path.isdir(proc):
        return False
    skip = skip or set()
    try:
        pids = [p for p in os.listdir(proc) if p.isdigit() and p not in skip]
    except OSError:
        return False
    for pid in pids:
        try:
            with open(os.path.join(proc, pid, 'cmdline'), 'rb') as f:
                cmdline = f.read()
        except OSError:
            continue
        if not cmdline or _is_track_helper(cmdline):
            continue
        arg0 = cmdline.split(b'\0', 1)[0]
        if os.path.basename(arg0) in (b'steam', b'steamwebhelper'):
            return True
    return False


def steam_console_log(flatpak: bool, home_dir: Optional[str] = None) -> Optional[str]:
    """Path to Steam's logs/console_log.txt, or None if not found."""
    base = home() if home_dir is None else home_dir
    if flatpak:
        candidates = (
            os.path.join(base, '.var', 'app', STEAM_FLATPAK, '.local', 'share', 'Steam'),
            os.path.join(base, '.var', 'app', STEAM_FLATPAK, 'data', 'Steam'),
        )
    else:
        candidates = (
            os.path.join(base, '.local', 'share', 'Steam'),
            os.path.join(base, '.steam', 'steam'),
            os.path.join(base, '.steam', 'root'),
        )
    for root in candidates:
        path = os.path.join(root, 'logs', 'console_log.txt')
        if os.path.isfile(path):
            return path
    return None


def steam_log_seen(path: str, offset: int, appid: str) -> bool:
    """Whether Steam's console_log.txt shows a launch action for appid after byte offset."""
    if not path or not appid:
        return False
    try:
        size = os.path.getsize(path)
        start = 0 if size < offset else offset
        with open(path, 'rb') as f:
            f.seek(start)
            text = f.read().decode('utf-8', 'replace')
    except OSError:
        return False
    action = f'GameAction [AppID {appid},'
    url_re = re.compile(rf'(?<!\d){re.escape(appid)}(?!\d)')
    for line in text.splitlines():
        if action in line:
            return True
        if 'ExecuteSteamURL' in line and url_re.search(line):
            return True
    return False


def notice_path() -> str:
    return os.path.join(state_dir(), 'launch-notice.json')


def write_notice(key: str, text: str, now: Optional[float] = None) -> None:
    """Leave a message for the Spark Games window to show, if it is still open."""
    write_json(notice_path(), {
        'key': key, 'text': text, 'at': int(time.time() if now is None else now),
    })


def consume_notice(max_age: float = 300.0, now: Optional[float] = None) -> Optional[str]:
    """Read and remove a pending notice from a --track helper, if any and not stale."""
    path = notice_path()
    data = read_json(path, None)
    if data is None:
        return None
    try:
        os.remove(path)
    except OSError:
        pass
    if not isinstance(data, dict):
        return None
    text = str(data.get('text') or '').strip()
    if not text:
        return None
    at = data.get('at')
    cur = time.time() if now is None else now
    if isinstance(at, (int, float)) and cur - at > max_age:
        return None
    return text


def notify_user(text: str, key: str = '') -> None:
    """Surface a message from the --track helper: write the notice file for the open window
    and send a desktop notification in case the window was minimized or closed."""
    write_notice(key, text)
    try:
        subprocess.Popen(['notify-send', '-a', 'Spark Games', '-i', 'spark-games',
                          'Spark Games', text], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def _hooks(hooks: Optional[List[Dict[str, Any]]], base_env: Dict[str, str],
           timeout: float = 300.0) -> None:
    """Run the before/after commands (cloud save sync). A failure never stops the game, and
    the arguments are never logged."""
    for hook in hooks or []:
        env = dict(base_env)
        env.update(hook.get('env') or {})
        try:
            done = subprocess.run(hook['argv'], env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  timeout=timeout)
            log.info("hook %s: exit %d", os.path.basename(hook['argv'][0]), done.returncode)
        except (OSError, subprocess.TimeoutExpired, KeyError, IndexError):
            log.warning("a before/after command failed")


def track(spec: Dict[str, Any], proc: str = '/proc', poll: float = POLL, appear: float = APPEAR,
          clock: Callable[[], float] = time.time,
          sleep: Callable[[float], None] = time.sleep,
          steam_log: Optional[str] = None,
          steam_wait: float = STEAM_RETRY_WAIT,
          steam_retries: int = STEAM_MAX_RETRIES,
          tell: Optional[Callable[[str], None]] = None) -> Optional[Dict[str, Any]]:
    """Start the game, wait for it to end, and record the session. Returns the session."""
    env = dict(os.environ)
    env.update(spec.get('env') or {})
    _hooks(spec.get('pre'), env)
    steam_info = spec.get('steam') if isinstance(spec.get('steam'), dict) else {}
    appid = str(steam_info.get('appid') or '')
    steam_watch = False
    log_path = ''
    log_offset = 0
    if appid and not spec.get('wait') and not spec.get('session') and spec.get('watch_dir'):
        if steam_running(proc, skip={str(os.getpid())}):
            found_log = (steam_console_log(bool(steam_info.get('flatpak')))
                         if steam_log is None else steam_log)
            if found_log:
                try:
                    log_offset = os.path.getsize(found_log)
                    log_path = found_log
                    steam_watch = True
                except OSError:
                    pass
    start_time = clock()
    try:
        child = subprocess.Popen(spec['argv'], env=env, cwd=spec.get('cwd') or None,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
    except OSError as exc:
        log.warning("could not start %s: %s", spec.get('key'), exc)
        return None
    if spec.get('session'):
        # an added launcher (Battle.net, EA...): no session to record, but its Wine session is
        # restarted when the screens change (screens.py)
        from . import screens

        def again() -> subprocess.Popen:
            return subprocess.Popen(spec['argv'], env=env, cwd=spec.get('cwd') or None,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
        screens.keep(child, again, spec['session'])
        return None
    if spec.get('wait'):
        child.wait()
        end = clock()
    else:
        folder = spec.get('watch_dir') or ''
        if not folder:
            return None                          # nothing to watch (Battle.net and the other
                                                 # added launchers): don't scan /proc for 10 min
        skip = {str(os.getpid()), str(child.pid)}
        children = [child]
        attempt = 1
        sent_at = start_time
        seen_at = None
        running = RunningFrom(folder, proc, skip)
        while seen_at is None and clock() - start_time < appear:
            sleep(poll)
            for c in children:
                c.poll()                         # reap launcher commands when they return
            if running():
                seen_at = clock()
                break
            if steam_watch:
                if steam_log_seen(log_path, log_offset, appid):
                    steam_watch = False
                elif clock() - sent_at >= steam_wait:
                    ts = time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(clock()))
                    log.warning("steam launch miss: time=%s appid=%s attempt=%d/%d",
                                ts, appid, attempt, steam_retries + 1)
                    if attempt <= steam_retries:
                        try:
                            again_child = subprocess.Popen(
                                spec['argv'], env=env, cwd=spec.get('cwd') or None,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
                            skip.add(str(again_child.pid))
                            children.append(again_child)
                        except OSError as exc:
                            log.warning("could not resend %s: %s", spec.get('key'), exc)
                        attempt += 1
                        sent_at = clock()
                    else:
                        steam_watch = False
                        from .strings import tr
                        msg = tr('steam_no_response')
                        if tell is not None:
                            tell(msg)
                        else:
                            notify_user(msg, str(spec.get('key') or ''))
        if seen_at is None:
            return None                          # never started, or nothing to watch
        start_time = seen_at                     # loading and updates don't count
        end = seen_at
        misses = 0
        while misses < 2:                         # two empty looks in a row: it has ended
            sleep(poll)
            for c in children:
                c.poll()
            if running():
                end, misses = clock(), 0
            else:
                misses += 1
    _hooks(spec.get('post'), env)
    if end - start_time < MIN_SESSION:
        return None
    return record(spec['key'], spec.get('title', ''), int(start_time), int(end))


def track_main(raw: str) -> int:
    """`spark-games --track <json>`: what the helper process runs. It lives here so the helper
    does not load the window code (spark_games.py calls this before importing the app)."""
    try:
        spec = json.loads(raw)
    except ValueError:
        return 2
    setup_logging()
    track(spec)
    return 0


# ─── Play sessions ────────────────────────────────────────────

def playtime_path() -> str:
    return os.path.join(data_dir(), 'playtime.json')


def load_sessions() -> List[Dict[str, Any]]:
    data = read_json(playtime_path(), {})
    items = data.get('sessions') if isinstance(data, dict) else None
    return [s for s in items if isinstance(s, dict)] if isinstance(items, list) else []


def record(key: str, title: str, start_time: int, end: int) -> Dict[str, Any]:
    """Append one session. A lock file keeps two helpers from writing at once."""
    session = {'game': key, 'title': title, 'start': start_time, 'end': end}
    lock_path = playtime_path() + '.lock'
    lock = None
    try:
        lock = open(lock_path, 'w')
        if fcntl:
            fcntl.flock(lock, fcntl.LOCK_EX)
    except OSError:
        lock = None
    try:
        sessions = load_sessions()
        sessions.append(session)
        write_json(playtime_path(), {'sessions': sessions})
    finally:
        if lock:
            lock.close()
    log.info("recorded %s: %d min", key, (end - start_time) // 60)
    return session


def totals(sessions: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Dict[str, int]]:
    """game key -> {minutes, last} from the recorded sessions."""
    out: Dict[str, Dict[str, int]] = {}
    for s in load_sessions() if sessions is None else sessions:
        try:
            start_time, end = int(s['start']), int(s['end'])
        except (KeyError, TypeError, ValueError):
            continue
        t = out.setdefault(str(s.get('game')), {'minutes': 0, 'last': 0})
        t['minutes'] += max(0, end - start_time) // 60
        t['last'] = max(t['last'], end)
    return out
