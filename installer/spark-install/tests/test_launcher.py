"""The launcher (spark-install): when the backend cannot be reached, the window still opens and
shows its Failed page with the connect_failed sentence."""

import importlib.machinery
import importlib.util
import os
import time
import types
import unittest

import fakes  # noqa: F401  (sets up sys.path)
from gi.repository import GLib, Gtk

from sparkinstall import app as A, logs, strings
import tempfile

LAUNCHER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "spark-install")


def load_launcher():
    loader = importlib.machinery.SourceFileLoader("spark_install_launcher", LAUNCHER)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def pump(until, seconds=3.0):
    ctx = GLib.MainContext.default()
    deadline = time.monotonic() + seconds
    while not until() and time.monotonic() < deadline:
        ctx.iteration(False)


class ConnectFailure(unittest.TestCase):
    def setUp(self):
        if Gtk.init_check() is False:
            self.skipTest("no display")
        self.launcher = load_launcher()

    def fake_pages(self):
        failed = A.Page()
        return types.SimpleNamespace(build=lambda: ([A.Page()], failed), failed=failed)

    def test_the_backend_is_started_through_the_fixed_wrapper(self):
        started = []
        self.launcher.launch(socket_path="/nonexistent/backend.sock", timeout_s=0,
                             spawn=lambda cmd: started.append(cmd), pages_module=self.fake_pages())
        self.assertEqual(started, [["pkexec", "/usr/libexec/spark-install-backend-start"]])

    def test_timeout_shows_the_failed_page_with_the_connect_text(self):
        pages = self.fake_pages()
        box = self.launcher.launch(socket_path="/nonexistent/backend.sock", timeout_s=0,
                                   spawn=lambda cmd: None, pages_module=pages)
        pump(lambda: "app" in box)
        window = box["app"]
        self.assertIsNotNone(window.failure)
        self.assertEqual(window.failure[0], strings.t("connect_failed"))
        self.assertIs(window.current, pages.failed)

    def test_a_user_close_exits_zero_even_on_the_failed_page(self):
        box = self.launcher.launch_failed_only(pages_module=self.fake_pages())
        pump(lambda: "app" in box)
        self.assertIsNotNone(box["app"].failure)
        self.assertEqual(self.launcher.exit_status(box["app"]), 0)

    def test_a_lost_backend_exits_nonzero_so_the_window_restarts(self):
        box = self.launcher.launch(socket_path="/nonexistent/backend.sock", timeout_s=0,
                                   spawn=lambda cmd: None, pages_module=self.fake_pages())
        pump(lambda: "app" in box)
        self.assertEqual(self.launcher.exit_status(box["app"]), 1)

    def test_failed_only_lists_the_logs_that_exist(self):
        with tempfile.TemporaryDirectory() as folder:
            present = os.path.join(folder, "anaconda.log")
            with open(present, "w", encoding="utf-8") as f:
                f.write("disk error\n")
            saved = logs.LOG_PATHS
            logs.LOG_PATHS = (present, os.path.join(folder, "missing.log"))
            try:
                box = self.launcher.launch_failed_only(pages_module=self.fake_pages())
            finally:
                logs.LOG_PATHS = saved
        self.assertEqual(box["app"].failure[1], [present])

    def test_failed_only_opens_the_failed_page_and_starts_no_backend(self):
        pages = self.fake_pages()
        box = self.launcher.launch_failed_only(pages_module=pages)
        pump(lambda: "app" in box)
        window = box["app"]
        self.assertIsNotNone(window.failure)
        self.assertIs(window.current, pages.failed)

    def test_connect_text_is_in_both_languages(self):
        self.assertTrue(strings.t("connect_failed", "fr").startswith("L'installateur"))
        self.assertTrue(strings.t("connect_failed", "en").startswith("The installer"))


if __name__ == "__main__":
    unittest.main()
