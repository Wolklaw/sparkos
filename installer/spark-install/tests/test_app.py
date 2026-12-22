"""The window: pages and their Back/Next, the Failed page when the backend or Anaconda is gone,
the look hooked to a11y.Live, and every string in EN and FR."""

import os
import shutil
import tempfile
import time
import unittest

import fakes  # noqa: F401  (sets up sys.path)
from gi.repository import GLib, Gtk

from sparkinstall import app as A, strings
from sparkinstall.pages.done import Done
from sparkinstall.pages.failed import Failed
from sparkinstall.pages.progress import Progress

# The a11y module the window uses (the package's vendored copy on the ISO, or the shared one here)
a11y = A.a11y


class FakeClient:
    def __init__(self):
        self.handlers = {}
        self.calls = []
        self.install_reply = (True, None)
        self.early_done = None      # an event the backend sends before the install reply
        self.defer_logs = False     # log_paths is answered later (test_late_logs)
        self.logs_reply = None


    def on_event(self, kind, cb):
        self.handlers.setdefault(kind, []).append(cb)

    def emit(self, kind, event):
        for cb in self.handlers.get(kind, []):
            cb(event)

    def call(self, name, *args, done):
        self.calls.append((name, args))
        bad = fakes.refused(name, args)
        if bad:
            done(False, bad)
            return
        if name == "install":
            if self.early_done is not None:
                self.emit("done", self.early_done)
            done(*self.install_reply)
        elif name == "log_paths":
            if self.defer_logs:
                self.logs_reply = done
            else:
                done(True, ["/tmp/anaconda.log", "/tmp/storage.log"])
        else:
            done(False, "not stubbed")


class StepPage(A.Page):
    title_key = "back"

    def __init__(self):
        super().__init__()
        self.ready = True
        self.entered = 0

    def can_next(self):
        return self.ready

    def enter(self, app):
        self.entered += 1


class FailedPage(A.Page):
    title_key = "next"
    terminal = True


class Window(unittest.TestCase):
    def setUp(self):
        if Gtk.init_check() is False:
            self.skipTest("no display")
        self.tmp = tempfile.mkdtemp(prefix="spark-app-")
        self.env = {"XDG_CONFIG_HOME": os.path.join(self.tmp, "config"),
                    "SPARK_APPEARANCE_SYSTEM": os.path.join(self.tmp, "system.json")}
        self.client = FakeClient()
        self.first, self.second = StepPage(), StepPage()
        self.failed = FailedPage()
        self.app = A.App(self.client, [self.first, self.second], self.failed, environ=self.env)

    def tearDown(self):
        self.app.window.destroy()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_backend_gone_goes_to_failed(self):
        self.client.emit("gone", {"event": "gone", "message": "Anaconda went away."})
        self.assertIs(self.app.current, self.failed)
        message, logs = self.app.failure
        self.assertEqual(message, strings.t("lost_backend"))
        self.assertEqual(logs, ["/tmp/anaconda.log", "/tmp/storage.log"])
        self.assertFalse(self.app.back_button.get_visible())
        self.assertFalse(self.app.next_button.get_visible())

    def test_gone_after_a_good_install_is_not_a_failure(self):
        self.client.emit("done", {"event": "done", "ok": True, "message": "Done."})
        self.client.emit("gone", {"event": "gone", "message": "Anaconda went away."})
        self.assertIsNot(self.app.current, self.failed)
        self.assertIsNone(self.app.failure)

    def test_failed_install_goes_to_failed(self):
        self.client.emit("done", {"event": "done", "ok": False, "message": "Partitioning failed."})
        self.assertIs(self.app.current, self.failed)
        self.assertEqual(self.app.failure[0], strings.t("install_failed"))

    def test_a_second_failure_does_not_replace_the_first(self):
        self.client.emit("done", {"event": "done", "ok": False, "message": "first"})
        self.client.emit("gone", {"event": "gone", "message": "second"})
        self.assertEqual(self.app.failure[0], strings.t("install_failed"))

    def test_next_disabled_until_can_next(self):
        self.assertIs(self.app.current, self.first)
        self.first.ready = False
        self.app.refresh()
        self.assertFalse(self.app.next_button.get_sensitive())
        self.first.ready = True
        self.app.refresh()
        self.assertTrue(self.app.next_button.get_sensitive())

    def test_next_and_back_move_between_pages(self):
        self.app.next()
        self.assertIs(self.app.current, self.second)
        self.assertEqual(self.second.entered, 1)
        self.app.back()
        self.assertIs(self.app.current, self.first)

    def test_next_and_back_set_the_direction(self):
        self.app.next()
        self.assertEqual(self.app.direction, 1)
        self.app.back()
        self.assertEqual(self.app.direction, -1)

    def test_leave_can_keep_the_page(self):
        self.first.leave = lambda app: False
        self.app.next()
        self.assertIs(self.app.current, self.first)

    def test_window_is_fullscreen_and_every_control_is_named(self):
        self.assertTrue(self.app.window.is_fullscreen())
        self.assertEqual(a11y.problems(self.app.window), [])

    def test_look_follows_the_switch_through_live(self):
        self.assertIsInstance(self.app.live, a11y.Live)


