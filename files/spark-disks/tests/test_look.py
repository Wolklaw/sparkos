"""Spark Disks follows the theme and glitch switches live: every tab and the question window are
checked for colours from another palette (or the channel slip with glitch off) after each switch.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import time
import unittest

import support
from support import FakeBackend, tree

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None

try:
    import tkinter as tk
    tk.Tk().destroy()
    DISPLAY = True
except Exception:  # noqa: BLE001 - no display, or no Tk at all
    DISPLAY = False


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
@unittest.skipUnless(DISPLAY, 'needs a display')
class LookTest(unittest.TestCase):
    def setUp(self):
        os.environ['SPARK_DISKS_REDUCED_MOTION'] = '1'
        self.addCleanup(os.environ.pop, 'SPARK_DISKS_REDUCED_MOTION', None)
        self.backend = FakeBackend()

    def pump(self, app, seconds):
        end = time.time() + seconds
        while time.time() < end:
            app.root.update()
            time.sleep(0.02)

    def open(self):
        from sparkdisks.app import App
        app = App(tab='drives', backend=self.backend, lister=tree)
        self.addCleanup(app.close)
        self.pump(app, 0.5)
        return app

    def test_every_tab_and_dialog_follows_both_switches(self):
        from sparkdisks.dialogs import Ask, Field, _Window
        app = self.open()
        view = app.view('drives')
        end = time.time() + 10
        while not view.tree.exists('/dev/sparksb2') and time.time() < end:
            self.pump(app, 0.05)
        view.tree.selection_set('/dev/sparksb2')      # an enabled row: facts, buttons, a note
        self.pump(app, 0.2)
        app.set_status('Formatting', 'gold')            # a status in a non-default colour
        app.show('health')
        app.show('image')
        app.show('drives')
        spec = Ask('Format', 'Format', [('Device', '/dev/sparksb2')], ['Everything is erased.'],
                   [Field('fs', 'File system', 'choice', [('ext4', 'ext4'), ('NTFS', 'ntfs')],
                          'ext4'),
                    Field('label', 'Label', 'text', default='Spare'),
                    Field('zero', 'Zero', 'check', default=False, hint='Write zeros first')],
                   typed='sparksb2')
        win = _Window(app, spec)
        win.error.config(text='Something went wrong')
        self.addCleanup(lambda: win.winfo_exists() and win.destroy())
        self.pump(app, 0.3)
        for theme, glitch in (('light', True), ('light', False), ('dark', False), ('dark', True)):
            looktest.switch(app.root, theme, glitch)
            self.pump(app, 0.1)
            self.assertEqual(looktest.stale_colours(app.root, theme, glitch), [], (theme, glitch))
            looktest.shoot(app.root, f'disks-{theme}-{"glitch" if glitch else "calm"}.png')
        for tab in ('health', 'image'):
            app.show(tab)
            self.pump(app, 0.3)
            for theme, glitch in (('light', False), ('dark', True)):
                looktest.switch(app.root, theme, glitch)
                self.pump(app, 0.1)
                self.assertEqual(looktest.stale_colours(app.root, theme, glitch), [],
                                 (tab, theme, glitch))

    def test_the_watcher_is_running(self):
        from sparkdisks import shared_widgets
        app = self.open()
        self.assertIs(shared_widgets.T._watch_root, app.root)


if __name__ == '__main__':
    unittest.main()
