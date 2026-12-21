"""The window's side of the socket: one request per line, replies matched by id, events to
handlers, and a closed socket fails what is waiting and says 'gone'."""

import contextlib
import io
import json
import os
import time
import unittest

import fakes  # noqa: F401  (sets up sys.path)
from gi.repository import Gio, GLib

from sparkinstall import client as C, strings


def pump(until=lambda: False, seconds=3.0):
    """Runs the main loop until `until()` holds or `seconds` pass; a stuck read fails, never hangs."""
    ctx = GLib.MainContext.default()
    deadline = time.monotonic() + seconds
    while not until() and time.monotonic() < deadline:
        ctx.iteration(False)


class Wire:
    def __init__(self):
        self.sent = []
        self.client = C.Client("/nonexistent/backend.sock")
        self.client._attach(self.sent.append, None)


class Requests(unittest.TestCase):
    def test_call_writes_one_json_line(self):
        w = Wire()
        w.client.call("set_timezone", "Europe/Paris", done=lambda ok, r: None)
        self.assertEqual(len(w.sent), 1)
        self.assertTrue(w.sent[0].endswith(b"\n"))
        self.assertEqual(json.loads(w.sent[0]), {"id": 1, "call": "set_timezone",
                                                 "args": ["Europe/Paris"]})

    def test_ids_go_up_and_replies_go_to_their_call(self):
        w = Wire()
        got = {}
        w.client.call("languages", done=lambda ok, r: got.setdefault("a", (ok, r)))
        w.client.call("locales", "fr", done=lambda ok, r: got.setdefault("b", (ok, r)))
        self.assertEqual(json.loads(w.sent[1])["id"], 2)
        w.client.feed(b'{"id": 2, "ok": true, "result": ["fr_FR"]}')
        w.client.feed(b'{"id": 1, "ok": false, "error": "Unknown call."}')
        self.assertEqual(got["a"], (False, "Unknown call."))
        self.assertEqual(got["b"], (True, ["fr_FR"]))

    def test_reply_for_unknown_id_is_ignored(self):
        w = Wire()
        w.client.feed(b'{"id": 99, "ok": true, "result": null}')   # no waiting call: no error


class Events(unittest.TestCase):
    def test_event_reaches_its_handler(self):
        w = Wire()
        seen = []
        w.client.on_event("progress", seen.append)
        w.client.feed(b'{"event": "progress", "step": 2, "steps": 5, "message": "Scanning"}')
        self.assertEqual(seen[0]["step"], 2)
        self.assertEqual(seen[0]["message"], "Scanning")

    def test_closed_socket_fails_waiting_calls_and_says_gone(self):
        w = Wire()
        got, gone = [], []
        w.client.call("install", done=lambda ok, r: got.append((ok, r)))
        w.client.on_event("gone", gone.append)
        w.client.closed()
        self.assertEqual(got[0][0], False)
        self.assertEqual(len(gone), 1)
        self.assertTrue(gone[0]["message"])

    def test_gone_is_said_once(self):
        w = Wire()
        gone = []
        w.client.on_event("gone", gone.append)
        w.client.feed(b'{"event": "gone", "message": "Anaconda went away."}')
        w.client.closed()
        self.assertEqual(len(gone), 1)


class Stream(unittest.TestCase):
    def test_lines_are_read_from_the_stream_on_the_main_loop(self):
        client = C.Client("/nonexistent/backend.sock")
        data = (b'{"event": "progress", "step": 1, "steps": 3, "message": "a"}\n'
                b'{"id": 1, "ok": true, "result": 7}\n')
        stream = Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(data))
        seen, got = [], []
        client.on_event("progress", seen.append)
        client._attach(lambda b: None, stream)
        client.call("required_size", done=lambda ok, r: got.append((ok, r)))
        pump(lambda: got and len(seen) == 1)
        self.assertEqual(seen[0]["step"], 1)
        self.assertEqual(got, [(True, 7)])


class Offline(unittest.TestCase):
    def test_call_without_a_connection_fails(self):
        got = []
        C.Client("/nonexistent/backend.sock").call("languages", done=lambda ok, r: got.append(ok))
        pump(lambda: got)
        self.assertEqual(got, [False])

    def test_connect_gives_up_at_the_deadline(self):
        got = []
        C.Client("/nonexistent/backend.sock").connect(got.append, timeout_s=0)
        pump(lambda: got)
        self.assertEqual(got, [False])


