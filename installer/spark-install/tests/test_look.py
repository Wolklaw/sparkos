"""The look: the choice is written to the live user file (a11y.Live reloads it) and to the
installer's run copy (Task 7's %post reads it). The CSS follows the glitch switch."""

import json
import os
import re
import shutil
import tempfile
import unittest

import fakes  # noqa: F401  (sets up sys.path)

from sparkinstall import look
import a11y

SLIP = ("#ff2e88", "#22d8ff")


class Choice(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="spark-look-")
        self.env = {"XDG_CONFIG_HOME": os.path.join(self.tmp, "config")}
        self.run_path = os.path.join(self.tmp, "run", "appearance.json")
        self.user_path = os.path.join(self.tmp, "config", "spark", "appearance.json")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_set_choice_writes_both_files(self):
        os.makedirs(os.path.dirname(self.user_path))
        with open(self.user_path, "w", encoding="utf-8") as f:
            json.dump({"theme": "dark", "glitch": True, "text_scale": 1.25, "high_contrast": True}, f)
        look.set_choice("light", False, environ=self.env, run_path=self.run_path)
        with open(self.user_path, encoding="utf-8") as f:
            user = json.load(f)
        self.assertEqual(user, {"theme": "light", "glitch": False, "text_scale": 1.25,
                                "high_contrast": True})
        with open(self.run_path, encoding="utf-8") as f:
            run = json.load(f)
        self.assertEqual(run, {"theme": "light", "glitch": False})

    def test_set_choice_creates_the_user_file(self):
        look.set_choice("dark", True, environ=self.env, run_path=self.run_path)
        self.assertEqual(look.choice(environ=self.env), ("dark", True))

    def test_choice_reads_back_what_was_set(self):
        look.set_choice("light", False, environ=self.env, run_path=self.run_path)
        self.assertEqual(look.choice(environ=self.env), ("light", False))

    def test_set_choice_rejects_unknown_values(self):
        with self.assertRaises(ValueError):
            look.set_choice("neon", True, environ=self.env, run_path=self.run_path)
        with self.assertRaises(ValueError):
            look.set_choice("dark", "yes", environ=self.env, run_path=self.run_path)
        self.assertFalse(os.path.exists(self.user_path))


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
