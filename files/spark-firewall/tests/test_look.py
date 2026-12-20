"""Spark Firewall follows the theme and glitch switches live: the three tabs (zone cards, the
rules and ports lists, the pending-changes bar, a failure message) are checked for colours from
another palette (or the channel slip with glitch off) after each switch.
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
                           f'firewall-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_the_watcher_is_running(self):
        app = self.make(tab='overview')
        from sparkfirewall import shared_widgets
        self.assertIs(shared_widgets.T._watch_root, app.root)

    def test_every_tab_with_a_pending_change_and_a_failure(self):
        app = self.make(tab='overview')
        self.pump(app, 0.6)
        self.check(app, 'overview')
        app.set_service('FedoraWorkstation', 'http', True)
        self.pump(app, 0.2)
        self.check(app, 'overview-pending')
        for tab in ('rules', 'ports'):
            app.show(tab)
            self.pump(app, 0.5)
            self.check(app, tab)
        app.fail = 'INVALID_SERVICE'
        app.changed()
        app.set_status('Something went wrong', 'pink')
        self.pump(app, 0.2)
        self.check(app, 'failed')

    def test_a_stopped_firewall(self):
        app = self.make(base.support.FakeRun(running=False), tab='overview')
        self.pump(app, 0.5)
        self.check(app, 'stopped')


for _name in dir(base.Window):          # the window tests run in test_language.py
    if _name.startswith('test_') and _name not in LookTest.__dict__:
        setattr(LookTest, _name, None)

if __name__ == '__main__':
    unittest.main()
