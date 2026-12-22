"""Spark Tray follows the theme and glitch switches: the popup CSS and the slip. Pure checks: the
CSS needs no display (the UI module imports GTK, so it is skipped without PyGObject).

The glitch-off rule: no channel-slip colour (#ff2e88, #22d8ff, or their rgba forms) in any CSS."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sparktray import a11y, palettes  # noqa: E402

try:
    from sparktray import ui  # noqa: E402
    HAVE_GTK = True
except (ImportError, ValueError):
    HAVE_GTK = False

SLIP_HEX = ('#ff2e88', '#22d8ff', 'rgba(255,46,136', 'rgba(34,216,255')


@unittest.skipUnless(HAVE_GTK, 'PyGObject is not installed')
class PopupCssFollowsTheSwitches(unittest.TestCase):

    def test_light_css_uses_the_light_background(self):
        css = ui.build(a11y.Settings(theme='light', glitch=True))
        self.assertIn(palettes.LIGHT['BG'], css)

    def test_light_css_has_no_dark_only_background(self):
        css = ui.build(a11y.Settings(theme='light', glitch=True)).lower()
        self.assertNotIn(palettes.DARK['BG'], css)

    def test_glitch_off_has_no_slip_colour_in_any_css(self):
        for theme in ('dark', 'light'):
            css = ui.build(a11y.Settings(theme=theme, glitch=False)).lower()
            for hex_value in SLIP_HEX:
                with self.subTest(theme=theme, colour=hex_value):
                    self.assertNotIn(hex_value, css)

    def test_glitch_on_keeps_the_slip(self):
        css = ui.build(a11y.Settings(theme='dark', glitch=True)).lower()
        self.assertIn('#ff2e88', css)
        self.assertIn('#22d8ff', css)


@unittest.skipUnless(HAVE_GTK, 'PyGObject is not installed')
class LiveOnGtk3(unittest.TestCase):

    def test_live_loads_the_popup_css_at_start(self):
        import tempfile
        from gi.repository import Gdk
        if Gdk.Display.get_default() is None:
            self.skipTest('no display (run under xvfb-run)')
        with tempfile.TemporaryDirectory() as tmp:
            env = {'XDG_CONFIG_HOME': tmp, 'SPARK_APPEARANCE_SYSTEM': os.path.join(tmp, 'none.json')}
            live = a11y.Live(ui.build, environ=env)
            self.assertEqual(live.settings.theme, 'dark')


if __name__ == '__main__':
    unittest.main()
