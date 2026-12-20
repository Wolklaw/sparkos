"""Spark Edit follows the theme and glitch switches live: tabs, editor, gutter, syntax colours,
find bar, status bar, menus and the question window are checked for colours from another palette
(or the channel slip with glitch off) after each switch.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import unittest

import test_spark_edit as base       # sets the temp config folders and the reduced-motion flag
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None

SWITCHES = (('light', True), ('light', False), ('dark', False), ('dark', True))


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
@unittest.skipUnless(base.DISPLAY, 'needs a display')
class LookTest(base.TempDir):
    def setUp(self):
        super().setUp()
        from sparkedit.app import App
        self.App = App

    def open(self, files=()):
        app = self.App([(f, 0, 0) for f in files], restore=False)
        if app._poll_id:
            app.root.after_cancel(app._poll_id)
        self.addCleanup(self.close, app)
        app.root.update()
        return app

    @staticmethod
    def close(app):
        try:
            for buf in app.buffers:
                buf.dirty = False
            app.root.destroy()
        except Exception:  # noqa: BLE001
            pass

    def check(self, app, name, switches=SWITCHES):
        for theme, glitch in switches:
            looktest.switch(app.root, theme, glitch)
            app.root.update()
            self.assertEqual(looktest.stale_colours(app.root, theme, glitch), [],
                             (name, theme, glitch))
            looktest.shoot(app.root, f'edit-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_every_window_follows_both_switches(self):
        from sparkedit import shared_widgets
        from sparkedit.ui import ask, menu
        py = self.write('a.py', b'import os\n\ndef main():\n    return "x" + str(12)  # note\n')
        md = self.write('b.md', b'# Title\n\n`code` and [link](http://x)\n')
        app = self.open([py, md])
        app.root.geometry('900x600')
        app.select(app.buffers[0])
        app.find('replace')
        app.findbar.regex.set(True)
        app.findbar.find_entry.insert(0, '(')
        app.findbar._changed()                  # a bad pattern: the error colours
        app.status('Saved', 'accent')
        m = menu(app.root, app.font(9, False))
        m.add_command(label='One')
        m.add_command(label='Two', state='disabled')
        app.root.update()
        self.check(app, 'editor')
        T = shared_widgets.T
        for buf in app.buffers:                 # every buffer, shown or not, follows
            self.assertEqual(buf.text.tag_cget('sx_keyword', 'foreground'), T['accent'])
            self.assertEqual(buf.text.tag_cget('curline', 'background'), T['panel'])

        shown = []

        def inside_dialog():
            shown.append(app.root.winfo_children())
            self.check(app, 'dialog')
            for w in app.root.winfo_children():
                if w.winfo_class() == 'Toplevel':
                    w.destroy()
        app.root.after(300, inside_dialog)
        ask(app, 'Title', 'Something to answer.', [('a', 'Yes', 'primary'), ('b', 'No', 'danger')])
        self.assertTrue(shown, 'the question window was not open during the switches')
        app.close_buffer(app.buffers[1])
        app.close_buffer(app.buffers[0])
        app.new_buffer()
        for buf in list(app.buffers):
            app.close_buffer(buf)
        app.root.update()
        self.check(app, 'start')                  # the start page and its recent list

    def test_the_watcher_is_running(self):
        from sparkedit import shared_widgets
        app = self.open()
        self.assertIs(shared_widgets.T._watch_root, app.root)


if __name__ == '__main__':
    unittest.main()
