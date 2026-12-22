"""JSON-lines RPC between the installer window (unprivileged) and the Spark Install backend (root).

One request per line: {"id": n, "call": "<name>", "args": [...]}. Replies are
{"id": n, "ok": true, "result": ...} or {"id": n, "ok": false, "error": "..."}. Events have no id:
{"event": "progress", "step", "steps", "message"}, {"event": "done", "ok", "message"},
{"event": "gone", "message"}, and on connect {"event": "state", "phase": "idle" | "installing" |
"done" | "failed", "progress": {"step", "steps", "message"} or null}, so a window that reconnects
after a crash goes to the right page.

Every request is checked before it reaches Anaconda: the call must be on the list, the argument
count and types must match, and each value must pass its pattern. The socket accepts one client,
and only the owner's uid (SO_PEERCRED).
"""

import json
import os
import re
import socket
import stat
import struct
import sys
import time

from gi.repository import GLib

from sparkinstall import look
from sparkinstall.anaconda import AnacondaError

SOCKET_PATH = "/run/spark-install/backend.sock"
MAX_LINE = 64 * 1024
GRACE_S = 30
SEND_TIMEOUT_S = 10


def _text(pattern, max_len):
    rx = re.compile(pattern)

    def check(value):
        if not isinstance(value, str) or len(value) > max_len or not rx.fullmatch(value):
            raise ValueError
        return value
    return check


def _plain(max_len, min_len=1):
    def check(value):
        if not isinstance(value, str) or not min_len <= len(value) <= max_len:
            raise ValueError
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
            raise ValueError
        return value
    return check


def _secret(max_len, min_len=1):
    """A password: checked for type and length only, and never logged or echoed."""
    def check(value):
        if not isinstance(value, str) or not min_len <= len(value) <= max_len:
            raise ValueError
        return value
    return check


def _int(low, high):
    def check(value):
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError
        return value
    return check


def _list(item, min_len, max_len):
    def check(value):
        if not isinstance(value, list) or not min_len <= len(value) <= max_len:
            raise ValueError
        return [item(v) for v in value]
    return check


def _optional(item):
    def check(value):
        return None if value is None else item(value)
    return check


def _one_of(options):
    def check(value):
        if not isinstance(value, str) or value not in options:
            raise ValueError
        return value
    return check


def _bool(value):
    if not isinstance(value, bool):
        raise ValueError
    return value


def _user(value):
    if value == "root":
        raise ValueError
    return _text(r"[a-z_][a-z0-9_-]{0,31}", 32)(value)


LOCALE = _text(r"[a-z]{2,3}(_[A-Za-z]{2,3})?(@[a-z]+)?(\.UTF-8)?", 40)
LANG = _text(r"[a-z]{2,3}(_[A-Za-z]{2,3})?(@[a-z]+)?", 32)
LAYOUT = _text(r"[a-z0-9_+\-]{2,16}( \([A-Za-z0-9_+\-]{1,40}\))?", 64)
TIMEZONE = _text(r"[A-Za-z][A-Za-z0-9_+\-]{0,31}(/[A-Za-z0-9_+\-]{1,32}){0,2}", 80)
FULL_NAME = _plain(128)
PASSWORD = _secret(512)
DISK = _text(r"[a-z][a-z0-9_-]{0,31}", 32)
DEVICE = _text(r"[A-Za-z0-9_.\-]{1,128}", 128)
PLAN = _text(r"/org/fedoraproject/Anaconda/Modules/Storage/Partitioning/[0-9]{1,6}", 120)
PASSPHRASE = _plain(512, min_len=8)
MODE = _int(0, 3)
SIZE = _int(1, 2 ** 50)

CALLS = {
    "languages": (),
    "locales": (LANG,),
    "set_language": (LOCALE,),
    "keyboard_layouts": (),
    "set_layouts": (_list(LAYOUT, 1, 16),),
    "timezones": (),
    "set_timezone": (TIMEZONE,),
    "guess_username": (FULL_NAME,),
    "set_user": (FULL_NAME, _user, PASSWORD),
    "scan": (),
    "usable_disks": (),
    "devices": (),
    "format_data": (_list(DEVICE, 1, 256),),
    "select_disks": (_list(DISK, 0, 32),),   # empty clears the selection after the probe
    "new_plan": (MODE,),
    "is_shrinkable": (PLAN, DEVICE),
    "size_limits": (PLAN, DEVICE),
    "shrink": (PLAN, DEVICE, SIZE),
    "remove": (PLAN, DEVICE),
    "set_encryption": (PLAN, _optional(PASSPHRASE)),
    "apply": (PLAN,),
    "actions": (PLAN,),
    "free_space": (_list(DISK, 1, 32),),
    "required_size": (),
    "install": (),
    "log_paths": (),
    "set_look": (_one_of(look.THEMES), _bool),
    "quit": (),
}

