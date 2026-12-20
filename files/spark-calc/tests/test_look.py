"""Spark Calc follows the theme and glitch switches live: every mode, the history panel and the
keys (idle, hovered, disabled) are checked for colours from another palette (or the channel slip
with glitch off) after each switch.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import unittest

import test_app as base          # sets the temp config folders and the reduced-motion flag
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
@unittest.skipUnless(base.DISPLAY, 'needs a display')
class LookTest(unittest.TestCase):
    def open(self, mode):
        from sparkcalc.app import App
        app = App(mode)
        self.addCleanup(app.close)
        app.root.update()
        return app

    def test_every_mode_follows_both_switches(self):
        app = self.open('standard')
        app.root.geometry('700x640')
        app.history = [{'expr': '1+2', 'result': '3', 'mode': 'standard'}]
        app._fill_history()
        app.press('ins:7')
        app.press('eq')
        app.set_status('Copied', 'gold')
        for mode in ('standard', 'scientific', 'programmer'):
            app.set_mode(mode)
            app.root.update()
            hovered = app.pad.keys[0]
            hovered.hover = True            # the channel-slip outline of a hovered key
            hovered.draw()
            app.pad.keys[1].set_enabled(False)
            for theme, glitch in (('light', True), ('light', False), ('dark', False),
                                  ('dark', True)):
                looktest.switch(app.root, theme, glitch)
                app.root.update()
                self.assertEqual(looktest.stale_colours(app.root, theme, glitch), [],
                                 (mode, theme, glitch))
                looktest.shoot(app.root, f'calc-{mode}-{theme}-{"glitch" if glitch else "calm"}.png')
            hovered.hover = False
            app.pad.keys[1].set_enabled(True)

    def test_the_watcher_is_running(self):
        from sparkcalc import shared_widgets
        app = self.open('standard')
        self.assertIs(shared_widgets.T._watch_root, app.root)


if __name__ == '__main__':
    unittest.main()