class Order(unittest.TestCase):
    def test_done_then_close_gives_the_reply_then_one_gone(self):
        w = Wire()
        got, gone = [], []
        w.client.on_event("gone", gone.append)
        w.client.call("install", done=lambda ok, r: got.append(ok))
        w.client.feed(b'{"id": 1, "ok": true, "result": null}')
        w.client.closed()
        self.assertEqual(got, [True])
        self.assertEqual(len(gone), 1)


class CallbacksThatRaise(unittest.TestCase):
    """A handler or a done callback that raises is logged and skipped; reading goes on."""

    def test_raising_handler_does_not_stop_the_replies(self):
        w = Wire()
        got = []

        def boom(_event):
            raise RuntimeError("handler bug")
        w.client.on_event("progress", boom)
        w.client.call("required_size", done=lambda ok, r: got.append((ok, r)))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            w.client.feed(b'{"event": "progress", "step": 1, "steps": 3, "message": "a"}')
            w.client.feed(b'{"id": 1, "ok": true, "result": 7}')
        self.assertEqual(got, [(True, 7)])
        self.assertIn("RuntimeError", err.getvalue())

    def test_raising_done_does_not_stop_later_replies(self):
        w = Wire()
        got = []

        def boom(ok, result):
            raise ValueError("done bug")
        w.client.call("languages", done=boom)
        w.client.call("locales", "fr", done=lambda ok, r: got.append((ok, r)))
        with contextlib.redirect_stderr(io.StringIO()):
            w.client.feed(b'{"id": 1, "ok": true, "result": []}')
            w.client.feed(b'{"id": 2, "ok": true, "result": ["fr_FR"]}')
        self.assertEqual(got, [(True, ["fr_FR"])])

    def test_raising_gone_handler_does_not_hide_the_others(self):
        w = Wire()
        waiting, gone = [], []
        def boom(ok, result):
            raise KeyError("x")
        w.client.call("install", done=boom)
        w.client.call("log_paths", done=lambda ok, r: waiting.append((ok, r)))
        def bad_handler(_event):
            raise ZeroDivisionError
        w.client.on_event("gone", bad_handler)
        w.client.on_event("gone", gone.append)
        with contextlib.redirect_stderr(io.StringIO()):
            w.client.closed()
        self.assertEqual(waiting, [(False, waiting[0][1])])
        self.assertEqual(len(gone), 1)


class CallTimeouts(unittest.TestCase):
    """Every call ends: with its reply, with the sentence for a timeout, or when the socket goes."""

    def test_a_call_with_no_reply_fails_at_its_timeout(self):
        w = Wire()
        got = []
        w.client.call("languages", done=lambda ok, r: got.append((ok, r)), timeout_s=0.05)
        pump(lambda: got, seconds=3.0)
        self.assertEqual(got, [(False, strings.t("call_timeout"))])

    def test_a_late_reply_after_the_timeout_is_ignored(self):
        w = Wire()
        got = []
        w.client.call("languages", done=lambda ok, r: got.append((ok, r)), timeout_s=0.01)
        pump(lambda: got, seconds=3.0)
        w.client.feed(b'{"id": 1, "ok": true, "result": []}')
        self.assertEqual(len(got), 1)

    def test_a_reply_in_time_cancels_the_timeout(self):
        w = Wire()
        got = []
        w.client.call("languages", done=lambda ok, r: got.append((ok, r)), timeout_s=0.05)
        w.client.feed(b'{"id": 1, "ok": true, "result": ["en"]}')
        pump(lambda: False, seconds=0.2)
        self.assertEqual(got, [(True, ["en"])])


if __name__ == "__main__":
    unittest.main()


class CallTimeoutOutlastsBackendTasks(unittest.TestCase):
    def test_window_waits_longer_than_a_backend_task(self):
        import re
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sparkinstall", "anaconda.py")).read()
        task = int(re.search(r"^TASK_TIMEOUT_S = (\d+)", src, re.M).group(1))
        from sparkinstall import client
        self.assertGreater(client.CALL_TIMEOUT_S, task)