class Watchdog(unittest.TestCase):
    """During an install, no progress or done for the stall time shows the Failed page.
    The clock and the stall time are injected: the test does not wait half an hour."""

    def setUp(self):
        if Gtk.init_check() is False:
            self.skipTest("no display")
        self.tmp = tempfile.mkdtemp(prefix="spark-watch-")
        self.env = {"XDG_CONFIG_HOME": os.path.join(self.tmp, "config"),
                    "SPARK_APPEARANCE_SYSTEM": os.path.join(self.tmp, "system.json")}
        self.client = FakeClient()
        self.now = 0.0
        self.failed = FailedPage()
        self.app = A.App(self.client, [StepPage()], self.failed, environ=self.env,
                         stall_s=10, watch_every_s=0.01, clock=lambda: self.now)

    def tearDown(self):
        self.app.window.destroy()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def settle(self, seconds=0.1):
        ctx = GLib.MainContext.default()
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            ctx.iteration(False)

    def test_silence_for_the_stall_time_shows_failed(self):
        self.app.install()
        self.now = 9.0
        self.settle()
        self.assertIsNone(self.app.failure)
        self.now = 10.0
        self.settle()
        self.assertIs(self.app.current, self.failed)
        self.assertEqual(self.app.failure[0], strings.t("install_stalled"))

    def test_progress_restarts_the_stall_time(self):
        self.app.install()
        self.now = 9.0
        self.client.emit("progress", {"event": "progress", "step": 1, "steps": 4, "message": "x"})
        self.now = 15.0
        self.settle()
        self.assertIsNone(self.app.failure)
        self.now = 18.0                  # 9 s of silence since the progress at 9 s
        self.settle()
        self.assertIsNone(self.app.failure)
        self.now = 19.0                  # 10 s of silence: stalled
        self.settle()
        self.assertEqual(self.app.failure[0], strings.t("install_stalled"))

    def test_done_stops_the_watch(self):
        self.app.install()
        self.client.emit("done", {"event": "done", "ok": True, "message": "Done."})
        self.now = 100.0
        self.settle()
        self.assertIsNone(self.app.failure)

    def test_a_refused_install_is_not_watched(self):
        self.client.install_reply = (False, "The install has already started.")
        self.app.install()
        self.now = 100.0
        self.settle()
        self.assertIsNone(self.app.failure)

    def test_the_install_call_is_made(self):
        self.app.install()
        self.assertEqual(self.client.calls, [("log_paths", ()), ("install", ())])


class Closing(unittest.TestCase):
    """Closing the window quits the main loop, unless an install is running: then nothing is asked
    and the loop keeps going until the install settles."""

    def setUp(self):
        if Gtk.init_check() is False:
            self.skipTest("no display")
        self.tmp = tempfile.mkdtemp(prefix="spark-close-")
        self.env = {"XDG_CONFIG_HOME": os.path.join(self.tmp, "config"),
                    "SPARK_APPEARANCE_SYSTEM": os.path.join(self.tmp, "system.json")}
        self.client = FakeClient()
        self.quits = []
        self.failed = Failed()
        self.page = StepPage()
        self.app = A.App(self.client, [self.page], self.failed, environ=self.env,
                         quit_loop=lambda: self.quits.append(True), stall_s=10_000,
                         watch_every_s=3600)
        self.app.window.present()       # close() does nothing to a window that was never shown

    def tearDown(self):
        self.app.window.destroy()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_closing_the_window_quits_when_no_install_runs(self):
        self.app.window.close()
        self.assertEqual(self.quits, [True])

    def test_closing_during_an_install_is_refused_and_says_why(self):
        self.app.install()
        self.app.window.close()
        self.assertTrue(self.app.window.get_visible())
        self.assertEqual(self.quits, [])
        self.assertTrue(self.app.notice.get_visible())
        self.assertEqual(self.app.notice.get_text(), strings.t("install_running"))

    def test_the_window_closes_once_the_install_is_done(self):
        self.app.install()
        self.app.window.close()
        self.client.emit("done", {"event": "done", "ok": True, "message": "Done."})
        self.assertEqual(self.quits, [])
        self.app.window.close()
        self.assertEqual(self.quits, [True])

    def test_the_window_stays_open_when_an_install_fails(self):
        self.app.install()
        self.app.window.close()
        self.client.emit("done", {"event": "done", "ok": False, "message": "No."})
        self.assertIs(self.app.current, self.failed)
        self.assertTrue(self.app.window.get_visible())
        self.assertEqual(self.quits, [])

    def test_a_failure_before_the_reply_leaves_nothing_installing(self):
        self.client.early_done = {"event": "done", "ok": False, "message": "No."}
        self.app.install()
        self.assertIs(self.app.current, self.failed)
        self.assertFalse(self.app._installing)
        self.assertIsNone(self.app._watch_id)
        self.app.window.close()
        self.assertEqual(self.quits, [True])

    def test_the_install_guard_can_stop_the_install_call(self):
        results = []
        self.app.install_guard = lambda proceed: proceed(False)
        self.app.install(done=lambda ok, result: results.append(ok))
        self.assertEqual(self.client.calls, [("log_paths", ())])
        self.assertEqual(results, [False])

    def test_a_refused_install_is_not_left_installing(self):
        self.client.install_reply = (False, "No.")
        self.app.install()
        self.assertFalse(self.app._installing)
        self.assertIsNone(self.app._watch_id)
        self.app.window.close()
        self.assertEqual(self.quits, [True])

    def test_the_install_guard_lets_the_install_go(self):
        self.app.install_guard = lambda proceed: proceed(True)
        self.app.install()
        self.assertEqual(self.client.calls, [("log_paths", ()), ("install", ())])

    def test_a_blocked_page_hides_next(self):
        self.page.blocked = lambda: True
        self.app.refresh()
        self.assertFalse(self.app.next_button.get_visible())

    def test_failed_close_button_quits(self):
        self.client.emit("gone", {"event": "gone", "message": "gone"})
        self.assertIs(self.app.current, self.failed)
        self.failed.close_button.emit("clicked")
        self.assertEqual(self.quits, [True])


