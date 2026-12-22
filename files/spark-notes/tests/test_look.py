"""Spark Notes follows the theme and glitch switches: the window CSS, the note text tags and the
slip. Pure checks: the CSS and the colours need no display (the CSS module imports GTK, so it is
skipped without PyGObject).

The glitch-off rule: no channel-slip colour (#ff2e88, #22d8ff, or their rgba forms) in any CSS."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sparknotes import a11y, core, palettes  # noqa: E402

try:
    from sparknotes import style  # noqa: E402
    HAVE_GTK = True
except (ImportError, ValueError):
    HAVE_GTK = False

SLIP_HEX = ('#ff2e88', '#22d8ff', 'rgba(255,46,136', 'rgba(34,216,255')


class ChromeFollowsTheSwitches(unittest.TestCase):

    def test_light_chrome_uses_the_light_palette(self):
        c = core.chrome(a11y.Settings(theme='light', glitch=True))
        self.assertEqual(c['bg'], palettes.LIGHT['BG'])
        self.assertEqual(c['text'], palettes.LIGHT['TEXT'])

    def test_dark_and_light_chrome_differ(self):
        dark = core.chrome(a11y.Settings(theme='dark', glitch=True))
        light = core.chrome(a11y.Settings(theme='light', glitch=True))
        self.assertNotEqual(dark['bg'], light['bg'])

    def test_glitch_off_chrome_has_no_slip(self):
        c = core.chrome(a11y.Settings(theme='dark', glitch=False))
        self.assertEqual(c['ch_a'], 'transparent')
        self.assertEqual(c['ch_b'], 'transparent')


@unittest.skipUnless(HAVE_GTK, 'PyGObject is not installed')
class CssFollowsTheSwitches(unittest.TestCase):

    def test_light_css_uses_the_light_background(self):
        css = style.build(a11y.Settings(theme='light', glitch=True))
        self.assertIn(palettes.LIGHT['BG'], css)

    def test_light_css_has_no_dark_only_background(self):
        css = style.build(a11y.Settings(theme='light', glitch=True)).lower()
        self.assertNotIn(palettes.DARK['BG'], css)

    def test_glitch_off_has_no_slip_colour_in_any_css(self):
        for theme in ('dark', 'light'):
            css = style.build(a11y.Settings(theme=theme, glitch=False)).lower()
            for hex_value in SLIP_HEX:
                with self.subTest(theme=theme, colour=hex_value):
                    self.assertNotIn(hex_value, css)

    def test_glitch_on_keeps_the_slip(self):
        css = style.build(a11y.Settings(theme='dark', glitch=True)).lower()
        self.assertIn('#ff2e88', css)
        self.assertIn('#22d8ff', css)


if __name__ == '__main__':
    unittest.main()
