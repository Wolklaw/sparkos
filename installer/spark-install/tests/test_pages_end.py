"""The Review, Progress, Done and Failed pages, and the post-install look hand-off. Review runs
against the Disk page's fake client (test_page_disk); Progress, Done and Failed take plain fakes."""

import os
import shutil
import tempfile
import unittest

import fakes  # noqa: F401  (sets up sys.path)
from gi.repository import Gtk

from sparkinstall import strings
from sparkinstall.pages import done as done_page
from sparkinstall.pages import failed as failed_page
from sparkinstall.pages import progress as progress_page
from sparkinstall.pages import review as review_page
from test_page_disk import GB, DiskPageTest, FakeApp, FakeClient, disk_row

HERE = os.path.dirname(os.path.abspath(__file__))
POST_LOOK = os.path.join(HERE, "..", "..", "..", "installer", "system_files", "shared", "usr",
                         "share", "spark-install", "post-look.ks")
NEW_KEYS = ("review_title", "review_intro", "review_group_destructive", "review_group_safe",
            "review_install", "review_check_failed", "review_not_ready", "progress_title",
            "progress_starting", "progress_step", "progress_wait", "done_title", "done_text",
            "done_restart", "failed_save", "failed_restart", "failed_saved", "failed_save_failed",
            "failed_save_pick", "failed_no_logs", "restart_failed", "failed_log_unreadable",
            "failed_logs_unreadable")


class PagesEndTest(DiskPageTest):
    def tearDown(self):
        strings.set_language(None)


class FakeInstallApp(FakeApp):
    def __init__(self, client):
        super().__init__(client)
        self.installs = 0
        self.install_done = None
        self.window = Gtk.Window()

    def install(self, done=None):
        self.installs += 1
        self.install_done = done


def review_setup(test, **kwargs):
    """A Disk page with a whole-disk choice, then the Review page entered against it."""
    page, _app, client = test.page(**kwargs)
    test.select(page, "nvme0n1")
    page.scenario_checks["whole"].set_active(True)
    progress = progress_page.Progress(done_page.Done())
    review = review_page.Review(page, progress)
    app = FakeInstallApp(client)
    app.pages = [page, review, progress, progress.done_page]
    app.current = review
    review.enter(app)
    return review, page, progress, app, client


class Review(PagesEndTest):
    def test_review_lists_destructive_first_highlighted(self):
        review, _page, _progress, _app, _client = review_setup(self)
        flags = [flag for flag, _label in review.rows]
        self.assertTrue(flags, "the review has no lines")
        self.assertTrue(flags[0], "the first line must be the destructive one")
        self.assertEqual(flags, sorted(flags, reverse=True), "destructive lines come first")
        for flag, label in review.rows:
            self.assertEqual("warn" in label.get_css_classes(), flag)
        self.assertIn(strings.t("review_group_destructive"), review.group_titles())

    def test_review_rescans_and_returns_on_stale_plan(self):
        review, page, _progress, app, client = review_setup(self)
        client.answers["devices"] = {"nvme0n1": disk_row("nvme0n1", 512 * GB)}
        review.enter(app)
        self.assertEqual(app.went, [app.pages.index(page)])

    def test_install_disabled_until_validation_ok(self):
        review, _page, _progress, _app, _client = review_setup(self)
        self.assertTrue(review.install.get_sensitive())
        bad, _p, _g, _a, _c = review_setup(
            self, report={"errors": ["not enough room"], "warnings": []})
        self.assertFalse(bad.install.get_sensitive())

    def test_review_hides_next(self):
        review, _page, _progress, _app, _client = review_setup(self)
        self.assertTrue(review.blocked())

    def test_install_goes_through_app_install(self):
        review, _page, progress, app, _client = review_setup(self)
        review.install.emit("clicked")
        self.assertEqual(app.installs, 1)
        app.install_done(True, None)
        self.assertEqual(app.went[-1], app.pages.index(progress))

    def test_a_failed_check_goes_to_disk_with_the_reason(self):
        review, page, _progress, app, _client = review_setup(self)
        page._verify = lambda done: done("failed")
        review._check()
        self.assertEqual(app.went[-1], app.pages.index(page))
        self.assertEqual(page.message.get_text(), strings.t("review_check_failed"))

    def test_a_refused_install_stays_on_review_with_the_reason(self):
        review, _page, _progress, app, _client = review_setup(self)
        review.install.emit("clicked")
        app.install_done(False, "The install has already started.")
        self.assertEqual(app.went, [])
        self.assertEqual(review.message.get_text(), strings.t("install_refused"))


