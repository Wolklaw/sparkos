"""Spark Welcome follows the theme and glitch switches live: every step and an open dialog are
checked for colours from another palette (or the channel slip with glitch off) after each
switch. Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
import test_spark_welcome as base  # noqa: E402  (sets the test environment)
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None


def have_display() -> bool:
    try:
        import tkinter
        tkinter.Tk().destroy()
        return True
    except Exception:
        return False


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
@unittest.skipUnless(have_display(), 'no display')
class LookTest(unittest.TestCase):
    def setUp(self):
        self.config = tempfile.mkdtemp()
        patches = [
            mock.patch.dict(os.environ, {'XDG_CONFIG_HOME': self.config}),
            mock.patch.object(base.switch, 'source_dirs', return_value=[
                base.make_source(os.path.join(self.config, 'sources'), 'spark-fake',
                                 name='Spark Fake')]),
            mock.patch.object(base.drives, 'STATE', os.path.join(self.config, 'drives.json')),
            mock.patch.object(base.flatpak, 'games_installed', return_value=set()),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        from sparkwelcome.app import App
        self.app = App()
        self.addCleanup(self._close)

    def _close(self):
        if not self.app.closing:
            self.app.ask = False
            self.app.close()

    def pump(self, seconds=0.2):
        end = time.time() + seconds
        while time.time() < end:
            self.app.root.update()
            time.sleep(0.02)

    def test_every_window_follows_both_switches(self):
        from sparkwelcome import PAGES, dialogs
        self.pump()
        for name in PAGES:
            self.app.go(name)
            self.pump(0.15)
        top = dialogs._show('info', 'Title', 'Message', [('OK', 'ok', True)], self.app.root,
                            detail='Detail', cancel_value='ok', wait=False)
        self.addCleanup(lambda: top.winfo_exists() and top.destroy())
        self.app.set_status('Problem', 'pink')
        for theme, glitch in (('light', True), ('light', False), ('dark', False), ('dark', True)):
            looktest.switch(self.app.root, theme, glitch)
            self.pump(0.1)
            self.assertEqual(looktest.stale_colours(self.app.root, theme, glitch), [],
                             (theme, glitch))
            looktest.shoot(self.app.root, f'welcome-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_the_watcher_is_running(self):
        from sparkwelcome import shared_widgets
        self.assertIs(shared_widgets.T._watch_root, self.app.root)


if __name__ == '__main__':
    unittest.main()
