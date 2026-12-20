"""Spark Clock follows the theme and glitch switches live: the four tabs (alarm rows, timers,
stopwatch, world clocks), the ring banner and the alarm editor window are checked for colours
from another palette (or the channel slip with glitch off) after each switch.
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
@unittest.skipUnless(base.have_display(), 'needs a display')
class LookTest(base.Window):
    def check(self, name):
        for theme, glitch in SWITCHES:
            looktest.switch(self.app.root, theme, glitch)
            self.pump(0.1)
            self.assertEqual(looktest.stale_colours(self.app.root, theme, glitch), [],
                             (name, theme, glitch))
            looktest.shoot(self.app.root,
                           f'clock-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_the_watcher_is_running(self):
        from sparkclock import shared_widgets
        self.assertIs(shared_widgets.T._watch_root, self.app.root)

    def test_every_tab_with_rows(self):
        from sparkclock import store
        def add(cfg):
            cfg['alarms'] = [
                store.clean_alarm({'time': '06:45', 'days': [0, 1, 2, 3, 4], 'label': 'Work'}),
                store.clean_alarm({'time': '09:00', 'label': '', 'enabled': False})]

        store.update_config(add)
        self.app.refresh_data(force=True)
        self.app.show('alarms')
        self.pump(0.3)
        self.check('alarms')
        self.app.tabs['timers'].start(300)
        self.app.tabs['timers'].start(90)
        self.app.show('timers')
        self.pump(0.4)
        self.check('timers')
        self.app.show('stopwatch')
        tab = self.app.tabs['stopwatch']
        tab.toggle()
        self.clock['now'] += 12.5
        tab.lap()
        self.pump(0.3)
        self.check('stopwatch')
        self.app.show('world')
        self.pump(0.3)
        self.check('world')
        self.app.flash('Something went wrong', 'pink')
        self.check('flash')

    def test_banner_and_editor_window(self):
        from sparkclock import store
        from sparkclock.editor import AlarmEditor
        now = self.clock['now']
        store.save_service({'pid': os.getpid(), 'beat': now, 'last_tick': now, 'snoozes': [],
                            'ringing': [{'key': 'alarm:abc', 'kind': 'alarm', 'ref': 'abc',
                                         'title': 'Alarm 06:45', 'body': 'Work', 'snooze': 9,
                                         'since': now}]})
        self.app.refresh_data(force=True)
        self.app._banners(now)
        self.pump(0.2)
        self.check('banner')
        editor = AlarmEditor(self.app, None)
        self.addCleanup(editor.close)
        editor.error.config(text='Something went wrong')
        self.pump(0.2)
        self.check('editor')


for _name in dir(base.Window):          # the window tests run in test_ui.py
    if _name.startswith('test_') and _name not in LookTest.__dict__:
        setattr(LookTest, _name, None)

if __name__ == '__main__':
    unittest.main()
