import contextlib
import io
import json
import os
import shutil
import socket
import stat
import tempfile
import time
import unittest

import fakes  # noqa: F401  (sets up sys.path)
from gi.repository import GLib

from sparkinstall import server

PLAN = "/org/fedoraproject/Anaconda/Modules/Storage/Partitioning/1"
PASSWORD = "correct horse battery"


class StubAnaconda:
    def __init__(self):
        self.calls = []
        self.install_steps = [(1, 49, "Installation du système")]
        self.hold = False
        self.on_done = None
        self.install_error = None

    def usable_disks(self):
        self.calls.append(("usable_disks",))
        return ["sda", "sdb"]

    def shrink(self, plan, dev, size):
        self.calls.append(("shrink", plan, dev, size))

    def set_user(self, full_name, user, password):
        self.calls.append(("set_user", full_name, user, password))

    def set_encryption(self, plan, passphrase):
        self.calls.append(("set_encryption", plan, passphrase))

    def select_disks(self, disks):
        self.calls.append(("select_disks", disks))

    def install(self, on_progress, on_done):
        self.calls.append(("install",))
        if self.install_error is not None:
            raise self.install_error
        if self.hold:
            self.on_done = on_done
            return
        for step, steps, message in self.install_steps:
            on_progress(step, steps, message)
        on_done(True, "")


def pump(predicate, timeout=5.0):
    ctx = GLib.MainContext.default()
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("timed out waiting on the main loop")
        ctx.iteration(False)
        time.sleep(0.001)


def read_lines(sock, count, timeout=5.0):
    """Read `count` newline-terminated JSON lines from a non-blocking socket, pumping the loop."""
    sock.setblocking(False)
    buf, lines = b"", []

    def ready():
        nonlocal buf
        try:
            data = sock.recv(65536)
        except BlockingIOError:
            return len(lines) >= count
        if not data:
            return True
        buf += data
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            lines.append(json.loads(line))
        return len(lines) >= count

    pump(ready, timeout)
    return lines


def request(call, args=None, rid=1):
    return json.dumps({"id": rid, "call": call, "args": args or []}).encode() + b"\n"


