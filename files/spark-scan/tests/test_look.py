"""Spark Scan follows the theme and glitch switches live: the empty window, the preview with a
crop, the pages list with a selected page, the edit bar with its sliders, and the error and
no-scanner states are checked for colours from another palette (or the channel slip with glitch
off) after each switch. The scanned picture itself is content and is not checked.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import unittest

import test_spark_scan as base

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None

SWITCHES = (('light', True), ('light', False), ('dark', False), ('dark', True))


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
@unittest.skipUnless(base.have_display(), 'needs a display (xvfb-run)')
class LookTest(base.WindowTests):
    def check(self, name):
        root = self.app.root
        for theme, glitch in SWITCHES:
            looktest.switch(root, theme, glitch)
            self.app.root.update()
            self.assertEqual(looktest.stale_colours(root, theme, glitch), [],
                             (name, theme, glitch))
            looktest.shoot(root, f'scan-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_the_watcher_is_running(self):
        from sparkscan import shared_widgets
        self.assertIs(shared_widgets.T._watch_root, self.app.root)

    def test_preview_crop_and_pages(self):
        app = self.app
        self.ready()
        self.check('empty')
        app.start_preview()
        self.wait(lambda: app.preview is not None and not app.busy)
        app.root.update()
        x0, y0, w, h = app._img_box
        app._press(base.Ev(x0 + 2, y0 + 2))
        app._motion(base.Ev(x0 + w // 2, y0 + h // 2))
        app._release(base.Ev(x0 + w // 2, y0 + h // 2))
        self.check('preview-crop')
        app._set_dpi('150')
        app.start_scan()
        self.wait(lambda: len(app.pages) == 1 and not app.busy)
        self.check('page')
        app.start_scan()
        self.wait(lambda: len(app.pages) == 2 and not app.busy)
        app.select_page(0)
        app.sliders['brightness'].set(30, fire=True)
        app.whiten_toggle.set(True, fire=True)
        self.check('pages-edit')

    def test_error_and_no_scanner(self):
        app = self.app
        self.ready()
        os.environ['FAKE_ERROR'] = 'jammed'
        app.start_scan()
        self.wait(lambda: not app.busy)
        os.environ.pop('FAKE_ERROR')
        self.check('error')
        app.say('Working', 'gold')
        app.set_status('Scanning', 'gold')
        self.check('status')
        os.environ['FAKE_SCANNERS'] = '0'
        app.devices = []
        app.device = ''
        app.device_note.config(text='No scanner')
        self.check('no-scanner')
        os.environ.pop('FAKE_SCANNERS')


for _name in dir(base.WindowTests):          # the window tests run in test_spark_scan.py
    if _name.startswith('test_') and _name not in LookTest.__dict__:
        setattr(LookTest, _name, None)

if __name__ == '__main__':
    unittest.main()
