"""The window's side of the socket: one request per line, replies matched by id, events to
handlers, and a closed socket fails what is waiting and says 'gone'."""

import json
import time
import unittest

import fakes  # noqa: F401  (sets up sys.path)
from gi.repository import Gio, GLib

from sparkinstall import client as C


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


if __name__ == "__main__":
    unittest.main()
