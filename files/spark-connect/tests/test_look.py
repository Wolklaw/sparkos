"""Spark Connect follows the theme and glitch switches live: the overview (calm, a machine down
and a failed unit, with sites), a machine's tabs (services, health, tunnel, failover, logs) and
the restart question are checked for colours from another palette (or the channel slip with
glitch off) after each switch.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import tkinter as tk
import unittest

import test_spark_connect as base

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None

SWITCHES = (('light', True), ('light', False), ('dark', False), ('dark', True))


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
@unittest.skipUnless(os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'),
                     'needs a display')
class LookTest(base.UITests):
    def check(self, app, name, shot=None):
        for theme, glitch in SWITCHES:
            looktest.switch(app.root, theme, glitch)
            app.root.update()
            self.assertEqual(looktest.stale_colours(app.root, theme, glitch), [],
                             (name, theme, glitch))
            looktest.shoot(shot or app.root,
                           f'connect-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_the_watcher_is_running(self):
        from sparkconnect import shared_widgets
        app = self.make({'Main server': 'all-fine.json', 'Standby laptop': 'standby-ok.json'})
        self.assertIs(shared_widgets.T._watch_root, app.root)

    def test_the_overview(self):
        app = self.make({'Main server': 'all-fine.json', 'Standby laptop': 'ssh-timeout.stderr',
                         'Living-room PC': 'desktop-in-use.json', 'GD host': 'failed-unit.json'})
        self.load_all(app)
        self.check(app, 'overview')

    def test_a_machine_in_every_tab(self):
        app = self.make({'Main server': 'cloudflared-reconnecting.json',
                         'Standby laptop': 'standby-takeover.json'})
        self.load_all(app)
        for machine in ('Main server', 'Standby laptop'):
            app.open_machine(machine)
            app.root.update()
            view = app.machine_view
            for tab in ('services', 'health', 'tunnel', 'failover', 'logs'):
                if tab == 'failover' and not view.machine.failover:
                    continue
                view.show(tab)
                app.root.update()
                self.check(app, f'{machine.split()[0].lower()}-{tab}')
        app.show_overview()

    def test_the_hostkey_and_error_pages(self):
        app = self.make({'Main server': 'ssh-hostkey-changed.stderr',
                         'Standby laptop': 'ssh-auth.stderr'})
        self.load_all(app)
        app.open_machine('Main server')
        app.root.update()
        self.check(app, 'hostkey')

    def test_the_restart_question(self):
        app = self.make({'Main server': 'cloudflared-reconnecting.json',
                         'Standby laptop': 'standby-ok.json'})
        self.load_all(app)
        app.open_machine('Main server')
        app.root.update()
        problems = []

        def answer():
            tops = [w for w in app.root.winfo_children() if isinstance(w, tk.Toplevel)]
            if not tops:
                app.root.after(50, answer)
                return
            try:
                self.check(app, 'restart-question', tops[0])
            except AssertionError as exc:
                problems.append(exc)
            tops[0].event_generate('<Escape>')

        app.root.after(100, answer)
        app.ask_restart(app.machine('Main server'), 'user', 'cloudflared')
        self.assertEqual(problems, [])


for _name in dir(base.UITests):          # the window tests run in test_spark_connect.py
    if _name.startswith('test_') and _name not in LookTest.__dict__:
        setattr(LookTest, _name, None)

if __name__ == '__main__':
    unittest.main()