class Progress(PagesEndTest):
    def test_progress_names_steps(self):
        app = FakeInstallApp(FakeClient({}))
        page = progress_page.Progress(done_page.Done())
        page.enter(app)
        page._progress({"event": "progress", "step": 2, "steps": 9,
                        "message": "Configuring storage"})
        self.assertEqual(page.step_label.get_text(), strings.t("progress_step", step=2, steps=9))
        self.assertIn("Configuring storage", page.message_label.get_text())

    def test_no_back_or_next_while_installing(self):
        self.assertTrue(progress_page.Progress(done_page.Done()).terminal)

    def test_success_moves_to_done(self):
        app = FakeInstallApp(FakeClient({}))
        done = done_page.Done()
        page = progress_page.Progress(done)
        app.pages = [page, done]
        app.current = page
        page.enter(app)
        page._done({"event": "done", "ok": True, "message": ""})
        self.assertEqual(app.went, [1])

    def test_a_failure_does_not_move_to_done(self):
        app = FakeInstallApp(FakeClient({}))
        done = done_page.Done()
        page = progress_page.Progress(done)
        app.pages = [page, done]
        app.current = page
        page.enter(app)
        page._done({"event": "done", "ok": False, "message": "x"})
        self.assertEqual(app.went, [])


class Done(PagesEndTest):
    def test_done_restart(self):
        calls = []

        def run(argv, check=False):
            calls.append(argv)

            class Result:
                returncode = 0
            return Result()
        page = done_page.Done(run=run)
        page.restart_button.emit("clicked")
        self.assertEqual(calls, [["systemctl", "reboot"]])

    def test_done_says_to_take_the_stick_out(self):
        page = done_page.Done()
        self.assertIn(strings.t("done_text"), page.text.get_text())
        self.assertIn("USB", strings.t("done_text", language="en"))

    def test_a_restart_that_fails_says_so(self):
        def run(argv, check=False):
            class Result:
                returncode = 1
            return Result()
        page = done_page.Done(run=run)
        page.restart_button.emit("clicked")
        self.assertEqual(page.message.get_text(), strings.t("restart_failed"))


