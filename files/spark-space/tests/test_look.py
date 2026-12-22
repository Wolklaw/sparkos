"""Spark Space follows the theme and glitch switches live: the start screen, the results
view, the selection and the dialogs are checked for colours from another palette (or the
channel slip with glitch off) after each switch.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import unittest

import test_ui as base
from test_language import have_display

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None

SWITCHES = (('light', True), ('light', False), ('dark', False), ('dark', True))


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
@unittest.skipUnless(have_display(), 'needs a display')
class LookTest(base.Window):
    def check(self, name):
        for theme, glitch in SWITCHES:
            looktest.switch(self.app.root, theme, glitch)
            self.pump(0.1)
            self.assertEqual(looktest.stale_colours(self.app.root, theme, glitch), [],
                             (name, theme, glitch))
            looktest.shoot(self.app.root,
                           f'space-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_the_watcher_is_running(self):
        from sparkspace import shared_widgets
        self.assertIs(shared_widgets.T._watch_root, self.app.root)

    def test_start_screen(self):
        self.check('start')

    def test_results_and_selection(self):
        r = self.scan()
        self.check('results')
        iid, _node = self.node_named(r, 'videos')
        r.folder_tree.selection_set(iid)
        self.pump(0.8)
        self.check('selected')

    def test_progress_and_dialogs(self):
        from sparkspace import dialogs
        self.app.set_status('status.error', 'pink')
        self.pump(0.2)
        self.check('status')
        top = dialogs._show('info', 'Spark Space', 'Look test', [('OK', True, True)],
                            parent=self.app.root, wait=False)
        self.pump(0.3)
        try:
            self.check('dialog')
        finally:
            top.destroy()  # before tearDown closes the app


for _name in dir(base.Window):          # the window tests run in test_ui.py
    if _name.startswith('test_') and _name not in LookTest.__dict__:
        setattr(LookTest, _name, None)

if __name__ == '__main__':
    unittest.main()
