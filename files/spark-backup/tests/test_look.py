"""Spark Backup follows the theme and glitch switches live: the three tabs (tiles, banner,
snapshot list, browse view, settings fields) are checked for colours from another palette (or
the channel slip with glitch off) after each switch.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import unittest

import test_language as base

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None

SWITCHES = (('light', True), ('light', False), ('dark', False), ('dark', True))


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
@unittest.skipUnless(base.DISPLAY, 'needs a display')
class LookTest(base.Window):
    def check(self, app, name):
        for theme, glitch in SWITCHES:
            looktest.switch(app.root, theme, glitch)
            self.pump(app, 0.1)
            self.assertEqual(looktest.stale_colours(app.root, theme, glitch), [],
                             (name, theme, glitch))
            looktest.shoot(app.root,
                           f'backup-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_the_watcher_is_running(self):
        app = self.open('backups')
        try:
            from sparkbackup import shared_widgets
            self.assertIs(shared_widgets.T._watch_root, app.root)
        finally:
            app.close()

    def test_backups_tab(self):
        app = self.open('backups')
        try:
            self.pump(app, 0.5)
            self.check(app, 'backups')
            view = app.views['backups']
            view.say('Something went wrong', 'pink')
            app.set_status('Something went wrong', 'pink')
            self.check(app, 'backups-message')
            view.tree.selection_set(view.tree.get_children()[0])
            self.check(app, 'backups-selected')
        finally:
            app.close()

    def test_browse_and_settings_tabs(self):
        app = self.open('browse')
        try:
            self.pump(app, 0.5)
            view = app.views['browse']
            view.open('2026-11-22_020000')
            self.pump(app, 0.3)
            view.tree.selection_set('0')
            self.check(app, 'browse')
            view.say('Copying', 'gold')
            self.check(app, 'browse-message')
            app.show('settings')
            self.pump(app, 0.3)
            app.views['settings'].tree.selection_set('AAAA-1111')
            self.check(app, 'settings')
            app.views['settings'].say('Not saved', 'pink')
            self.check(app, 'settings-message')
        finally:
            app.close()


for _name in dir(base.Window):          # the window tests run in test_language.py
    if _name.startswith('test_') and _name not in LookTest.__dict__:
        setattr(LookTest, _name, None)

if __name__ == '__main__':
    unittest.main()
