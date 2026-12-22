"""Spark Run follows the theme and glitch switches live: the app list, the options and remove
questions, the run-once-or-install page and the error page are checked for colours from another
palette (or the channel slip with glitch off) after each switch.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import unittest

import forge
import test_spark_run as base
from sparkrun import apps

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None

SWITCHES = (('light', True), ('light', False), ('dark', False), ('dark', True))


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
class LookTest(base.WindowTests):
    def check(self, w, name):
        for theme, glitch in SWITCHES:
            looktest.switch(w.root, theme, glitch)
            self.pump(w)
            self.assertEqual(looktest.stale_colours(w.root, theme, glitch), [], (name, theme, glitch))
            looktest.shoot(w.root, f'run-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_list_and_its_questions(self):
        apps.install(self.installer())
        w = self.window()
        w.root.geometry('900x600')
        self.pump(w, lambda: getattr(w.apps[0], 'used', None) is not None)
        w.note('Saved', 'gold')
        w.set_status('Installing', 'gold')
        self.check(w, 'list')
        options = self.ui.OptionsDialog(w, w.apps[0])
        self.pump(w)
        options.say('Something went wrong', 'pink')
        self.check(w, 'options')
        options.cancel()
        confirm = self.ui.ConfirmDialog(w, w.apps[0])
        self.pump(w)
        self.check(w, 'remove')
        confirm.cancel()
        self.assertEqual(self.errors, [])

    def test_chooser_and_error_pages(self):
        w = self.window(file=self.installer())
        w.root.geometry('900x600')
        self.pump(w)
        self.check(w, 'chooser')
        w.root.destroy()
        w = self.window(file=self.write('old.exe', forge.dos_program()))
        self.check(w, 'error')
        self.assertEqual(self.errors, [])

    def test_the_watcher_is_running(self):
        from sparkrun import shared_widgets
        w = self.window()
        self.assertIs(shared_widgets.T._watch_root, w.root)


for _name in dir(base.WindowTests):          # the window tests run in test_spark_run.py
    if _name.startswith('test_') and _name not in LookTest.__dict__:
        setattr(LookTest, _name, None)

if __name__ == '__main__':
    unittest.main()
