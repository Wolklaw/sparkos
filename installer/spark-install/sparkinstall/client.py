"""The window's side of the backend socket (server.py): one JSON request per line, replies matched
to their call by id, events handed to whoever listens for their kind.

Reads run on the GLib main loop. Writes are small (one line, at most 64 KB) and go straight out.
When the socket closes, every call still waiting fails, and a 'gone' event is raised once so the
window can go to its Failed page.
"""

import json
import sys
import time

from gi.repository import Gio, GLib

try:
    from . import strings
except ImportError:
    import strings

RETRY_MS = 1000
CALL_TIMEOUT_S = 960        # longer than the backend's 900 s task wait (anaconda.TASK_TIMEOUT_S); a dead backend is caught by "gone"


def _run(cb, *args) -> None:
    """Runs one callback. A bug in it is logged (type and message, never the payload) and skipped,
    so the rest of the reads and the other callbacks still happen."""
    try:
        cb(*args)
    except Exception as e:  # noqa: BLE001 - reading must go on whatever a callback does
        print(f"spark-install: a callback failed: {type(e).__name__}: {e}", file=sys.stderr)


class Client:
    def __init__(self, socket_path: str):
        self.socket_path = socket_path
        self._sink = None           # callable(bytes): where request lines go
        self._stream = None         # Gio.DataInputStream of the replies and events
        self._next_id = 1
        self._pending = {}          # id -> done(ok, result_or_message)
        self._timers = {}           # id -> GLib source id of the call's timeout
        self._handlers = {}         # event kind -> [callable(event dict)]
        self._closed = False

    # --- connecting ---------------------------------------------------------------------------

    def connect(self, done, timeout_s: float = 300) -> None:
        """Tries the socket until it answers or `timeout_s` has passed; done(ok) once."""
        deadline = time.monotonic() + timeout_s

        def attempt():
            client = Gio.SocketClient.new()
            address = Gio.UnixSocketAddress.new(self.socket_path)

            def connected(source, result):
                try:
                    conn = source.connect_finish(result)
                except GLib.Error:
                    conn = None
                if conn is not None:
                    self._attach(lambda data: conn.get_output_stream().write_all(data, None),
                                 conn.get_input_stream())
                    done(True)
                elif time.monotonic() < deadline:
                    GLib.timeout_add(RETRY_MS, lambda: attempt() or False)
                else:
                    done(False)
            client.connect_async(address, None, connected)
        attempt()

    def _attach(self, sink, stream) -> None:
        """Uses `sink` for requests and `stream` for replies. Tests pass a memory stream."""
        self._sink = sink
        self._closed = False
        if stream is not None:
            self._stream = Gio.DataInputStream.new(stream)
            self._read_next()

    def _read_next(self) -> None:
        self._stream.read_line_async(GLib.PRIORITY_DEFAULT, None, self._line_read)

    def _line_read(self, stream, result) -> None:
        try:
            line, _length = stream.read_line_finish(result)
        except GLib.Error:
            line = None
        if line is None:
            self.closed()
            return
        self.feed(line)
        if not self._closed:
            self._read_next()

    # --- requests -----------------------------------------------------------------------------

    def call(self, name: str, *args, done, timeout_s: float = CALL_TIMEOUT_S) -> None:
        """Sends one request. done(True, result) or done(False, message) comes back later: with
        the reply, or with the call_timeout sentence when no reply comes in `timeout_s`."""
        rid = self._next_id
        self._next_id += 1
        if self._sink is None or self._closed:
            GLib.idle_add(lambda: _run(done, False, strings.t("lost_backend")) or False)
            return
        self._pending[rid] = done
        self._timers[rid] = GLib.timeout_add(max(1, int(timeout_s * 1000)), self._timed_out, rid)
        line = json.dumps({"id": rid, "call": name, "args": list(args)}) + "\n"
        try:
            self._sink(line.encode("utf-8"))
        except GLib.Error:
            self._shut({"event": "gone", "message": strings.t("lost_backend")})

    def _timed_out(self, rid: int) -> bool:
        self._timers.pop(rid, None)
        done = self._pending.pop(rid, None)
        if done is not None:
            _run(done, False, strings.t("call_timeout"))
        return False

    def _forget_timer(self, rid: int) -> None:
        source = self._timers.pop(rid, None)
        if source is not None:
            GLib.source_remove(source)

    def on_event(self, kind: str, cb) -> None:
        self._handlers.setdefault(kind, []).append(cb)

    # --- incoming -----------------------------------------------------------------------------

    def feed(self, line: bytes) -> None:
        """Handles one line from the backend: a reply to a call, or an event."""
        try:
            if isinstance(line, str):
                line = line.encode("utf-8")
            msg = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return
        if not isinstance(msg, dict):
            return
        if msg.get("event") == "gone":
            self._shut(msg)
            return
        if "event" in msg:
            for cb in list(self._handlers.get(msg["event"], [])):
                _run(cb, msg)
            return
        rid = msg.get("id")
        if isinstance(rid, bool) or not isinstance(rid, int):
            return
        done = self._pending.pop(rid, None)
        if done is None:
            return
        self._forget_timer(rid)
        if msg.get("ok") is True:
            _run(done, True, msg.get("result"))
        else:
            _run(done, False, msg.get("error") or strings.t("install_failed"))

    def closed(self) -> None:
        """The socket closed without a word from the backend."""
        self._shut({"event": "gone", "message": strings.t("lost_backend")})

    def _shut(self, gone: dict) -> None:
        """Fails the calls still waiting and raises 'gone' once, however the socket ended."""
        if self._closed:
            return
        self._closed = True
        waiting, self._pending = self._pending, {}
        for rid in list(self._timers):
            self._forget_timer(rid)
        for done in waiting.values():
            _run(done, False, strings.t("lost_backend"))
        for cb in list(self._handlers.get("gone", [])):
            _run(cb, gone)
