"""Spark Files follows the theme and glitch switches live: the window (list, grid, split with
preview), its menus, tooltip, jobs panel and every dialog are checked for colours from another
palette (or the channel slip with glitch off) after each switch.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
import test_spark_files as base  # noqa: E402  (sets the test environment)
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None

SWITCHES = (('light', True), ('light', False), ('dark', False), ('dark', True))


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
@unittest.skipUnless(base.DISPLAY, 'needs a display')
class LookTest(base.Window):
    """The same app and window as the Window tests, without their test methods."""

    def check(self, name, shoot=None):
        root = self.app.root
        for theme, glitch in SWITCHES:
            looktest.switch(root, theme, glitch)
            self.pump(0.05)
            self.assertEqual(looktest.stale_colours(root, theme, glitch), [],
                             (name, theme, glitch))
            if shoot is not None:
                looktest.shoot(shoot, f'files-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def _test_window_views_menus_and_tips(self):
        import tkinter as tk
        self.check('list', self.w)
        self.app.set_view('grid')
        self.pump(0.2)
        self.check('grid', self.w)
        self.app.set_view('list')
        self.w.toggle_split()
        self.app.settings['preview'] = True
        self.pump(0.2)
        self.pane.view.select_only(self.pane.view.entries[1].path) \
            if hasattr(self.pane.view, 'select_only') else None
        self.check('split', self.w)
        self.w.toggle_split()
        entry = self.pane.view.entries[1]
        self.w.new_tab(self.path('folder/sub'))
        self.pump()
        self.check('tabs', self.w)
        orig = tk.Menu.tk_popup
        tk.Menu.tk_popup = lambda m, x, y, entry='': None
        self.addCleanup(setattr, tk.Menu, 'tk_popup', orig)
        ev = type('E', (), {'x_root': 10, 'y_root': 10})()
        self.app.context_menu(self.pane, ev, [entry])
        self.app.context_menu(self.pane, ev, [])
        self.check('menus')
        self.app.tooltip.show(self.pane.view.canvas, 'A tip')
        self.pump()
        self.check('tooltip')
        self.app.tooltip.hide()

    def _test_jobs_panel_and_dialogs(self):
        from sparkfiles import ui
        from sparkfiles.dialogs import BatchRename, OpenWith, Properties
        from sparkfiles.jobs import ClashDialog
        from sparkfiles.netdialogs import ConnectDialog
        from sparkfiles.ops import Job
        paths = [self.path('folder/a.txt'), self.path('folder/b.txt')]
        self.w.jobs.add(Job('copy', paths[:1], self.path('folder/sub')))
        self.pump(0.3)
        self.check('jobs', self.w)
        job = Job('copy', paths, self.path('folder/sub'))
        asked = ui.Dialog(self.app, self.w, 'Name')
        ui.label(asked.content, 'Prompt', self.app.font(10, False), fg='text').pack()
        entry = ui.entry(asked.content, self.app.font(11, False), width=30)
        entry.pack()
        ui.set_entry_error(entry, True)
        asked.button('Cancel', asked.cancel)
        asked.button('OK', asked.cancel, 'primary')
        dialogs = [Properties(self.app, self.w, paths[:1]),
                   BatchRename(self.app, self.w, paths, lambda *_a: None),
                   OpenWith(self.app, self.w, paths[:1]),
                   ClashDialog(self.app, self.w, job, paths[0], paths[0]),
                   ConnectDialog(self.app, self.w), asked]
        for d in dialogs:
            d.place_and_show()
            self.addCleanup(lambda d=d: d.winfo_exists() and d.destroy())
        self.pump(0.3)
        self.check('dialogs', dialogs[0])

    def _test_the_watcher_is_running(self):
        from sparkfiles import shared_widgets
        self.assertIs(shared_widgets.T._watch_root, self.app.root)


for _name in dir(base.Window):          # the inherited tests are the Window class's own
    if _name.startswith('test'):
        setattr(LookTest, _name, None)
for _name in ('test_window_views_menus_and_tips', 'test_jobs_panel_and_dialogs',
              'test_the_watcher_is_running'):
    setattr(LookTest, _name, getattr(LookTest, '_' + _name))


if __name__ == '__main__':
    unittest.main()
