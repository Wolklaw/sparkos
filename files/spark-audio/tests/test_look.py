"""Spark Audio follows the theme and glitch switches live: every tab is checked for colours
from another palette (or the channel slip with glitch off) after each switch.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import unittest

import test_spark_audio as base

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None

SWITCHES = (('light', True), ('light', False), ('dark', False), ('dark', True))


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
class LookTest(base.Window):
    def test_every_tab_follows_both_switches(self):
        app = self.make()
        app.root.geometry('980x680')
        tabs = [k for k, _ in app._tab_list()]
        self.assertEqual(set(tabs), {'outputs', 'inputs', 'apps', 'eq', 'scarlett'})
        for tab in tabs:
            app.show(tab)
            self.pump(app, 0.3)
        for theme, glitch in SWITCHES:
            for tab in tabs:
                app.show(tab)
                looktest.switch(app.root, theme, glitch)
                self.pump(app, 0.2)
                self.assertEqual(looktest.stale_colours(app.root, theme, glitch), [],
                                 (tab, theme, glitch))
                looktest.shoot(app.root, f'audio-{tab}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_the_watcher_is_running(self):
        from sparkaudio import shared_widgets
        app = self.make()
        self.assertIs(shared_widgets.T._watch_root, app.root)


for _name in dir(base.Window):          # the window tests run in test_spark_audio.py
    if _name.startswith('test_') and _name not in LookTest.__dict__:
        setattr(LookTest, _name, None)

if __name__ == '__main__':
    unittest.main()
