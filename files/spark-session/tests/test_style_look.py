"""The session windows' CSS follows the theme and glitch switches, and the sign-in screen (the
greeter) reads only the system default, never the user's file. No display needed.

    env -u DISPLAY -u WAYLAND_DISPLAY python3 -m unittest discover -s files/spark-session/tests -p 'test_style_look.py'
"""
import json
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from sparksession import a11y, palettes, style  # noqa: E402

SLIP = ('#ff2e88', '#22d8ff')


class LightGlitchOff(unittest.TestCase):
    def setUp(self):
        self.css = style.build(a11y.Settings(theme='light', glitch=False))

    def test_uses_the_light_background(self):
        self.assertIn(palettes.LIGHT['BG'], self.css)

    def test_no_dark_only_colour_leaks_in(self):
        leaked = [v for k, v in palettes.DARK.items()
                  if v not in palettes.LIGHT.values() and v in self.css]
        self.assertEqual(leaked, [], 'dark palette values in the light CSS')

    def test_no_channel_slip(self):
        for colour in SLIP:
            self.assertNotIn(colour, self.css)
        self.assertIsNone(re.search(r'(box|text)-shadow:[^;}]*transparent', self.css))


class LightGlitchOn(unittest.TestCase):
    def test_slip_is_drawn_with_glitch_on(self):
        css = style.build(a11y.Settings(theme='light', glitch=True))
        for colour in SLIP:
            self.assertIn(colour, css)


class Greeter(unittest.TestCase):
    """The sign-in screen: the system default only. The user's own file is ignored."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.system = os.path.join(self.tmp.name, 'system.json')
        self.user_dir = os.path.join(self.tmp.name, 'home', 'spark')
        os.makedirs(self.user_dir)
        with open(self.system, 'w', encoding='utf-8') as f:
            json.dump({'theme': 'light', 'glitch': False}, f)
        with open(os.path.join(self.user_dir, 'appearance.json'), 'w', encoding='utf-8') as f:
            json.dump({'theme': 'dark', 'glitch': True}, f)

    def test_greeter_reads_the_system_default_only(self):
        env = {'XDG_CONFIG_HOME': os.path.join(self.tmp.name, 'home'),
               'SPARK_APPEARANCE_SYSTEM': self.system}
        got = style.greeter_settings(env)
        self.assertEqual((got.theme, got.glitch), ('light', False))

    def test_a_session_still_reads_the_user_file(self):
        env = {'XDG_CONFIG_HOME': os.path.join(self.tmp.name, 'home'),
               'SPARK_APPEARANCE_SYSTEM': self.system}
        got = a11y.load(env)
        self.assertEqual((got.theme, got.glitch), ('dark', True))


if __name__ == '__main__':
    unittest.main()