CHANGES = {"set_language", "set_layouts", "set_timezone", "set_user", "scan", "select_disks",
           "new_plan", "shrink", "remove", "set_encryption", "apply", "set_look"}


def _error(rid, message):
    return {"id": rid, "ok": False, "error": message}


class Dispatcher:
    """Checks one request at a time and runs it. Never raises: every outcome is a reply."""

    def __init__(self, anaconda, on_quit, run_path=look.RUN_PATH):
        self.anaconda = anaconda
        self.installing = False
        self.phase = "idle"          # idle, installing, done or failed: what a new window is told
        self.progress = None         # the last progress event, as the window's state
        self.sink = None
        self._on_quit = on_quit
        self._install_started = False
        self._run_path = run_path

    def handle(self, line):
        state = {"id": None}
        try:
            return self._handle(line, state)
        except Exception as e:  # noqa: BLE001 - a reply is owed for every line, whatever it holds
            print(f"spark-install-backend: request failed: {type(e).__name__}", file=sys.stderr)
            return _error(state["id"], "The request could not be handled.")

    def _handle(self, line, state):
        try:
            req = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return _error(None, "The request is not valid JSON.")
        if not isinstance(req, dict):
            return _error(None, "The request is not an object.")
        rid = req.get("id")
        if isinstance(rid, bool) or not isinstance(rid, int) or not 0 <= rid < 2 ** 53:
            return _error(None, "The request has no valid id.")
        state["id"] = rid
        call = req.get("call")
        if not isinstance(call, str) or call not in CALLS:
            return _error(rid, "Unknown call.")
        args = req.get("args", [])
        spec = CALLS[call]
        if not isinstance(args, list) or len(args) != len(spec):
            return _error(rid, f"Wrong arguments for {call}.")
        try:
            values = [check(arg) for check, arg in zip(spec, args)]
        except ValueError:
            return _error(rid, f"Bad argument for {call}.")
        if call == "quit":
            if self.installing:
                return _error(rid, "The install is running; it cannot be stopped from here.")
            self._on_quit()
            return {"id": rid, "ok": True, "result": None}
        if call == "install":
            return self._install(rid)
        if self._install_started and call in CHANGES:
            return _error(rid, "The install has started; nothing can change now.")
        if call == "set_look":
            return self._set_look(rid, *values)
        # The journal shows which call ran and how long it took (names only: never the arguments,
        # which can hold a password).
        started = time.monotonic()
        print(f"spark-install-backend: call {call}", file=sys.stderr, flush=True)
        try:
            result = getattr(self.anaconda, call)(*values)
        except AnacondaError as e:
            print(f"spark-install-backend: call {call} refused after {time.monotonic() - started:.1f}s",
                  file=sys.stderr, flush=True)
            return _error(rid, str(e))
        except Exception as e:  # noqa: BLE001 - reply, never a traceback, to the window
            print(f"spark-install-backend: {call} failed: {type(e).__name__}", file=sys.stderr)
            return _error(rid, "Anaconda could not do that.")
        print(f"spark-install-backend: call {call} done in {time.monotonic() - started:.1f}s",
              file=sys.stderr, flush=True)
        return {"id": rid, "ok": True, "result": result}

    def _set_look(self, rid, theme, glitch):
        try:
            look.write_run(theme, glitch, run_path=self._run_path)
        except OSError:
            print("spark-install-backend: set_look could not write the run copy", file=sys.stderr)
            return _error(rid, "The look could not be saved.")
        return {"id": rid, "ok": True, "result": None}

    def _install(self, rid):
        if self._install_started:
            return _error(rid, "The install has already started.")
        self._install_started = True
        self.installing = True
        self.phase = "installing"    # before the call: an install that fails at once says so after
        try:
            self.anaconda.install(self._progress, self._done)
        except AnacondaError as e:
            self._install_started = False
            self.installing = False
            self.phase = "idle"
            return _error(rid, str(e))
        except Exception as e:  # noqa: BLE001
            self._install_started = False
            self.installing = False
            self.phase = "idle"
            print(f"spark-install-backend: install failed: {type(e).__name__}", file=sys.stderr)
            return _error(rid, "The install could not start.")
        return {"id": rid, "ok": True, "result": None}

    def _progress(self, step, steps, message):
        self.progress = {"step": step, "steps": steps, "message": message}
        self._emit({"event": "progress", "step": step, "steps": steps, "message": message})

    def _done(self, ok, message):
        self.installing = False
        self.phase = "done" if ok else "failed"
        self._emit({"event": "done", "ok": ok, "message": message})

    def state_event(self):
        """What a window that connects is told first: the backend's state, with the last progress."""
        return {"event": "state", "phase": self.phase, "progress": self.progress}

    def gone(self):
        """Anaconda's bus closed: tell the window, then stop."""
        self.installing = False
        self._emit({"event": "gone", "message": "The installer lost its connection to Anaconda."})
        self._on_quit()

    def _emit(self, event):
        if self.sink is not None:
            self.sink(event)


