"""Spark Update follows the theme and glitch switches live: every view and the rollback dialog
are checked for colours from another palette (or the channel slip with glitch off) after each
switch. Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
import test_spark_update as base  # noqa: E402  (sets the test environment)
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None

SWITCHES = (('light', True), ('light', False), ('dark', False), ('dark', True))


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
@unittest.skipUnless(base.have_display(), 'needs a display')
class LookTest(unittest.TestCase):
    open = base.UITests.open      # the same fake root and window as the UI tests

    def check_view(self, app, name):
        for theme, glitch in SWITCHES:
            looktest.switch(app.root, theme, glitch)
            app.root.update()
            self.assertEqual(looktest.stale_colours(app.root, theme, glitch), [],
                             (name, theme, glitch))
            looktest.shoot(app.root, f'update-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_every_view_follows_both_switches(self):
        app = self.open('rpm-ostree-staged.json')
        self.check_view(app, 'main')
        for name in ('settings', 'log', 'apps', 'main'):
            app.show(name)
            app.root.update()
            self.check_view(app, name)

    def test_the_dialog_follows_both_switches(self):
        app = self.open('rpm-ostree-none.json')
        app.env = base.Env(None)
        app.on_rollback()
        app.root.update()
        self.assertIsNotNone(app.dialog)
        self.check_view(app, 'dialog')
        app.dialog.answer('cancel')

    def test_the_watcher_is_running(self):
        from sparkupdate import shared_widgets
        app = self.open()
        self.assertIs(shared_widgets.T._watch_root, app.root)


if __name__ == '__main__':
    unittest.main()
