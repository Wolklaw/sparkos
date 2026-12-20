"""Spark Boxes follows the theme and glitch switches: the window CSS, and the reading of the two
appearance files (system, then the user's). Pure checks: the CSS needs no display, and the style
module is skipped without PyGObject.

The glitch-off rule: no channel-slip colour (#ff2e88, #22d8ff, or their rgba forms) in any CSS."""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sparkboxes import palettes  # noqa: E402

try:
    from sparkboxes import style  # noqa: E402
    HAVE_GTK = True
except (ImportError, ValueError):
    HAVE_GTK = False

SLIP_HEX = ('#ff2e88', '#22d8ff', 'rgba(255,46,136', 'rgba(34,216,255')


def look(theme='dark', glitch=True, high_contrast=False):
    return {'theme': theme, 'glitch': glitch, 'high_contrast': high_contrast}


@unittest.skipUnless(HAVE_GTK, 'PyGObject is not installed')
class CssFollowsTheSwitches(unittest.TestCase):

    def test_light_css_uses_the_light_background(self):
        css = style.build(look('light', glitch=True))
        self.assertIn(palettes.LIGHT['BG'], css)

    def test_light_css_has_no_dark_only_background(self):
        css = style.build(look('light', glitch=True)).lower()
        self.assertNotIn(palettes.DARK['BG'], css)

    def test_glitch_off_has_no_slip_colour_in_any_css(self):
        for theme in ('dark', 'light'):
            css = style.build(look(theme, glitch=False)).lower()
            for hex_value in SLIP_HEX:
                with self.subTest(theme=theme, colour=hex_value):
                    self.assertNotIn(hex_value, css)

    def test_glitch_on_keeps_the_slip(self):
        css = style.build(look('dark', glitch=True)).lower()
        self.assertIn('#ff2e88', css)
        self.assertIn('#22d8ff', css)

    def test_default_css_is_dark_with_glitch(self):
        self.assertIn('#ff2e88', style.CSS.lower())


@unittest.skipUnless(HAVE_GTK, 'PyGObject is not installed')
class SwitchesAreRead(unittest.TestCase):

    def test_defaults_are_dark_with_glitch_when_no_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {'XDG_CONFIG_HOME': tmp, 'SPARK_APPEARANCE_SYSTEM': os.path.join(tmp, 'none.json')}
            got = style.read_look(env)
        self.assertEqual(got['theme'], 'dark')
        self.assertTrue(got['glitch'])

    def test_user_file_overrides_the_system_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            system = os.path.join(tmp, 'system.json')
            with open(system, 'w', encoding='utf-8') as f:
                json.dump({'theme': 'dark', 'glitch': False}, f)
            user_dir = os.path.join(tmp, 'conf', 'spark')
            os.makedirs(user_dir)
            with open(os.path.join(user_dir, 'appearance.json'), 'w', encoding='utf-8') as f:
                json.dump({'theme': 'light'}, f)
            env = {'XDG_CONFIG_HOME': os.path.join(tmp, 'conf'), 'SPARK_APPEARANCE_SYSTEM': system}
            got = style.read_look(env)
        self.assertEqual(got['theme'], 'light')
        self.assertFalse(got['glitch'])


if __name__ == '__main__':
    unittest.main()
