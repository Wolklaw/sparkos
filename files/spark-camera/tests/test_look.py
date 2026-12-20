"""Spark Camera follows the theme and glitch switches live: the camera tab (live picture,
a message on the canvas, a countdown, a recording, the gallery) and the voice tab (the level
meter, a recording, the list) are checked for colours from another palette (or the channel
slip with glitch off) after each switch. The picture itself is content and is not checked.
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
    def check(self, name):
        root = self.app.root
        for theme, glitch in SWITCHES:
            looktest.switch(root, theme, glitch)
            self.pump(0.3)
            self.assertEqual(looktest.stale_colours(root, theme, glitch), [], (name, theme, glitch))
            looktest.shoot(root, f'camera-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_the_camera_tab(self):
        cam = self.app.cam
        self.pump(3, until=lambda: cam.session is not None and cam.session.running)
        for _ in range(20):
            if cam.take_photo():
                break
            self.pump(0.3)
        self.pump(0.5)
        self.check('live')
        cam.show_message('No picture', 'The camera sent nothing')
        self.check('message')
        self.assertEqual(self.errors, [])

    def test_the_camera_tab_counting(self):
        cam = self.app.cam
        self.pump(3, until=lambda: cam.session is not None and cam.session.running)
        self.pump(0.8)
        self.app.settings['countdown'] = 3
        cam.shutter()
        self.assertEqual(cam.state, 'counting')
        self.pump(0.6)
        self.check('counting')
        cam.shutter()
        self.assertEqual(self.errors, [])

    def test_the_camera_tab_recording(self):
        cam = self.app.cam
        self.pump(3, until=lambda: cam.session is not None and cam.session.running)
        self.pump(0.8)
        cam.set_kind('video')
        cam.shutter()
        if cam.state != 'recording':
            self.skipTest('this machine has no video encoder (the recording tests of test_ui.py '
                          'fail the same way here)')
        self.pump(1.0)
        self.check('recording')
        cam.shutter()
        self.pump(10, until=lambda: cam.state == 'idle')
        self.assertEqual(self.errors, [])

    def test_the_voice_tab(self):
        self.app.pick_tab('voice')
        self.pump(1.0)
        self.check('voice')
        self.assertEqual(self.errors, [])

    def test_the_voice_tab_recording(self):
        app = self.app
        app.pick_tab('voice')
        self.pump(1.0)
        v = app.voice
        v.record()
        if v.rec is None:
            self.skipTest('this machine has no audio encoder (the recording tests of test_ui.py '
                          'fail the same way here)')
        self.pump(1.0)
        self.check('voice-recording')
        v.finish()
        self.pump(10, until=lambda: v.rec is None)
        self.check('voice-list')
        self.assertEqual(self.errors, [])

    def test_the_watcher_is_running(self):
        from sparkcamera import shared_widgets
        self.assertIs(shared_widgets.T._watch_root, self.app.root)


for _name in dir(base.Window):          # the window tests run in test_ui.py
    if _name.startswith('test_') and _name not in LookTest.__dict__:
        setattr(LookTest, _name, None)

if __name__ == '__main__':
    unittest.main()
