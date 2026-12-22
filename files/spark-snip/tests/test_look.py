"""Spark Snip follows the theme and glitch switches live: the main window (every mode), the result
window (reading, text, image, empty, error, video), the annotate window, the capture overlay and
the recording bar and frame are checked for colours from another palette (or the channel slip with
glitch off) after each switch. The screenshot, the pen colour swatches and the annotations are
content and are not checked.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import time
import unittest

import test_annotate as base
from sparksnip import core
from sparksnip.core import Monitor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None

SWITCHES = (('light', True), ('light', False), ('dark', False), ('dark', True))


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
@unittest.skipUnless(base._display(), 'needs a display')
class LookTest(unittest.TestCase):
    def setUp(self):
        from sparksnip import app as appmod
        self.app = appmod.App(start_mode=None)
        self.monitor = Monitor('TEST-1', 0, 0, 1920, 1080)
        self.pump()
        self.addCleanup(self._close)

    def _close(self):
        try:
            self.app.root.destroy()
        except Exception:  # noqa: BLE001
            pass

    def pump(self, seconds=0.2):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.app.root.update()
            time.sleep(0.01)

    def content(self):
        """Paths of the pen colour swatches (and the text entry) in the annotate window: content."""
        ed = self.app.editor
        if ed is None:
            return ()
        paths = [str(chip) for box in ed.swatches.values() for chip in box.winfo_children()]
        if ed._entry is not None:           # the text being typed is in the pen colour
            paths.append(str(ed._entry))
        return tuple(paths)

    def check(self, name):
        root = self.app.root
        for theme, glitch in SWITCHES:
            looktest.switch(root, theme, glitch)
            self.pump(0.3)
            found = [f for f in looktest.stale_colours(root, theme, glitch)
                     if not any(f.startswith(p + ' ') for p in self.content())]
            self.assertEqual(found, [], (name, theme, glitch))
            looktest.shoot(root, f'snip-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_the_watcher_is_running(self):
        from sparksnip import shared_widgets
        self.assertIs(shared_widgets.T._watch_root, self.app.root)

    def test_the_main_window_in_every_mode(self):
        for mode in ('text', 'image', 'video'):
            self.app.remember_mode(mode)
            self.app.mode_switch.set(mode) if hasattr(self.app.mode_switch, 'set') else None
            self.app._show_mode()
            self.app._set_status('Ready', 'accent')
            self.check(f'main-{mode}')
        self.app._set_status('Not working', 'pink')
        self.check('main-error')

    def test_the_result_window_in_every_state(self):
        popup = self.app.open_popup(base.canvas(300, 160), self.monitor)
        popup.reading()                          # the scan line, with its two ghosts
        self.pump()
        self.check('popup-reading')
        popup.show_image(None)
        self.check('popup-image')
        popup.show_text(core.OCRResult('Invoice 2041\ndue Friday', 90.0, 'x'), None)
        self.check('popup-text')
        popup.show_text(core.OCRResult('Invoice 2041', 40.0, 'x'), 'no clipboard')
        self.check('popup-text-refused')
        popup.show_empty()
        self.check('popup-empty')
        popup.show_error('It broke', 'Nothing was read')
        popup.say('Saved', 'accent')
        self.check('popup-error')
        popup.close()

    def test_the_result_window_reading_without_glitch_animation(self):
        self.app.glitch.enabled = False          # reduced motion: the note instead of the scan
        popup = self.app.open_popup(base.canvas(300, 160), self.monitor)
        popup.reading()
        self.pump()
        self.check('popup-reading-still')
        popup.close()

    def test_the_annotate_window(self):
        from sparksnip.editor import EditorWindow
        got = []
        ed = EditorWindow(self.app, base.canvas(400, 240), self.monitor,
                          lambda img, action: got.append(action), lambda: got.append(None))
        self.app.editor = ed
        self.pump()
        for tool in ('arrow', 'crop', 'text'):
            ed.set_tool(tool)
            self.check(f'editor-{tool}')
        ed.set_tool('crop')
        v = ed.view
        ed._press(base.Ev(20 * v, 20 * v))
        ed._motion(base.Ev(150 * v, 100 * v))          # the dashed crop frame, mid-drag
        self.check('editor-dragging')
        ed._release(base.Ev(150 * v, 100 * v))
        ed.set_tool('text')
        ed._press(base.Ev(10 * v, 10 * v))             # the text entry on the canvas
        self.assertIsNotNone(ed._entry)
        self.check('editor-text-entry')
        ed._drop_entry()
        ed._close()

    def test_the_capture_overlay(self):
        from sparksnip.overlay import SnipOverlay
        shot = core.sample_image('Invoice 2041 due Friday')
        layout = [Monitor('TEST-1', 0, 0, 800, 500)]
        done = []
        ov = SnipOverlay(self.app, shot, layout, 'image', done.append)
        self.addCleanup(ov.cancel)
        self.pump(0.5)
        screen = ov.screens[0]
        ov.press(screen, 100, 100)
        ov.drag(screen, 400, 300)                      # the frame with its two channels and the size
        self.pump(0.3)
        self.check('overlay-selecting')
        ov.set_mode('video')
        self.check('overlay-video')
        ov.cancel()
        self.pump(0.3)

    def test_the_recording_bar_and_frame(self):
        from sparksnip.windows import RecordBar, RecordFrame
        bar = RecordBar(self.app, (200, 200, 600, 500), self.monitor, 'SOUND', lambda: None)
        frame = RecordFrame(self.app.root, (200, 200, 600, 500))
        self.addCleanup(bar.close)
        self.addCleanup(frame.close)
        self.pump()
        self.check('rec-waiting')
        bar.recording(3.0)
        self.check('rec-on')
        bar.recording(4.0)
        self.check('rec-blink')
        bar.finishing()
        self.check('rec-saving')


if __name__ == '__main__':
    unittest.main()