class DispatcherTest(unittest.TestCase):
    def setUp(self):
        self.stub = StubAnaconda()
        self.quits = []
        self.disp = server.Dispatcher(self.stub, on_quit=lambda: self.quits.append(True))

    def test_unknown_call_is_refused(self):
        reply = self.disp.handle(request("format_everything"))
        self.assertEqual(reply["id"], 1)
        self.assertFalse(reply["ok"])
        self.assertEqual(self.stub.calls, [])

    def test_bad_requests_never_reach_anaconda(self):
        bad = [
            b"not json\n",
            b"[1, 2]\n",
            json.dumps({"id": True, "call": "usable_disks", "args": []}).encode(),
            json.dumps({"id": 1, "call": "usable_disks", "args": "nope"}).encode(),
            request("languages", ["x"]),
            request("select_disks", [["sda; rm -rf /"]]),
            request("select_disks", [["sda"] * 33]),
            request("set_language", ["fr_FR.UTF-8; ls"]),
            request("set_timezone", ["../../etc/passwd"]),
            request("set_user", ["Élodie", "root", PASSWORD]),
            request("set_user", ["Élodie", "etest", ""]),
            request("set_user", ["Élodie", "etest", "x" * 513]),
            request("set_user", ["Élodie", "etest", 12]),
            request("shrink", [PLAN, "../etc", 1048576]),
            request("shrink", [PLAN, "nvme0n1p3", -1]),
            request("shrink", [PLAN, "nvme0n1p3", True]),
            request("shrink", ["/org/fedoraproject/Anaconda/Modules/Boss", "nvme0n1p3", 1048576]),
            request("new_plan", [9]),
            request("set_encryption", [PLAN, "short"]),
        ]
        for line in bad:
            reply = self.disp.handle(line.rstrip(b"\n"))
            self.assertFalse(reply["ok"], line)
        self.assertEqual(self.stub.calls, [])

    def test_valid_requests_reach_anaconda_with_typed_arguments(self):
        self.assertEqual(self.disp.handle(request("usable_disks"))["result"], ["sda", "sdb"])
        self.assertTrue(self.disp.handle(request("shrink", [PLAN, "nvme0n1p3", 21474836480]))["ok"])
        self.assertTrue(self.disp.handle(request("set_user", ["Élodie Test", "etest", PASSWORD]))["ok"])
        self.assertTrue(self.disp.handle(request("set_encryption", [PLAN, None]))["ok"])
        self.assertEqual(self.stub.calls, [
            ("usable_disks",),
            ("shrink", PLAN, "nvme0n1p3", 21474836480),
            ("set_user", "Élodie Test", "etest", PASSWORD),
            ("set_encryption", PLAN, None),
        ])

    def test_quit_replies_then_asks_to_quit(self):
        reply = self.disp.handle(request("quit"))
        self.assertTrue(reply["ok"])
        self.assertEqual(self.quits, [True])

    def test_install_streams_events_and_cannot_start_twice(self):
        events = []
        self.disp.sink = events.append
        reply = self.disp.handle(request("install"))
        self.assertTrue(reply["ok"])
        self.assertEqual(events, [
            {"event": "progress", "step": 1, "steps": 49, "message": "Installation du système"},
            {"event": "done", "ok": True, "message": ""},
        ])
        again = self.disp.handle(request("install", rid=2))
        self.assertFalse(again["ok"])
        self.assertEqual(self.stub.calls.count(("install",)), 1)

    def test_malformed_call_shapes_get_an_error_reply(self):
        for line in [b'{"id": 1, "call": []}', b'{"id": 1, "call": {}}', b'{"id": 1, "call": 7}']:
            reply = self.disp.handle(line)
            self.assertFalse(reply["ok"], line)
            self.assertEqual(reply["id"], 1)
        self.assertEqual(self.disp.handle(request("usable_disks", rid=2))["result"], ["sda", "sdb"])
        self.assertEqual(self.stub.calls, [("usable_disks",)])

    def test_deep_json_gets_an_error_reply(self):
        reply = self.disp.handle(b"[" * 60000 + b"]" * 60000)
        self.assertFalse(reply["ok"])
        self.assertEqual(self.disp.handle(request("usable_disks", rid=2))["result"], ["sda", "sdb"])

    def test_install_that_raises_glib_error_gets_an_error_reply(self):
        self.stub.install_error = GLib.Error("Steps could not be read")
        events = []
        self.disp.sink = events.append
        reply = self.disp.handle(request("install"))
        self.assertFalse(reply["ok"])
        self.assertFalse(self.disp.installing)
        self.stub.install_error = None
        self.assertTrue(self.disp.handle(request("usable_disks", rid=2))["ok"])

    def test_quit_is_refused_while_the_install_runs(self):
        self.stub.hold = True
        self.disp.handle(request("install"))
        self.assertTrue(self.disp.installing)
        reply = self.disp.handle(request("quit", rid=2))
        self.assertFalse(reply["ok"])
        self.assertEqual(self.quits, [])

    def test_no_changes_after_install_started(self):
        self.disp.handle(request("install"))
        reply = self.disp.handle(request("shrink", [PLAN, "nvme0n1p3", 1048576], rid=3))
        self.assertFalse(reply["ok"])
        self.assertNotIn(("shrink", PLAN, "nvme0n1p3", 1048576), self.stub.calls)


class ReconnectStateTest(unittest.TestCase):
    """A window that connects (or reconnects after a crash) is first told the backend's state."""

    def setUp(self):
        self.stub = StubAnaconda()
        self.disp = server.Dispatcher(self.stub, on_quit=lambda: None)

    def connect(self):
        a, b = socket.socketpair()
        session = server.Session(a, self.disp)
        self.addCleanup(b.close)
        self.addCleanup(session.close)
        return b

    def test_an_idle_backend_says_idle(self):
        (state,) = read_lines(self.connect(), 1)
        self.assertEqual(state, {"event": "state", "phase": "idle", "progress": None})

    def test_a_window_that_connects_mid_install_gets_the_last_progress(self):
        self.stub.hold = True
        self.disp.handle(request("install"))
        self.disp._progress(1, 49, "Installation du système")
        (state,) = read_lines(self.connect(), 1)
        self.assertEqual(state, {"event": "state", "phase": "installing",
                                 "progress": {"step": 1, "steps": 49,
                                              "message": "Installation du système"}})

    def test_a_finished_install_is_reported_done(self):
        self.disp.handle(request("install"))
        (state,) = read_lines(self.connect(), 1)
        self.assertEqual(state["phase"], "done")

    def test_a_failed_install_is_reported_failed(self):
        self.stub.hold = True
        self.disp.handle(request("install"))
        self.stub.on_done(False, "No.")
        (state,) = read_lines(self.connect(), 1)
        self.assertEqual(state["phase"], "failed")


