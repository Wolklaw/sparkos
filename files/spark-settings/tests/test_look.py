"""Spark Settings follows the theme and glitch switches live: every page and dialog is checked
for colours from another palette (or the channel slip with glitch off) after each switch.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
import test_spark_settings as base  # noqa: E402  (sets the fake-tool environment)
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
@unittest.skipUnless(base.have_display(), 'no display')
class LookTest(unittest.TestCase):
    def test_every_window_follows_both_switches(self):
        from sparksettings.app import App
        from sparksettings.pages import SIDEBAR
        from sparksettings.ui import Choice, Dialog
        app = App()
        self.addCleanup(app.root.destroy)
        for key in SIDEBAR:
            app.open_page(key)
            app.idle(3)
        dialog = Dialog(app, 'Title', 'Message', 'OK', 'Cancel', field='text')
        self.addCleanup(lambda: dialog.winfo_exists() and dialog.destroy())
        choice = Choice(app.root, [('One', '1'), ('Two', '2')], '1', lambda v: None, app.font(10))
        choice.pack()
        choice.open = lambda _e=None: None
        app.idle(3)
        for theme, glitch in (('light', True), ('light', False), ('dark', False), ('dark', True)):
            looktest.switch(app.root, theme, glitch)
            app.idle(2)
            self.assertEqual(looktest.stale_colours(app.root, theme, glitch), [], (theme, glitch))
            looktest.shoot(app.root, f'settings-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_the_watcher_is_running(self):
        from sparksettings.app import App
        from sparksettings import shared_widgets
        app = App()
        self.addCleanup(app.root.destroy)
        self.assertIs(shared_widgets.T._watch_root, app.root)


if __name__ == '__main__':
    unittest.main()