class Session:
    """One connected window: reads request lines, writes replies and events."""

    def __init__(self, sock, dispatcher, on_closed=None):
        self._sock = sock
        self._d = dispatcher
        self._on_closed = on_closed
        self._buf = b""
        self._watch = None
        self._closed = False
        sock.settimeout(SEND_TIMEOUT_S)
        dispatcher.sink = self.send
        self.send(dispatcher.state_event())
        self._watch = GLib.io_add_watch(sock.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR,
                                          self._readable)

    def _readable(self, _fd, _cond):
        try:
            data = self._sock.recv(65536)
        except BlockingIOError:
            return True
        except OSError:
            data = b""
        if not data:
            self._watch = None
            self._finish()
            return False
        self._buf += data
        while b"\n" in self._buf:
            line, self._buf = self._buf.split(b"\n", 1)
            if len(line) > MAX_LINE:
                self.send(_error(None, "The request is too long."))
                self._watch = None
                self._finish()
                return False
            if line.strip():
                try:
                    reply = self._d.handle(line)
                except Exception:  # noqa: BLE001 - the window is owed a reply for every line
                    reply = _error(None, "The request could not be handled.")
                self.send(reply)
        if len(self._buf) > MAX_LINE:
            self.send(_error(None, "The request is too long."))
            self._watch = None
            self._finish()
            return False
        return True

    def send(self, obj):
        if self._closed:
            return
        try:
            self._sock.sendall((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
        except OSError:
            self.close()

    def close(self):
        if self._watch is not None:
            GLib.source_remove(self._watch)
            self._watch = None
        self._finish()

    def _finish(self):
        if self._closed:
            return
        self._closed = True
        if self._d.sink == self.send:
            self._d.sink = None
        self._sock.close()
        if self._on_closed:
            self._on_closed()


def _peer_uid(conn):
    cred = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    _pid, uid, _gid = struct.unpack("3i", cred)
    return uid


class Listener:
    """Owns the socket. Quits when the window has been gone for GRACE_S and no install runs."""

    def __init__(self, socket_path, anaconda, owner_uid, grace_s=GRACE_S):
        self.loop = GLib.MainLoop()
        self.dispatcher = Dispatcher(anaconda, on_quit=self.loop.quit)
        anaconda.on_gone = self.dispatcher.gone
        self._path = socket_path
        self._owner = owner_uid
        self._grace_s = grace_s
        self._session = None
        self._grace_id = None
        self._sock = self._bind()
        self._accept_watch = GLib.io_add_watch(self._sock.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN, self._accept)
        self._arm_grace()

    def _bind(self):
        directory = os.path.dirname(self._path)
        os.makedirs(directory, mode=0o755, exist_ok=True)
        st = os.lstat(directory)
        if not stat.S_ISDIR(st.st_mode) or st.st_mode & 0o022 or st.st_uid not in (0, os.geteuid()):
            raise RuntimeError(f"{directory} is not a private directory")
        if os.path.lexists(self._path):
            os.unlink(self._path)
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        old_umask = os.umask(0o177)
        try:
            sock.bind(self._path)
        finally:
            os.umask(old_umask)
        os.chmod(self._path, 0o600)
        if os.geteuid() == 0:
            # The backend runs as root; elsewhere the socket stays with its own user (mode 0600).
            os.chown(self._path, self._owner, -1)
        sock.listen(1)
        return sock

    def _accept(self, _fd, _cond):
        try:
            conn, _ = self._sock.accept()
        except OSError:
            return True
        if self._session is not None or _peer_uid(conn) != self._owner:
            conn.close()
            return True
        self._cancel_grace()
        self._session = Session(conn, self.dispatcher, on_closed=self._session_closed)
        return True

    def _session_closed(self):
        self._session = None
        self._arm_grace()

    def _arm_grace(self):
        self._cancel_grace()
        self._grace_id = GLib.timeout_add_seconds(self._grace_s, self._grace_expired)

    def _cancel_grace(self):
        if self._grace_id is not None:
            GLib.source_remove(self._grace_id)
            self._grace_id = None

    def _grace_expired(self):
        self._grace_id = None
        if self._session is not None:
            return False
        if self.dispatcher.installing:
            self._grace_id = GLib.timeout_add_seconds(self._grace_s, self._grace_expired)
            return False
        self.loop.quit()
        return False

    def run(self):
        self.loop.run()

    def close(self):
        self._cancel_grace()
        if self._session is not None:
            self._session.close()
        GLib.source_remove(self._accept_watch)
        self._sock.close()
        if os.path.lexists(self._path):
            os.unlink(self._path)


def serve(socket_path, anaconda, owner_uid):
    """Serve the window until it asks to quit, or it has been gone long enough."""
    listener = Listener(socket_path, anaconda, owner_uid)
    try:
        listener.run()
    finally:
        listener.close()
