"""Spark Controller follows the theme and glitch switches live: the window shell (title, mark,
status line, tabs) and the RGB tab are checked for colours from another palette (or the
channel slip with glitch off) after each switch. The device LED colours are content and are
not checked.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import shutil
import sys
import tempfile
import time
import tkinter as tk
import unittest

import support
from test_language import DISPLAY

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None

SWITCHES = (('light', True), ('light', False), ('dark', False), ('dark', True))


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
@unittest.skipUnless(DISPLAY, 'needs a display')
class LookTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='spark-controller-look-')
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.tree = os.path.join(self.dir, 'hwmon')
        support.fake_tree(self.tree)
        os.environ['XDG_CONFIG_HOME'] = os.path.join(self.dir, 'config')
        os.environ['SPARK_CONTROLLER_CONFIG'] = os.path.join(self.dir, 'fans.json')
        self.addCleanup(os.environ.pop, 'SPARK_CONTROLLER_CONFIG', None)

    def make(self, tab):
        from sparkcontroller.app import App
        from sparkcontroller.hwmon import Hwmon
        app = App(Hwmon(self.tree), tab=tab, use_usb=False)
        self.addCleanup(app.close)
        self.pump(app, 0.5)
        return app

    def pump(self, app, seconds):
        end = time.time() + seconds
        while time.time() < end:
            app.root.update()
            time.sleep(0.02)

    def check(self, app, name):
        # the device colour swatches are content: they show the LED colour, whatever the theme
        content = {str(w) for view in app.views.values() for w in getattr(view, 'device_swatches', ())}
        for theme, glitch in SWITCHES:
            looktest.switch(app.root, theme, glitch)
            self.pump(app, 0.1)
            stale = [s for s in looktest.stale_colours(app.root, theme, glitch)
                     if s.split()[0] not in content]
            self.assertEqual(stale, [], (name, theme, glitch))
            looktest.shoot(app.root,
                           f'controller-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_the_watcher_is_running(self):
        from sparkcontroller import shared_widgets
        app = self.make('rgb')
        self.assertIs(shared_widgets.T._watch_root, app.root)

    def test_rgb_tab_follows_both_switches(self):
        app = self.make('rgb')
        self.check(app, 'rgb')

    def test_overview_tab_follows_both_switches(self):
        self.check(self.make('overview'), 'overview')

    def test_fans_tab_follows_both_switches(self):
        self.check(self.make('fans'), 'fans')

    def test_curve_editor_follows_both_switches(self):
        from sparkcontroller.widgets import T
        app = self.make('fans')
        self.check(app, 'curve')
        curve = app.views['fans'].curve
        for theme, glitch in SWITCHES:
            looktest.switch(app.root, theme, glitch)
            self.pump(app, 0.1)
            # the curve is drawn on a canvas, so its items are checked here, not by stale_colours
            allowed = {v.lower() for v in T.values()}
            for item in curve.find_all():
                for opt in ('fill', 'outline'):
                    try:
                        colour = curve.itemcget(item, opt).lower()
                    except tk.TclError:          # this item type has no such option
                        continue
                    if colour and colour != 'transparent':
                        self.assertIn(colour, allowed, (theme, glitch, opt))

    def test_mouse_tab_follows_both_switches(self):
        self.check(self.make('mouse'), 'mouse')

    def test_pads_tab_follows_both_switches(self):
        self.check(self.make('pads'), 'pads')

    def test_drivers_tab_follows_both_switches(self):
        self.check(self.make('drivers'), 'drivers')

    def test_status_line_follows_both_switches(self):
        from sparkcontroller.text import t
        app = self.make('rgb')
        app.set_status(t('status.failed'), 'pink')
        self.pump(app, 0.2)
        self.check(app, 'status')


@unittest.skipUnless(DISPLAY, 'needs a display')
class PaletteKeysTest(unittest.TestCase):
    """Every converted view passes palette keys. A raw colour is refused, not set once."""

    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)

    def test_paint_refuses_a_raw_colour(self):
        from sparkcontroller.viewkit import paint
        label = tk.Label(self.root)
        with self.assertRaises(ValueError):
            paint(label, fg='#ff4d8d')

    def test_status_line_refuses_a_raw_colour(self):
        from sparkcontroller.app import App
        status = tk.Label(self.root)

        class Shell:
            pass
        shell = Shell()
        shell.status, shell.root, shell._status_id = status, self.root, None
        with self.assertRaises(ValueError):
            App.set_status(shell, 'x', '#ff4d8d')


if __name__ == '__main__':
    unittest.main()
