"""Screenshots of every installer page, in English and French, in the four looks (dark or light,
glitch on or off). Each page is drawn in the real window (App) against the fakes the other tests
use; the PNGs go to $SPARK_SHOT_DIR. Skipped without that variable or without a display.

The test also fails when a page reports an accessibility problem (a11y.problems), so a missing
name on a button or a duplicated label in one container is caught here as well."""

import copy
import json
import os
import shutil
import tempfile
import time
import unittest

import fakes  # noqa: F401  (sets up sys.path)
import test_page_disk
from gi.repository import Gdk, GLib, Gtk

import a11y
from sparkinstall import app as A
from sparkinstall import strings
from sparkinstall.pages.account import Account
from sparkinstall.pages.disk import DiskPage
from sparkinstall.pages.done import Done
from sparkinstall.pages.failed import Failed
from sparkinstall.pages.keyboard import Keyboard
from sparkinstall.pages.look import LookPage
from sparkinstall.pages.progress import Progress
from sparkinstall.pages.review import Review
from sparkinstall.pages.timezone import Timezone
from sparkinstall.pages.welcome import Welcome

LANGS = ("en", "fr")
LOOKS = tuple((theme, glitch) for theme in ("dark", "light") for glitch in (True, False))
PAGES = ("welcome", "keyboard", "timezone", "disk", "account", "look", "review", "progress",
         "done", "failed")
INDEX = {"welcome": 0, "keyboard": 1, "timezone": 2, "disk": 3, "account": 4, "look": 5,
         "review": 6, "progress": 7, "done": 8}

LAYOUTS = [{"layout-id": "us", "description": "English (US)"},
           {"layout-id": "fr", "description": "French"}]
ZONES = {"Europe": ["Paris", "Berlin"], "America": ["New_York", "Toronto"]}
LANGUAGES = [{"language-id": "en", "english-name": "English", "native-name": "English"},
             {"language-id": "fr", "english-name": "French", "native-name": "Français"}]


class Client:
    """The backend's answers, with the backend's own argument checks (fakes.refused)."""

    def __init__(self, answers):
        self.answers = answers
        self.handlers = {}

    def on_event(self, kind, cb):
        self.handlers.setdefault(kind, []).append(cb)

    def call(self, name, *args, done, timeout_s=None):
        bad = fakes.refused(name, args)
        if bad:
            done(False, bad)
            return
        answer = self.answers.get(name, (True, None))
        if callable(answer):
            answer = answer(*args)
        if isinstance(answer, tuple) and len(answer) == 2 and isinstance(answer[0], bool):
            done(*answer)
        else:
            done(True, answer)


class Probe:
    """The start checks as Welcome asks them: a UEFI PC with enough memory and no BitLocker."""

    def uefi(self):
        return True

    def memory_ok(self):
        return True

    def bitlocker(self):
        return []

    def poweroff(self):
        pass


def settle(window, rounds=300):
    """Lets GTK lay the window out and draw it: runs the main loop until it is quiet and sized."""
    ctx = GLib.MainContext.default()
    for _ in range(rounds):
        while ctx.pending():
            ctx.iteration(False)
        if window.get_width() > 0 and window.get_height() > 0:
            break
        time.sleep(0.01)
    for _ in range(30):
        while ctx.pending():
            ctx.iteration(False)
        time.sleep(0.005)


def picture(window, path):
    """Draws the window's widgets to a PNG (the same route the emoji app's screenshot test uses)."""
    paintable = Gtk.WidgetPaintable.new(window)
    snap = Gtk.Snapshot()
    paintable.snapshot(snap, window.get_width(), window.get_height())
    node = snap.to_node()
    if node is None:
        raise RuntimeError("the display backend gave no picture of the window")
    renderer = window.get_native().get_renderer()
    texture = renderer.render_texture(node, None)
    texture.save_to_png(path)


