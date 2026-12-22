"""The look: the window asks the backend to write the run copy (Task 7's %post reads it), then
writes the live user file (a11y.Live reloads it). The CSS follows the glitch switch."""

import json
import os
import re
import shutil
import tempfile
import unittest
from unittest import mock

import fakes  # noqa: F401  (sets up sys.path)

from sparkinstall import look
import a11y

SLIP = ("#ff2e88", "#22d8ff")


class FakeClient:
    """Stands in for client.Client: records the call and answers it with `reply`."""

    def __init__(self, reply=(True, None)):
        self.calls = []
        self.reply = reply

    def call(self, name, *args, done):
        self.calls.append((name, args))
        bad = fakes.refused(name, args)
        if bad:
            done(False, bad)
            return
        done(*self.reply)


class Choice(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="spark-look-")
        self.env = {"XDG_CONFIG_HOME": os.path.join(self.tmp, "config")}
        self.user_path = os.path.join(self.tmp, "config", "spark", "appearance.json")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_set_choice_asks_the_backend_then_writes_the_user_file(self):
        os.makedirs(os.path.dirname(self.user_path))
        with open(self.user_path, "w", encoding="utf-8") as f:
            json.dump({"theme": "dark", "glitch": True, "text_scale": 1.25, "high_contrast": True}, f)
        client = FakeClient()
        got = []
        look.set_choice("light", False, client, environ=self.env,
                        done=lambda ok, msg: got.append((ok, msg)))
        self.assertEqual(client.calls, [("set_look", ("light", False))])
        with open(self.user_path, encoding="utf-8") as f:
            user = json.load(f)
        self.assertEqual(user, {"theme": "light", "glitch": False, "text_scale": 1.25,
                                "high_contrast": True})
        self.assertEqual(got, [(True, None)])

    def test_set_choice_creates_the_user_file(self):
        look.set_choice("dark", True, FakeClient(), environ=self.env)
        self.assertEqual(look.choice(environ=self.env), ("dark", True))

    def test_backend_refusal_leaves_the_user_file_alone(self):
        got = []
        look.set_choice("light", False, FakeClient((False, "The install has started.")),
                        environ=self.env, done=lambda ok, msg: got.append((ok, msg)))
        self.assertFalse(os.path.exists(self.user_path))
        self.assertEqual(got, [(False, "The install has started.")])

    def test_set_choice_rejects_unknown_values_before_asking(self):
        client = FakeClient()
        with self.assertRaises(ValueError):
            look.set_choice("neon", True, client, environ=self.env)
        with self.assertRaises(ValueError):
            look.set_choice("dark", "yes", client, environ=self.env)
        self.assertEqual(client.calls, [])
        self.assertFalse(os.path.exists(self.user_path))

    def test_unreadable_user_file_is_not_overwritten(self):
        os.makedirs(os.path.dirname(self.user_path))
        with open(self.user_path, "w", encoding="utf-8") as f:
            json.dump({"theme": "dark", "text_scale": 1.25}, f)
        with mock.patch("builtins.open", side_effect=PermissionError("denied")):
            with self.assertRaises(OSError):
                look._merge(self.user_path, {"theme": "light", "glitch": False})
        with open(self.user_path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"theme": "dark", "text_scale": 1.25})


class RunCopy(unittest.TestCase):
    """The backend's side: write_run is the only writer of the run copy."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="spark-run-")
        self.run_path = os.path.join(self.tmp, "run", "appearance.json")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_write_run_writes_theme_and_glitch(self):
        look.write_run("light", False, run_path=self.run_path)
        with open(self.run_path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"theme": "light", "glitch": False})
        self.assertEqual(os.stat(self.run_path).st_mode & 0o777, 0o644)

    def test_write_run_refuses_bad_values(self):
        for theme, glitch in (("neon", True), ("dark", "yes"), ("dark", 0)):
            with self.assertRaises(ValueError):
                look.write_run(theme, glitch, run_path=self.run_path)
        self.assertFalse(os.path.exists(self.run_path))

    def test_failed_write_keeps_the_old_file_whole(self):
        look.write_run("dark", True, run_path=self.run_path)
        with mock.patch.object(look.json, "dump", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                look.write_run("light", False, run_path=self.run_path)
        with open(self.run_path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"theme": "dark", "glitch": True})
        self.assertEqual(os.listdir(os.path.dirname(self.run_path)), ["appearance.json"])


class Css(unittest.TestCase):
    def test_glitch_off_has_no_channel_slip(self):
        css = look.css(a11y.Settings(theme="dark", glitch=False)).lower()
        for colour in SLIP:
            self.assertNotIn(colour, css)
        for rgba in ("rgba(255,46,136", "rgba(34,216,255"):
            self.assertNotIn(rgba, css)

    def test_glitch_off_light_has_no_channel_slip(self):
        css = look.css(a11y.Settings(theme="light", glitch=False)).lower()
        for colour in SLIP:
            self.assertNotIn(colour, css)

    def test_glitch_on_uses_the_slip_colours(self):
        css = look.css(a11y.Settings(theme="dark", glitch=True)).lower()
        for colour in SLIP:
            self.assertIn(colour, css)

    def test_light_theme_uses_the_light_background(self):
        bg = a11y.palette(a11y.Settings(theme="light"))["BG"]
        self.assertIn(bg.lower(), look.css(a11y.Settings(theme="light")).lower())

    def test_corners_are_sharp(self):
        css = look.css(a11y.Settings())
        radii = re.findall(r"border-radius:\s*([0-9]+)px", css)
        self.assertTrue(radii)
        self.assertTrue(all(int(r) <= 3 for r in radii))


if __name__ == "__main__":
    unittest.main()
