"""Spark Bench follows the theme and glitch switches live: the recordings list with a selected
run (graph, trim fields, rename), the compare view, the setup page (before and after the fix) and
the alert fields are checked for colours from another palette (or the channel slip with glitch
off) after each switch.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import unittest

import test_spark_bench as base

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None

SWITCHES = (('light', True), ('light', False), ('dark', False), ('dark', True))


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
@unittest.skipUnless(base.have_display(), 'needs a display')
class LookTest(base.Window):
    def check(self, app, name):
        for theme, glitch in SWITCHES:
            looktest.switch(app.root, theme, glitch)
            app.root.update()
            self.assertEqual(looktest.stale_colours(app.root, theme, glitch), [],
                             (name, theme, glitch))
            looktest.shoot(app.root, f'bench-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_the_watcher_is_running(self):
        app = base.make_app(self)
        from sparkbench import shared_widgets
        self.assertIs(shared_widgets.T._watch_root, app.root)

    def test_recordings_with_a_selected_run(self):
        folder = os.path.join(base.mangohud.steam_dir(), 'benchmark')
        base.stage(folder)
        lib = base.library.Library(base.core.load_settings(), folder)
        lib.import_files([os.path.join(base.PM, n) for n in base.PM_RUNS])
        app = base.make_app(self)
        self.check(app, 'recordings-empty-selection')
        view = app.views['recordings']
        iid = next(i for i, r in view.items.items() if r.id == base.MH_RUNS[0])
        view.tree.selection_set(iid)
        app.root.update()
        self.check(app, 'recordings-selected')
        view._count(view.items[iid], False)
        app.wait_idle()
        self.check(app, 'recordings-excluded')
        app.set_status('Something went wrong', 'pink')
        self.check(app, 'status')

    def test_compare_and_setup(self):
        folder = os.path.join(base.mangohud.steam_dir(), 'benchmark')
        base.stage(folder)
        lib = base.library.Library(base.core.load_settings(), folder)
        lib.import_files([os.path.join(base.PM, n) for n in base.PM_RUNS])
        app = base.make_app(self)
        app.show('compare')
        app.root.update()
        self.check(app, 'compare')
        app.show('setup')
        app.root.update()
        self.check(app, 'setup')
        original = self.views.dialogs.askokcancel
        self.views.dialogs.askokcancel = lambda *a, **k: True
        self.addCleanup(setattr, self.views.dialogs, 'askokcancel', original)
        app.views['setup'].fix()
        app.wait_idle()
        app.wait_idle()
        self.check(app, 'setup-fixed')



for _name in dir(base.Window):          # the window tests run in test_spark_bench.py
    if _name.startswith('test_') and _name not in LookTest.__dict__:
        setattr(LookTest, _name, None)

if __name__ == '__main__':
    unittest.main()
