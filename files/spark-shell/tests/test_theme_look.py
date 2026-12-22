"""The shell's CSS follows the theme and glitch switches: Light is light, and Glitch Off draws no
channel slip. No display needed (build() is a string).

    env -u DISPLAY -u WAYLAND_DISPLAY python3 -m unittest discover -s files/spark-shell/tests -p 'test_theme_look.py'
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from sparkshell import a11y, palettes, password, theme  # noqa: E402

SLIP = ('#ff2e88', '#22d8ff')


def rgba(hex_colour: str, alpha: str) -> str:
    h = hex_colour.lstrip('#')
    channels = ','.join(str(int(h[i:i + 2], 16)) for i in (0, 2, 4))
    return 'rgba(%s,%s)' % (channels, alpha)


class LightGlitchOff(unittest.TestCase):
    def setUp(self):
        self.css = theme.build(a11y.Settings(theme='light', glitch=False))

    def test_uses_the_light_background(self):
        self.assertIn(palettes.LIGHT['BG'], self.css)

    def test_no_dark_only_colour_leaks_in(self):
        leaked = [v for k, v in palettes.DARK.items()
                  if v not in palettes.LIGHT.values() and v in self.css]
        self.assertEqual(leaked, [], 'dark palette values in the light CSS')

    def test_scrim_is_the_light_background_at_078(self):
        self.assertIn(rgba(palettes.LIGHT['BG'], '0.78'), self.css)
        self.assertNotIn('rgba(4,9,11', self.css)

    def test_no_channel_slip(self):
        for colour in SLIP:
            self.assertNotIn(colour, self.css)
        self.assertIsNone(re.search(r'(box|text)-shadow:[^;}]*transparent', self.css))


class LockScrimFollowsTheme(unittest.TestCase):
    def test_light_lock_scrim_is_the_light_background_at_078(self):
        css = password.css(a11y.Settings(theme='light', glitch=True))
        self.assertIn(rgba(palettes.LIGHT['BG'], '0.78'), css)
        self.assertNotIn('rgba(4,9,11', css)

    def test_dark_lock_scrim_is_the_dark_background_at_078(self):
        css = password.css(a11y.Settings(theme='dark', glitch=True))
        self.assertIn(rgba(palettes.DARK['BG'], '0.78'), css)

    def test_high_contrast_lock_scrim_stays_black_in_both_themes(self):
        for theme_name in ('dark', 'light'):
            with self.subTest(theme=theme_name):
                css = password.css(a11y.Settings(theme=theme_name, high_contrast=True))
                self.assertIn('rgba(0,0,0,0.92)', css)

    def test_lock_scrim_matches_the_shell_scrim(self):
        for theme_name in ('dark', 'light'):
            settings = a11y.Settings(theme=theme_name, glitch=True)
            with self.subTest(theme=theme_name):
                shell = theme.build(settings)
                lock = password.css(settings)
                self.assertIn(theme.scrim(a11y.palette(settings), False), shell)
                self.assertIn(theme.scrim(a11y.palette(settings), False), lock)


class LightGlitchOn(unittest.TestCase):
    def test_slip_is_drawn_with_glitch_on(self):
        css = theme.build(a11y.Settings(theme='light', glitch=True))
        for colour in SLIP:
            self.assertIn(colour, css)


if __name__ == '__main__':
    unittest.main()