class ScreenshotTest(unittest.TestCase):
    def setUp(self):
        self.folder = os.environ.get("SPARK_SHOT_DIR")
        if not self.folder:
            self.skipTest("SPARK_SHOT_DIR not set")
        if Gtk.init_check() is False:
            self.skipTest("no display")
        os.makedirs(self.folder, exist_ok=True)
        self.tmp = tempfile.mkdtemp(prefix="spark-shots-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(strings.set_language, None)

    def look_environ(self, theme, glitch):
        """A config folder holding this look, so the window and its Look page start in it."""
        base = os.path.join(self.tmp, f"{theme}-{'glitch' if glitch else 'plain'}")
        os.makedirs(os.path.join(base, "spark"), exist_ok=True)
        with open(os.path.join(base, "spark", "appearance.json"), "w", encoding="utf-8") as f:
            json.dump({"theme": theme, "glitch": glitch}, f)
        return {"XDG_CONFIG_HOME": base, "SPARK_APPEARANCE_SYSTEM": os.path.join(base, "none.json")}

    def answers(self):
        """Every backend answer the pages ask for: the disk page's fixtures, plus the rest."""
        disk = test_page_disk.DiskPageTest("answers")
        # the NTFS partition can shrink to 22 GB (GetDeviceSizeLimits); without a minimum it is not offered
        formats = copy.deepcopy(test_page_disk.FORMATS)
        formats["nvme0n1p3"]["min-size"] = 22 * test_page_disk.GB
        answers = disk.answers(formats=formats, shrink={"nvme0n1p3": True})
        log = os.path.join(self.tmp, "anaconda.log")
        with open(log, "w", encoding="utf-8") as f:
            f.write("storage: the install stopped at the partitioner\n")
        answers.update({
            "languages": LANGUAGES,
            "locales": [],
            "set_language": (True, None),
            "keyboard_layouts": LAYOUTS,
            "set_layouts": (True, None),
            "timezones": ZONES,
            "set_timezone": (True, None),
            "guess_username": lambda name: "etest",
            "set_user": (True, None),
            "set_look": (True, None),
            "log_paths": [log],
        })
        return answers

    def build(self, lang, theme, glitch):
        """A window with every page in place, showing Welcome. Returns (app, pages)."""
        strings.set_language(lang)
        environ = self.look_environ(theme, glitch)
        client = Client(self.answers())
        disk = DiskPage()
        done = Done()
        progress = Progress(done)
        review = Review(disk, progress)
        pages = [Welcome(probe=Probe(), pick_path=self.pick_file(), spawn=lambda argv: None,
                         watch=lambda pid, cb: 0),
                 Keyboard(conf_path=os.path.join(self.tmp, "compositor.conf"), reload=lambda: None),
                 Timezone(), disk, Account(), LookPage(environ=environ), review, progress, done]
        app = A.App(client, pages, Failed(), environ=environ)
        app.window.set_default_size(1920, 1080)
        return app, {"disk": disk, "review": review}

    def pick_file(self):
        path = os.path.join(self.tmp, "pick.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"reason": "Graphics: Intel", "image": "sparkos", "ref": "sparkos"}, f)
        return path

    def show(self, app, parts, page):
        """Puts `page` on screen, with the Disk or Review set-up it needs first."""
        if page == "disk":
            disk = parts["disk"]
            app.go(INDEX["disk"])
            disk.disk_checks["nvme0n1"].set_active(True)
            disk.scenario_checks["make-room"].set_active(True)
        elif page == "review":
            disk = parts["disk"]
            disk.enter(app)
            disk.disk_checks["nvme0n1"].set_active(True)
            disk.scenario_checks["whole"].set_active(True)
            app.current = None          # the walk is not checked: the Review page is drawn directly
            app.go(INDEX["review"])
        elif page == "failed":
            app.fail(strings.t("install_failed"), key="install_failed")
        elif page in INDEX:
            app.current = None
            app.go(INDEX[page])

    def test_every_page_in_every_look_and_language(self):
        problems = {}
        shots = []
        for lang in LANGS:
            for theme, glitch in LOOKS:
                for page in PAGES:
                    name = f"{lang}-{theme}-{'glitch' if glitch else 'plain'}-{page}"
                    app, parts = self.build(lang, theme, glitch)
                    try:
                        self.show(app, parts, page)
                        app.window.present()
                        settle(app.window)
                        found = a11y.problems(app.window)
                        if found:
                            problems[name] = found
                        path = os.path.join(self.folder, f"{name}.png")
                        picture(app.window, path)
                        shots.append(path)
                    finally:
                        Gtk.StyleContext.remove_provider_for_display(
                            Gdk.Display.get_default(), app.live._provider)
                        app.window.destroy()
        self.assertEqual(len(shots), len(LANGS) * len(LOOKS) * len(PAGES))
        self.assertEqual(problems, {}, "accessibility problems on screen")


if __name__ == "__main__":
    unittest.main()
