"""The way back when the Spark session does not start. No GTK: the greeter, the session script
and greenboot's health check all use this file.

Three things live here:

* Counting. spark-wl-session tells `spark-session-guard end STATUS SECONDS` how a session ended.
  A session that ends badly (a crash, not a logout) within SHORT seconds of starting is a failed
  start. Any other end clears the count. The sign-in screen shows the "Spark didn't start" panel
  when a user's count reaches THRESHOLD. Counts live in STATE_DIR, one file per user, written by
  that user; a file is believed only when its owner is the user in its name.
* Markers. The sign-in screen (and the text sign-in) write a file in RUN_DIR once they are up;
  the session script writes one in the user's runtime folder once the session has lived a while.
* The boot health check, for greenboot (required.d): a boot is good only when the sign-in screen
  came up or a session did. A boot where greetd had to fall back to the text sign-in is bad.
"""

import json
import os
import re
import sys
import time

STATE_DIR = '/var/lib/spark-session-guard'
RUN_DIR = '/run/spark-session'
USER_RUN = '/run/user'
FALLBACK_FLAG = '/etc/greetd/spark-fallback'
DM_LINK = '/etc/systemd/system/display-manager.service'

THRESHOLD = 2           # failed starts in a row before the panel shows
SHORT = 60              # seconds: a session that ended badly sooner than this did not start
NORMAL_END = (0, 129, 130, 143)   # clean exit, HUP, INT, TERM: a logout or a shutdown
LOG_LINES = 30
HEALTH_TIMEOUT = 90     # seconds greenboot waits for the sign-in screen

GREETER_UP = 'greeter-up'
TEXT_UP = 'text-up'
SESSION_UP = 'spark-session-up'


def env_path(name, default):
    return os.environ.get(name) or default


# --- which version of the system is running ---

def deployment_id(cmdline=None):
    """`default/<checksum>/0` from the ostree= kernel argument, or '' when there is none. It
    names the running version, so a count made on another version is not held against this one."""
    if cmdline is None:
        try:
            with open('/proc/cmdline') as handle:
                cmdline = handle.read()
        except OSError:
            return ''
    match = re.search(r'(?:^|\s)ostree=\S*?/boot\.\d+(?:\.\d+)?/(\S+)', cmdline)
    return match.group(1) if match else ''


# --- counting ---

def is_abnormal(status):
    """True when a session ended in a way a logout does not."""
    return int(status) not in NORMAL_END


def _state_path(state_dir, uid):
    return os.path.join(state_dir, f'{int(uid)}.json')


def _log_path(state_dir, uid):
    return os.path.join(state_dir, f'{int(uid)}.log')


def _owned_by(path, uid):
    try:
        return os.stat(path).st_uid == int(uid)
    except (OSError, ValueError):
        return False


def read_count(uid, state_dir=STATE_DIR, deployment=None):
    """The user's count of failed starts on this version (0 when none, or not believable)."""
    deployment = deployment_id() if deployment is None else deployment
    path = _state_path(state_dir, uid)
    if not _owned_by(path, uid):
        return 0
    try:
        with open(path) as handle:
            data = json.load(handle)
        fails = int(data.get('fails', 0))
    except (OSError, ValueError, TypeError, AttributeError):
        return 0
    if data.get('deployment', '') != deployment:
        return 0
    return max(fails, 0)


def _write(path, text):
    tmp = f'{path}.{os.getpid()}.tmp'
    try:
        with open(tmp, 'w') as handle:
            handle.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def clear(uid, state_dir=STATE_DIR):
    for path in (_state_path(state_dir, uid), _log_path(state_dir, uid)):
        if _owned_by(path, uid):
            try:
                os.unlink(path)
            except OSError:
                pass


def record_end(uid, status, seconds, state_dir=STATE_DIR, deployment=None, log_tail=''):
    """A session ended with exit STATUS after SECONDS. Returns the user's count of failed
    starts in a row afterwards. Never raises: a count is a help, not a reason to fail a logout."""
    deployment = deployment_id() if deployment is None else deployment
    try:
        status, seconds = int(status), float(seconds)
    except (TypeError, ValueError):
        return 0
    if not is_abnormal(status) or seconds >= SHORT:
        clear(uid, state_dir)
        return 0
    fails = read_count(uid, state_dir, deployment) + 1
    try:
        os.makedirs(state_dir, exist_ok=True)
        _write(_state_path(state_dir, uid), json.dumps(
            {'fails': fails, 'deployment': deployment, 'status': status,
             'seconds': round(seconds, 1), 'time': int(time.time())}))
        if log_tail:
            _write(_log_path(state_dir, uid), log_tail)
    except OSError:
        pass
    return fails


def tripped(state_dir=STATE_DIR, deployment=None, threshold=THRESHOLD):
    """Users whose sessions failed to start THRESHOLD times in a row on this version, as
    [(uid, count)], the worst first."""
    deployment = deployment_id() if deployment is None else deployment
    found = []
    try:
        names = os.listdir(state_dir)
    except OSError:
        return found
    for name in names:
        match = re.fullmatch(r'(\d+)\.json', name)
        if not match:
            continue
        uid = int(match.group(1))
        fails = read_count(uid, state_dir, deployment)
        if fails >= threshold:
            found.append((uid, fails))
    return sorted(found, key=lambda item: (-item[1], item[0]))


