"""The shell's CSS follows the theme and glitch switches: Light is light, and Glitch Off draws no
channel slip. No display needed (build() is a string).

    env -u DISPLAY -u WAYLAND_DISPLAY python3 -m unittest discover -s files/spark-shell/tests -p 'test_theme_look.py'
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from sparkshell import a11y, palettes, theme  # noqa: E402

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


class LightGlitchOn(unittest.TestCase):
    def test_slip_is_drawn_with_glitch_on(self):
        css = theme.build(a11y.Settings(theme='light', glitch=True))
        for colour in SLIP:
            self.assertIn(colour, css)


if __name__ == '__main__':
    unittest.main()
