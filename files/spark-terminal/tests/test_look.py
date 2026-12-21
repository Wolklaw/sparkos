"""The terminal follows the theme and glitch switches: the window CSS, the terminal colours and
the light pair's contrast. Pure checks, no display needed for the CSS and the schemes.

The glitch-off rule: no channel-slip colour (#ff2e88, #22d8ff, or their rgba forms) in any CSS."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sparkterminal import core  # noqa: E402

try:
    import gi  # noqa: F401
    from sparkterminal import style  # noqa: E402
    HAVE_GTK = True
except (ImportError, ValueError):
    HAVE_GTK = False

from sparkterminal import a11y  # noqa: E402
from sparkterminal import palettes  # noqa: E402

SLIP_HEX = ('#ff2e88', '#22d8ff', 'rgba(255,46,136', 'rgba(34,216,255')


@unittest.skipUnless(HAVE_GTK, 'PyGObject is not installed')
class CssFollowsTheSwitches(unittest.TestCase):

    def test_app_glitch_off_removes_the_css_slip(self):
        # the terminal's own glitch setting, not only the system switch, drives the window CSS
        try:
            style.set_app_glitch(False)
            css = style.build(a11y.Settings(theme='dark', glitch=True))
        finally:
            style.set_app_glitch(True)
        self.assertEqual(css, style.build(a11y.Settings(theme='dark', glitch=False)))

    def test_light_css_uses_the_light_background(self):
        css = style.build(a11y.Settings(theme='light', glitch=True))
        self.assertIn(palettes.LIGHT['BG'], css)

    def test_light_css_has_no_dark_only_colours(self):
        css = style.build(a11y.Settings(theme='light', glitch=True)).lower()
        self.assertNotIn(palettes.DARK['BG'], css)
        self.assertNotIn(core.chrome('dark', True)['bg'], css)

    def test_high_contrast_css_never_draws_the_slip(self):
        for theme in ('dark', 'light'):
            for glitch in (True, False):
                css = style.build(a11y.Settings(theme=theme, glitch=glitch,
                                                high_contrast=True)).lower()
                for hex_value in SLIP_HEX:
                    with self.subTest(theme=theme, glitch=glitch, colour=hex_value):
                        self.assertNotIn(hex_value, css)

    def test_high_contrast_css_uses_the_high_contrast_palette(self):
        css = style.build(a11y.Settings(theme='dark', glitch=True, high_contrast=True)).lower()
        self.assertIn(palettes.DARK_HC['BG'], css)
        css = style.build(a11y.Settings(theme='light', glitch=True, high_contrast=True)).lower()
        self.assertIn(palettes.LIGHT_HC['BG'], css)

    def test_glitch_off_has_no_slip_colour_in_any_css(self):
        for theme in ('dark', 'light'):
            css = style.build(a11y.Settings(theme=theme, glitch=False)).lower()
            for hex_value in SLIP_HEX:
                with self.subTest(theme=theme, colour=hex_value):
                    self.assertNotIn(hex_value, css)

    def test_glitch_on_dark_keeps_the_slip(self):
        css = style.build(a11y.Settings(theme='dark', glitch=True)).lower()
        self.assertIn('#ff2e88', css)
        self.assertIn('#22d8ff', css)


class SchemesFollowTheTheme(unittest.TestCase):

    def test_scheme_background_foreground_and_cursor_come_from_the_palette(self):
        for theme, pal in (('dark', palettes.DARK), ('light', palettes.LIGHT)):
            s = core.scheme(theme)
            with self.subTest(theme=theme):
                self.assertEqual(s['background'], pal['BG'])
                self.assertEqual(s['foreground'], pal['TEXT'])
                self.assertEqual(s['cursor'], pal['ACCENT'])

    def test_scheme_keeps_sixteen_ansi_colours(self):
        for theme in ('dark', 'light'):
            with self.subTest(theme=theme):
                self.assertEqual(len(core.scheme(theme)['palette']), 16)

    def test_high_contrast_scheme_uses_the_high_contrast_palette(self):
        s = core.scheme('light', high_contrast=True)
        self.assertEqual(s['background'], palettes.LIGHT_HC['BG'])
        self.assertEqual(s['foreground'], palettes.LIGHT_HC['TEXT'])
        self.assertGreaterEqual(a11y.contrast(s['foreground'], s['background']), 7.0)

    def test_chrome_comes_from_the_palette(self):
        for theme, pal in (('dark', palettes.DARK), ('light', palettes.LIGHT)):
            c = core.chrome(theme, glitch=True)
            with self.subTest(theme=theme):
                self.assertEqual(c['bg'], pal['BG'])
                self.assertEqual(c['text'], pal['TEXT'])
                self.assertEqual(c['accent'], pal['ACCENT'])

    def test_chrome_high_contrast_has_no_channel_colours(self):
        for theme in ('dark', 'light'):
            c = core.chrome(theme, glitch=True, high_contrast=True)
            with self.subTest(theme=theme):
                self.assertEqual(c['ch_a'], 'transparent')
                self.assertEqual(c['ch_b'], 'transparent')
                self.assertEqual(c['bg'], palettes.pick(theme, True, True)['BG'])

    def test_light_and_dark_terminal_backgrounds_differ(self):
        self.assertNotEqual(core.scheme('light')['background'], core.scheme('dark')['background'])

    def test_light_foreground_and_background_reach_7_to_1(self):
        light = core.scheme('light')
        self.assertGreaterEqual(a11y.contrast(light['foreground'], light['background']), 7.0)
        self.assertEqual(light['foreground'], palettes.LIGHT['TEXT'])

    def test_chrome_glitch_off_has_no_channel_colours(self):
        for theme in ('dark', 'light'):
            c = core.chrome(theme, glitch=False)
            self.assertEqual(c['ch_a'], 'transparent')
            self.assertEqual(c['ch_b'], 'transparent')

    def test_chrome_glitch_on_keeps_channel_colours(self):
        c = core.chrome('dark', glitch=True)
        self.assertEqual(c['ch_a'], '#ff2e88')
        self.assertEqual(c['ch_b'], '#22d8ff')


if __name__ == '__main__':
    unittest.main()