class SetLookTest(unittest.TestCase):
    """The run copy of the look: the window asks, the backend writes it, nothing else is taken."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="spark-run-")
        self.run_path = os.path.join(self.tmp, "appearance.json")
        self.stub = StubAnaconda()
        self.disp = server.Dispatcher(self.stub, on_quit=lambda: None, run_path=self.run_path)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_set_look_writes_the_run_copy_mode_0644(self):
        reply = self.disp.handle(request("set_look", ["light", False]))
        self.assertTrue(reply["ok"], reply)
        with open(self.run_path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"theme": "light", "glitch": False})
        self.assertEqual(stat.S_IMODE(os.stat(self.run_path).st_mode), 0o644)
        self.assertEqual(os.listdir(self.tmp), ["appearance.json"], "no temp file left behind")
        self.assertEqual(self.stub.calls, [])

    def test_set_look_rejects_bad_values_and_writes_nothing(self):
        bad = [
            request("set_look", ["neon", True]),
            request("set_look", ["../dark", True]),
            request("set_look", ["dark", "yes"]),
            request("set_look", ["dark", 1]),
            request("set_look", ["dark", None]),
            request("set_look", ["dark"]),
            request("set_look", ["dark", True, "/etc/cron.d/x"]),
        ]
        for line in bad:
            self.assertFalse(self.disp.handle(line)["ok"], line)
        self.assertFalse(os.path.exists(self.run_path))

    def test_set_look_takes_no_path_from_the_client(self):
        reply = self.disp.handle(request("set_look", ["dark", True, "/tmp/elsewhere.json"]))
        self.assertFalse(reply["ok"])
        self.assertFalse(os.path.exists("/tmp/elsewhere.json"))

    def test_set_look_refused_once_the_install_started(self):
        self.disp.handle(request("install"))
        reply = self.disp.handle(request("set_look", ["light", False], rid=3))
        self.assertFalse(reply["ok"])
        self.assertFalse(os.path.exists(self.run_path))



class GraceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "backend.sock")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_stays_up_during_an_install_and_quits_after_it(self):
        stub = StubAnaconda()
        stub.hold = True
        listener = server.Listener(self.path, stub, os.getuid(), grace_s=0)
        quits = []
        real_quit = listener.loop.quit
        listener.loop.quit = lambda: (quits.append(True), real_quit())
        try:
            client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            client.connect(self.path)
            client.sendall(request("install"))
            read_lines(client, 1)
            client.close()
            ctx = GLib.MainContext.default()
            for _ in range(200):
                ctx.iteration(False)
            self.assertEqual(quits, [], "the backend must not quit while Anaconda installs")
            stub.on_done(True, "")
            pump(lambda: bool(quits), timeout=5.0)
        finally:
            listener.close()


class RecordedValuesTest(unittest.TestCase):
    """The validators must accept what Anaconda really returns, or the installer rejects its own data."""

    def test_recorded_layouts_locales_languages_and_timezones_pass(self):
        layouts = fakes.fixture("localization_get_keyboard_layouts")["reply"]
        for entry in layouts:
            self.assertEqual(server.LAYOUT(entry["layout-id"]), entry["layout-id"])
        for name in fakes.fixture("timezone_get_all_valid_timezones")["reply"]:
            self.assertEqual(server.TIMEZONE(name), name)
        for locale in fakes.fixture("localization_get_locales")["reply"]:
            self.assertEqual(server.LOCALE(locale), locale)
        for lang in fakes.fixture("localization_get_languages")["reply"]:
            self.assertEqual(server.LANG(lang), lang)

    def test_password_is_checked_for_type_and_length_only(self):
        self.assertEqual(server.PASSWORD(PASSWORD), PASSWORD)
        self.assertEqual(server.PASSWORD("a b\tc"), "a b\tc")
        for bad in ["", "x" * 513, None, 12]:
            with self.assertRaises(ValueError):
                server.PASSWORD(bad)

    def test_password_is_never_written_to_stderr(self):
        class Leaky(StubAnaconda):
            def set_user(self, full_name, user, password):
                raise RuntimeError(password)
        disp = server.Dispatcher(Leaky(), on_quit=lambda: None)
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            reply = disp.handle(request("set_user", ["Élodie", "etest", PASSWORD]))
        self.assertFalse(reply["ok"])
        self.assertNotIn(PASSWORD, buf.getvalue())
        self.assertNotIn(PASSWORD, json.dumps(reply))


class RuntimeDirTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_refuses_a_runtime_directory_others_can_write(self):
        run = os.path.join(self.tmp, "run")
        os.mkdir(run)
        os.chmod(run, 0o777)
        with self.assertRaises(RuntimeError):
            server.Listener(os.path.join(run, "backend.sock"), StubAnaconda(), os.getuid())


class StartupGraceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "backend.sock")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_quits_when_the_window_never_connects(self):
        listener = server.Listener(self.path, StubAnaconda(), os.getuid(), grace_s=0)
        quits = []
        real_quit = listener.loop.quit
        listener.loop.quit = lambda: (quits.append(True), real_quit())
        try:
            pump(lambda: bool(quits), timeout=5.0)
        finally:
            listener.close()


class SocketTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "backend.sock")
        self.stub = StubAnaconda()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_session_roundtrip(self):
        a, b = socket.socketpair()
        session = server.Session(a, server.Dispatcher(self.stub, on_quit=lambda: None))
        b.sendall(b'{"id": 1, "call": "usable_disks", "args": []}\n')
        (_state, reply) = read_lines(b, 2)  # the state comes first
        self.assertEqual(reply, {"id": 1, "ok": True, "result": ["sda", "sdb"]})
        session.close()
        b.close()

    def test_session_rejects_unknown_call_over_the_wire(self):
        a, b = socket.socketpair()
        session = server.Session(a, server.Dispatcher(self.stub, on_quit=lambda: None))
        b.sendall(request("format_everything"))
        (_state, reply) = read_lines(b, 2)  # the state comes first
        self.assertFalse(reply["ok"])
        session.close()
        b.close()

    def test_socket_owned_by_liveuser_and_private(self):
        listener = server.Listener(self.path, self.stub, os.getuid())
        try:
            st = os.stat(self.path)
            self.assertEqual(stat.S_IMODE(st.st_mode), 0o600)
            self.assertEqual(st.st_uid, os.getuid())
        finally:
            listener.close()

    def test_listener_serves_the_owner(self):
        listener = server.Listener(self.path, self.stub, os.getuid())
        try:
            client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            client.connect(self.path)
            client.sendall(request("usable_disks"))
            (_state, reply) = read_lines(client, 2)  # the state comes first
            self.assertEqual(reply["result"], ["sda", "sdb"])
            client.close()
        finally:
            listener.close()

    def test_listener_refuses_another_user(self):
        listener = server.Listener(self.path, self.stub, os.getuid() + 1)
        try:
            client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            client.connect(self.path)
            client.sendall(request("usable_disks"))
            client.setblocking(False)
            closed = []

            def gone():
                try:
                    data = client.recv(4096)
                except BlockingIOError:
                    return False
                except ConnectionResetError:
                    # Refused with bytes still unread: the kernel resets the connection.
                    data = b""
                closed.append(data)
                return True
            pump(gone)
            self.assertEqual(closed, [b""])
            self.assertEqual(self.stub.calls, [])
            client.close()
        finally:
            listener.close()


if __name__ == "__main__":
    unittest.main()