class ReconnectTest(unittest.TestCase):
    """A window that connects (or reconnects after a crash) is first told the backend's state, and
    goes straight to the page that matches it."""

    def setUp(self):
        if Gtk.init_check() is False:
            self.skipTest("no display")
        self.tmp = tempfile.mkdtemp(prefix="spark-reconnect-")
        self.env = {"XDG_CONFIG_HOME": os.path.join(self.tmp, "config"),
                    "SPARK_APPEARANCE_SYSTEM": os.path.join(self.tmp, "system.json")}
        self.client = FakeClient()
        self.done_page = Done()
        self.progress = Progress(self.done_page)
        self.pages = [StepPage(), self.progress, self.done_page]
        self.failed = Failed()
        self.app = A.App(self.client, self.pages, self.failed, environ=self.env,
                         quit_loop=lambda: None, stall_s=10_000, watch_every_s=3600)

    def tearDown(self):
        self.app.window.destroy()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def state(self, phase, progress=None):
        self.client.emit("state", {"event": "state", "phase": phase, "progress": progress})

    def test_an_idle_backend_leaves_the_window_on_the_first_page(self):
        self.state("idle")
        self.assertIs(self.app.current, self.pages[0])
        self.assertFalse(self.app._installing)

    def test_a_running_install_goes_to_progress_with_the_last_step(self):
        self.state("installing", {"step": 3, "steps": 49, "message": "Installation"})
        self.assertIs(self.app.current, self.progress)
        self.assertTrue(self.app._installing)
        self.assertIsNotNone(self.app._watch_id)
        self.assertEqual(self.progress.step_label.get_text(),
                         strings.t("progress_step", step=3, steps=49))

    def test_a_running_install_without_progress_yet_shows_starting(self):
        self.state("installing", None)
        self.assertIs(self.app.current, self.progress)
        self.assertEqual(self.progress.step_label.get_text(), strings.t("progress_starting"))

    def test_a_finished_install_goes_to_done(self):
        self.state("done")
        self.assertIs(self.app.current, self.done_page)
        self.assertTrue(self.app.finished)

    def test_a_failed_install_goes_to_the_failed_page(self):
        self.state("failed")
        self.assertIs(self.app.current, self.failed)
        self.assertEqual(self.app.failure[0], strings.t("install_failed"))

    def test_logs_that_arrive_after_a_failure_reach_the_failed_page(self):
        self.client.defer_logs = True
        self.app = A.App(self.client, self.pages, self.failed, environ=self.env,
                         quit_loop=lambda: None, stall_s=10_000, watch_every_s=3600)
        self.state("failed")
        self.assertEqual(self.app.failure[1], [])
        self.client.logs_reply(True, ["/tmp/anaconda.log"])
        self.assertEqual(self.app.failure[1], ["/tmp/anaconda.log"])
        self.assertEqual(self.failed.paths.get_text(), "/tmp/anaconda.log")


class Strings(unittest.TestCase):
    def test_every_string_has_fr(self):
        self.assertEqual(sorted(strings.EN), sorted(strings.FR))

    def test_t_follows_the_language(self):
        self.assertEqual(strings.t("back", "en"), strings.EN["back"])
        self.assertEqual(strings.t("back", "fr"), strings.FR["back"])

    def test_t_formats_fields(self):
        text = strings.t("too_little", "en", required="13 GB", free="10 GB")
        self.assertIn("13 GB", text)
        self.assertIn("10 GB", text)


if __name__ == "__main__":
    unittest.main()
