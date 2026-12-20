"""Spark Link follows the theme and glitch switches live: every tab, the pairing prompt, an
incoming offer, the not-running state, the send-a-link window and the unpair question are
checked for colours from another palette (or the channel slip with glitch off) after each switch.
The QR code is content (dark modules on a light tile) and is not checked.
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
    def check(self, name, root=None):
        root = root or self.app.root
        for theme, glitch in SWITCHES:
            looktest.switch(root, theme, glitch)
            self.pump(0.3)
            self.assertEqual(looktest.stale_colours(self.app.root, theme, glitch), [],
                             (name, theme, glitch))
            looktest.shoot(root, f'link-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_the_watcher_is_running(self):
        from sparklink import shared_widgets
        self.assertIs(shared_widgets.T._watch_root, self.app.root)

    def test_every_tab_and_state(self):
        self.check('devices')
        for tab in ('pair', 'features'):
            self.app.show(tab)
            self.pump()
            self.check(tab)
        st = self.ctl.request({'cmd': 'status'})
        st['pairing']['request'] = {'name': 'Pixel 8', 'key': '11AA 22BB 33CC 44DD'}
        self.app.apply_status(st)
        self.pump()
        self.check('pair-request')
        st['pairing'].pop('request')
        st['transfers'].append({'key': 'b:in:12', 'device': 'b' * 32, 'direction': 'in',
                                'name': 'notes.txt', 'size': 1500, 'done': 0,
                                'state': 'waiting', 'reason': '', 'path': ''})
        st['transfers'].append({'key': 'b:in:13', 'device': 'b' * 32, 'direction': 'in',
                                'name': 'bad.txt', 'size': 10, 'done': 0,
                                'state': 'failed', 'reason': 'x', 'path': ''})
        self.app.show('devices')
        self.app.apply_status(st)
        self.pump()
        self.check('offer')
        self.app.say('Something went wrong', error=True)
        self.check('error-line')
        self.app.apply_status(None, running=False)
        self.pump()
        self.check('not-running')

    def test_the_link_window(self):
        dev = self.ctl.status['devices'][0]
        self.app.send_link(dev)
        self.pump(0.3)
        tops = [w for w in self.app.root.winfo_children() if isinstance(w, base.tk.Toplevel)]
        self.assertEqual(len(tops), 1)
        self.check('link-window', tops[0])
        tops[0].destroy()

    def test_the_unpair_question(self):
        """confirm() waits for the window, so the checks run from inside that wait."""
        dev = self.ctl.status['devices'][0]
        problems = []

        def inside():
            tops = [w for w in self.app.root.winfo_children() if isinstance(w, base.tk.Toplevel)]
            try:
                self.assertEqual(len(tops), 1)
                self.check('unpair', tops[0])
            except AssertionError as exc:
                problems.append(exc)
            for top in tops:
                top.destroy()

        self.app.root.after(300, inside)
        self.app.unpair(dev)
        self.assertEqual(problems, [])


for _name in dir(base.Window):          # the window tests run in test_ui.py
    if _name.startswith('test_') and _name not in LookTest.__dict__:
        setattr(LookTest, _name, None)

if __name__ == '__main__':
    unittest.main()