def read_log(uid, state_dir=STATE_DIR, lines=LOG_LINES):
    """The end of the failed session's log that record_end kept, or ''."""
    path = _log_path(state_dir, uid)
    if not _owned_by(path, uid):
        return ''
    return tail_of(path, lines)


# --- markers ---

def mark(name, run_dir=None):
    """Say that something is up: RUN_DIR/NAME. Returns True when the file was written."""
    run_dir = run_dir or env_path('SPARK_GUARD_RUN_DIR', RUN_DIR)
    try:
        os.makedirs(run_dir, exist_ok=True)
        _write(os.path.join(run_dir, name), f'{int(time.time())}\n')
        return True
    except OSError:
        return False


def mark_session_up(runtime_dir=None):
    runtime_dir = runtime_dir or os.environ.get('XDG_RUNTIME_DIR') or f'{USER_RUN}/{os.getuid()}'
    return mark(SESSION_UP, runtime_dir)


# --- the boot health check ---

def _read(path):
    try:
        with open(path) as handle:
            return handle.read().strip()
    except OSError:
        return None


def _uses_greetd(root):
    link = root + DM_LINK
    return os.path.islink(link) and os.path.basename(os.readlink(link)) == 'greetd.service'


def _session_marker(user_run):
    try:
        names = os.listdir(user_run)
    except OSError:
        return False
    for name in names:
        if name.isdigit() and _owned_by(os.path.join(user_run, name, SESSION_UP), name):
            return True
    return False


def health(root='', run_dir=None, user_run=None, deployment=None):
    """('ok' | 'fail' | 'wait', why). Looks once."""
    run_dir = run_dir or env_path('SPARK_GUARD_RUN_DIR', RUN_DIR)
    user_run = user_run or env_path('SPARK_GUARD_USER_RUN', USER_RUN)
    deployment = deployment_id() if deployment is None else deployment
    if not _uses_greetd(root):
        return 'ok', "greetd is not this PC's sign-in; nothing to check"
    flagged = _read(root + FALLBACK_FLAG)
    if flagged is not None and (flagged == deployment or not deployment):
        return 'fail', ('the Spark sign-in screen failed to start on this version '
                        'and greetd fell back to the text sign-in')
    if _session_marker(user_run):
        return 'ok', 'a Spark session is running'
    if os.path.exists(os.path.join(run_dir, GREETER_UP)):
        return 'ok', 'the sign-in screen is up'
    if os.path.exists(os.path.join(run_dir, TEXT_UP)):
        return 'ok', 'the text sign-in is up (chosen, not a fallback)'
    return 'wait', 'the sign-in screen is not up yet'


def wait_healthy(timeout=HEALTH_TIMEOUT, interval=0.5, check=health, sleep=time.sleep,
                 clock=time.monotonic, out=sys.stderr, **kwargs):
    """Wait for a good boot. Returns 0 (good) or 1 (bad). A good boot returns at once."""
    deadline = clock() + timeout
    while True:
        state, why = check(**kwargs)
        if state == 'ok':
            print(f'spark-session-guard: boot is good: {why}', file=out)
            return 0
        if state == 'fail':
            print(f'spark-session-guard: boot is bad: {why}', file=out)
            return 1
        if clock() >= deadline:
            print(f'spark-session-guard: boot is bad: {why} after {timeout:g} s', file=out)
            return 1
        sleep(interval)


# --- command line ---

USAGE = '''spark-session-guard end STATUS SECONDS [LOGFILE]   a session ended (spark-wl-session)
spark-session-guard up                                the session has lived long enough
spark-session-guard mark greeter-up|text-up           the sign-in screen is up
spark-session-guard health [SECONDS]                  greenboot: wait for a good boot
spark-session-guard status                            what the sign-in screen will show'''


def tail_of(path, lines=LOG_LINES):
    try:
        with open(path, errors='replace') as handle:
            return ''.join(handle.readlines()[-lines:])
    except OSError:
        return ''


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    state_dir = env_path('SPARK_GUARD_STATE_DIR', STATE_DIR)
    cmd = argv[0] if argv else ''
    if cmd == 'end' and len(argv) in (3, 4):
        log = tail_of(argv[3]) if len(argv) == 4 else ''
        record_end(os.getuid(), argv[1], argv[2], state_dir, log_tail=log)
        return 0
    if cmd == 'up' and len(argv) == 1:
        return 0 if mark_session_up() else 1
    if cmd == 'mark' and len(argv) == 2 and argv[1] in (GREETER_UP, TEXT_UP):
        return 0 if mark(argv[1]) else 1
    if cmd == 'health' and len(argv) in (1, 2):
        try:
            timeout = float(argv[1]) if len(argv) == 2 else HEALTH_TIMEOUT
        except ValueError:
            print(USAGE, file=sys.stderr)
            return 2
        return wait_healthy(timeout=timeout)
    if cmd == 'status' and len(argv) == 1:
        print(f'version: {deployment_id() or "unknown"}')
        trips = tripped(state_dir)
        print('failed starts in a row: ' + (', '.join(f'uid {u}: {n}' for u, n in trips) or 'none'))
        print('boot health: %s (%s)' % health())
        return 0
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main())
