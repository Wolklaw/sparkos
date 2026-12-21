"""The window: pages and their Back/Next, the Failed page when the backend or Anaconda is gone,
the look hooked to a11y.Live, and every string in EN and FR."""

import os
import shutil
import tempfile
import unittest

import fakes  # noqa: F401  (sets up sys.path)
from gi.repository import Gtk

import a11y
from sparkinstall import app as A, strings


class FakeClient:
    def __init__(self):
        self.handlers = {}
        self.calls = []

    def on_event(self, kind, cb):
        self.handlers.setdefault(kind, []).append(cb)

    def emit(self, kind, event):
        for cb in self.handlers.get(kind, []):
            cb(event)

    def call(self, name, *args, done):
        self.calls.append((name, args))
        if name == "log_paths":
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

    def test_leave_can_keep_the_page(self):
        self.first.leave = lambda app: False
        self.app.next()
        self.assertIs(self.app.current, self.first)

    def test_window_is_fullscreen_and_every_control_is_named(self):
        self.assertTrue(self.app.window.get_property("fullscreened")
                        or self.app.window.is_fullscreen())
        self.assertEqual(a11y.problems(self.app.window), [])

    def test_look_follows_the_switch_through_live(self):
        self.assertIsInstance(self.app.live, a11y.Live)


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
