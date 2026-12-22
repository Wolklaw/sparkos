"""Spark Clips follows the theme and glitch switches live: the main window (every service state,
the clip list with a selected card), the trim, vertical and short windows are checked for colours
from another palette (or the channel slip with glitch off) after each switch. Thumbnails are
content and are not checked.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import unittest

import test_ui as base

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None

SWITCHES = (('light', True), ('light', False), ('dark', False), ('dark', True))


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
class LookTest(base.Window):
    def clip(self, name):
        """A real clip when an encoder is here, else a stand-in file (a card with no thumbnail)."""
        try:
            return base.make_clip(name=name, seconds=3)
        except unittest.SkipTest:
            folder = os.path.join(base.core.clips_dir(), 'Test Game')
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, name + '.mp4')
            with open(path, 'wb') as f:
                f.write(b'x' * 2048)
            return path

    def real_clip(self):
        """The trim and vertical windows read the clip's length, so they need a real file."""
        base.make_clip(name='Test Game 2026-11-24 20.00.00', seconds=3)   # skips without an encoder
        self.app.refresh_library(force=True)
        self.app.select(self.app.clips[0].path)

    def check(self, name):
        root = self.app.root
        for theme, glitch in SWITCHES:
            looktest.switch(root, theme, glitch)
            self.pump(0.3)
            self.assertEqual(looktest.stale_colours(root, theme, glitch), [], (name, theme, glitch))
            looktest.shoot(root, f'clips-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_the_watcher_is_running(self):
        from sparkclips import shared_widgets
        self.assertIs(shared_widgets.T._watch_root, self.app.root)

    def test_the_main_window_in_every_state(self):
        app = self.app
        one, two = self.clip('Test Game 2026-11-24 20.00.00'), self.clip('Test Game 2026-11-24 21.00.00')
        app.refresh_library(force=True)
        self.pump(0.5)
        app.select(one)
        app.pick(two)
        for state, extra in (('recording', {}), ('needs_setup', {}),
                             ('error', {'problem': 'no_encoder'}), ('waiting', {'game': None})):
            app.apply_status(dict(base.STATUS, state=state, **extra))
            self.pump(0.2)
            self.check(f'main-{state}')
        app.apply_status(None)
        self.pump(0.2)
        self.check('main-off')
        self.assertEqual(self.errors, [])

    def test_a_memory_warning_follows(self):
        from sparkclips import buffer
        real = buffer.free_bytes
        buffer.free_bytes = lambda _folder: 1_000_000_000
        self.addCleanup(setattr, buffer, 'free_bytes', real)
        self.app.change(seconds=300, bitrate=60)
        self.check('memory')
        from sparkclips.shared_widgets import T
        self.assertEqual(self.app.memory.cget('fg'), T['gold'])

    def test_the_trim_window(self):
        self.real_clip()      # skipped, said so, where the machine has no x264enc or openh264enc
        self.app.trim()
        self.pump(0.3)
        self.assertIsNotNone(self.app.trim_window)
        self.check('trim')
        self.app.trim_window.destroy()

    def test_the_vertical_window(self):
        self.real_clip()      # skipped, said so, where the machine has no x264enc or openh264enc
        self.app.vertical()
        self.pump(0.3)
        self.assertIsNotNone(self.app.vertical_window)
        self.check('vertical')
        self.app.vertical_window.destroy()

    def test_the_short_window(self):
        one, two = self.clip('Test Game 2026-11-24 20.00.00'), self.clip('Test Game 2026-11-24 21.00.00')
        self.app.refresh_library(force=True)
        self.pump(0.3)
        self.app.select(one)
        self.app.pick(two)
        self.app.make_short()
        self.pump(0.5)
        self.assertIsNotNone(self.app.short_window)
        self.check('short')
        self.app.short_window.destroy()


for _name in dir(base.Window):          # the window tests run in test_ui.py
    if _name.startswith('test_') and _name not in LookTest.__dict__:
        setattr(LookTest, _name, None)

if __name__ == '__main__':
    unittest.main()
