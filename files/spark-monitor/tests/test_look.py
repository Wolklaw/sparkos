"""Spark Monitor follows the theme and glitch switches live: every tab (the graphs, the lists,
the logs and the system page) and the status line are checked for colours from another
palette (or the channel slip with glitch off) after each switch.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import unittest

import test_spark_monitor as base
from test_spark_monitor import have_display

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None

SWITCHES = (('light', True), ('light', False), ('dark', False), ('dark', True))
TABS = ('apps', 'performance', 'startup', 'details', 'logs', 'system')


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
@unittest.skipUnless(have_display(), 'needs a display')
class LookTest(base.UITests):
    def check(self, app, name):
        for theme, glitch in SWITCHES:
            looktest.switch(app.root, theme, glitch)
            self.pump(app, 0.1)
            self.assertEqual(looktest.stale_colours(app.root, theme, glitch), [],
                             (name, theme, glitch))
            looktest.shoot(app.root,
                           f'monitor-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_the_watcher_is_running(self):
        from sparkmonitor import shared_widgets
        app = self.open(base.Source(self.root))
        self.assertIs(shared_widgets.T._watch_root, app.root)

    def test_every_tab_follows_both_switches(self):
        app = self.open(base.Source(self.root))
        for tab in TABS:
            app.show(tab)
            self.pump(app, 0.4)
            self.check(app, tab)

    def test_status_line(self):
        from sparkmonitor.text import t
        app = self.open(base.Source(self.root))
        app.set_status(t('status.test_data'), 'pink')
        self.pump(app, 0.2)
        self.check(app, 'status')

    def test_fallback_icon_tile_is_fixed_art(self):
        # The fallback app icon is content: same pixels in every theme, and never channel cyan.
        from sparkmonitor import palettes
        from sparkmonitor.ui import Icons

        def rgb(hex_colour):
            return tuple(int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))

        app = self.open(base.Source(self.root))
        keys = [f'app-{n}' for n in range(24)]
        pixels = {}
        for theme, glitch in (('dark', True), ('light', False)):
            looktest.switch(app.root, theme, glitch)
            self.pump(app, 0.1)
            icons = Icons(app.root, 32, lambda name: None)  # a fresh cache reads the theme now
            pixels[(theme, glitch)] = {k: [icons.get(None, k).get(x, y) for x in (0, 4, 16, 31)
                                           for y in (0, 4, 16, 31)] for k in keys}
        self.assertEqual(pixels[('dark', True)], pixels[('light', False)])
        cyan = rgb(palettes.DARK['CH_B'])
        for theme_pixels in pixels.values():
            for tile in theme_pixels.values():
                self.assertNotIn(cyan, tile)


for _name in dir(base.UITests):         # the UI tests run in test_spark_monitor.py
    if _name.startswith('test_') and _name not in LookTest.__dict__:
        setattr(LookTest, _name, None)

if __name__ == '__main__':
    unittest.main()