class Failed(PagesEndTest):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="spark-failed-")
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.log = os.path.join(self.folder, "anaconda.log")
        with open(self.log, "w", encoding="utf-8") as f:
            f.write("disk error\n")

    def test_failed_shows_log_and_saves(self):
        page = failed_page.Failed()
        app = FakeInstallApp(FakeClient({}))
        app.failure = (strings.t("install_failed"), [self.log])
        app.failure_key = "install_failed"
        page.enter(app)
        self.assertIn("disk error", page.log_text())
        self.assertIn(self.log, page.paths.get_text())
        self.assertFalse(page.log_view.get_editable())
        dest = os.path.join(self.folder, "usb")
        os.mkdir(dest)
        names = failed_page.save_logs([self.log], dest)
        self.assertEqual(len(names), 1)
        with open(os.path.join(dest, names[0]), encoding="utf-8") as f:
            self.assertEqual(f.read(), "disk error\n")

    def test_a_large_log_shows_only_its_tail(self):
        with open(self.log, "w", encoding="utf-8") as f:
            f.write("filler line\n" * 40000 + "END MARK\n")
        page = failed_page.Failed()
        app = FakeInstallApp(FakeClient({}))
        app.failure = (strings.t("install_failed"), [self.log])
        app.failure_key = "install_failed"
        page.enter(app)
        text = page.log_text()
        self.assertIn("END MARK", text)
        self.assertLessEqual(len(text), failed_page.LOG_TAIL_BYTES + 200)

    def test_an_unreadable_log_is_said_in_one_sentence(self):
        missing = os.path.join(self.folder, "storage.log")
        page = failed_page.Failed()
        app = FakeInstallApp(FakeClient({}))
        app.failure = (strings.t("install_failed"), [self.log, missing])
        app.failure_key = "install_failed"
        page.enter(app)
        self.assertTrue(page.unreadable.get_visible())
        self.assertEqual(page.unreadable.get_text(),
                         strings.t("failed_log_unreadable", name="storage.log", language="en"))
        self.assertIn("disk error", page.log_text())

    def test_no_readable_log_says_so(self):
        page = failed_page.Failed()
        app = FakeInstallApp(FakeClient({}))
        app.failure = (strings.t("install_failed"), [os.path.join(self.folder, "gone.log")])
        app.failure_key = "install_failed"
        page.enter(app)
        self.assertEqual(page.unreadable.get_text(), strings.t("failed_logs_unreadable", language="en"))

    def test_saving_to_a_folder_that_is_not_there_raises(self):
        with self.assertRaises(OSError):
            failed_page.save_logs([self.log], os.path.join(self.folder, "missing"))

    def test_a_folder_without_a_local_path_says_the_save_failed(self):
        page = failed_page.Failed()
        app = FakeInstallApp(FakeClient({}))
        app.failure = (strings.t("install_failed"), [self.log])
        app.failure_key = "install_failed"
        page.enter(app)

        class Folder:
            def get_path(self):
                return None         # a remote or device location: no local path to copy to

        class Dialog:
            def select_folder_finish(self, result):
                return Folder()
        page._picked(Dialog(), None)
        self.assertEqual(page.saved.get_text(), strings.t("failed_save_failed"))

    def test_failed_message_follows_the_language(self):
        page = failed_page.Failed()
        app = FakeInstallApp(FakeClient({}))
        app.failure = (strings.t("install_failed"), [])
        app.failure_key = "install_failed"
        page.enter(app)
        strings.set_language("fr")
        strings.retranslate()
        self.assertEqual(page.message.get_text(), strings.t("install_failed", language="fr"))
        self.assertNotEqual(page.message.get_text(), strings.t("install_failed", language="en"))

    def test_restart_from_failed(self):
        calls = []

        def run(argv, check=False):
            calls.append(argv)

            class Result:
                returncode = 0
            return Result()
        page = failed_page.Failed(run=run)
        page.restart_button.emit("clicked")
        self.assertEqual(calls, [["systemctl", "reboot"]])


class Strings(PagesEndTest):
    def test_every_new_key_has_en_and_fr(self):
        for key in NEW_KEYS:
            self.assertIn(key, strings.EN, key)
            self.assertIn(key, strings.FR, key)
            self.assertTrue(strings.FR[key].strip(), key)


class PostLookKs(unittest.TestCase):
    def setUp(self):
        with open(POST_LOOK, encoding="utf-8") as f:
            self.text = f.read()

    def test_post_look_ks_shape(self):
        lines = [line.strip() for line in self.text.splitlines()]
        self.assertIn("%post --nochroot", lines)
        self.assertIn("%post", lines)
        self.assertEqual(lines.count("%end"), 2)
        self.assertIn("/etc/spark/appearance.json", self.text)
        self.assertIn("/run/spark-install/appearance.json", self.text)
        self.assertIn("$ANA_INSTALL_PATH/tmp/spark-appearance.json", self.text)

    def test_post_look_ks_is_valid_shell(self):
        import subprocess
        body = []
        for line in self.text.splitlines():
            if line.startswith("%post") or line.strip() == "%end":
                body.append("\n")
            else:
                body.append(line + "\n")
        result = subprocess.run(["sh", "-n"], input="".join(body).encode("utf-8"),
                                capture_output=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace")[-500:])


if __name__ == "__main__":
    unittest.main()
