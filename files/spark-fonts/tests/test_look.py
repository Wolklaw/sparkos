"""Spark Fonts follows the theme and glitch switches live: the list, the details and preview
pane, the install and Windows dialogs are checked for colours from another palette (or the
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
                           f'fonts-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_the_watcher_is_running(self):
        from sparkfonts import shared_widgets
        self.make()
        self.assertIs(shared_widgets.T._watch_root, self.app.root)

    def test_list_details_and_preview(self):
        self.make()
        self.check('list')
        first = self.app.tree.get_children()[0]
        self.app.tree.selection_set(first)
        self.pump(0.8)
        self.check('details')

    def test_status_and_dialogs(self):
        self.make()
        self.app.set_status('status.error', 'pink')
        self.pump(0.2)
        self.check('status')
        from sparkfonts.winimport import WindowsDialog
        dialog = WindowsDialog(self.app, lambda: ([], ''))
        self.pump(0.3)
        try:
            self.check('windows')
        finally:
            dialog.destroy()  # before tearDown closes the app


for _name in dir(base.Window):          # the window tests run in test_ui.py
    if _name.startswith('test_') and _name not in LookTest.__dict__:
        setattr(LookTest, _name, None)

if __name__ == '__main__':
    unittest.main()
