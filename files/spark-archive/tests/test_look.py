"""Spark Archive follows the theme and glitch switches live: the main window (empty, with a
listing, with a result), the password and format questions, and the small job window are
checked for colours from another palette (or the channel slip with glitch off) after each
switch.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import time
import unittest
import zipfile

from test_spark_archive import HAS_DISPLAY, Base, pump

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None

SWITCHES = (('light', True), ('light', False), ('dark', False), ('dark', True))


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
@unittest.skipUnless(HAS_DISPLAY, 'no display (run under xvfb-run)')
class LookTest(Base):
    def setUp(self):
        super().setUp()
        os.environ['XDG_CACHE_HOME'] = self.arc('cache')
        os.environ['XDG_CONFIG_HOME'] = self.arc('config')
        os.environ['XDG_STATE_HOME'] = self.arc('state')
        os.environ['SPARK_ARCHIVE_REDUCED_MOTION'] = '1'
        self.addCleanup(os.environ.pop, 'SPARK_ARCHIVE_REDUCED_MOTION', None)

    def check(self, root, name):
        for theme, glitch in SWITCHES:
            looktest.switch(root, theme, glitch)
            root.update()
            self.assertEqual(looktest.stale_colours(root, theme, glitch), [], (name, theme, glitch))
            looktest.shoot(root, f'archive-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_main_window_follows_both_switches(self):
        from sparkarchive.app import App
        arc = os.path.join(self.dest, 'pics.zip')
        with zipfile.ZipFile(arc, 'w') as zf:
            zf.writestr('pics/a.jpg', 'a' * 3000)
            zf.writestr('pics/deep/b.jpg', 'b')
            zf.writestr('../evil', 'x')           # an unsafe row
        app = App(None)
        try:
            pump(app.root, lambda: app.first_paint is not None, 5)
            self.assertTrue(app.empty.winfo_ismapped())
            self.check(app.root, 'empty')
            app.open(arc)
            self.assertTrue(pump(app.root, lambda: app.listing is not None), 'never listed')
            app._expand_iid('pics')
            app.set_status('status.cancelled', 'gold')
            app._show_result('Something failed', ['  a.jpg: no room', '  b.jpg: no room'],
                             None, error=True)
            app.root.geometry('900x620')
            app.root.update()
            self.check(app.root, 'listing')
            for tag, key in (('unsafe', 'pink'), ('link', 'muted'), ('file', 'text')):
                self.assertEqual(str(app.table.tag_configure(tag, 'foreground')),
                                 looktest.shared_widgets.T[key], tag)
        finally:
            app.root.destroy()

    def test_questions_follow_both_switches(self):
        import tkinter
        from sparkarchive.app import App
        app = App(None)
        seen, failures = [], []

        def inside():
            seen.append(True)
            try:
                self.check(app.root, 'question')
            except AssertionError as exc:        # report after the dialog is closed
                failures.append(exc)
            for w in app.root.winfo_children():
                if isinstance(w, tkinter.Toplevel):
                    w.destroy()
        try:
            pump(app.root, lambda: app.first_paint is not None, 5)
            app.root.after(300, inside)
            self.assertIsNone(app.ask_password('x.7z', True))
            app.root.after(300, inside)
            self.assertIsNone(app.ask_compress(2, 'zip', with_password=True))
            app.root.after(300, inside)
            app.ask_overwrite({'name': 'a', 'path': 'a', 'new_size': 1, 'old_size': 2,
                               'new_mtime': 0, 'old_mtime': 0})
            self.assertEqual(len(seen), 3)
            self.assertEqual(failures, [])
        finally:
            app.root.destroy()

    def test_job_window_follows_both_switches(self):
        from sparkarchive.jobwindow import JobWindow
        bad = os.path.join(self.dest, 'bad.zip')
        with open(bad, 'wb') as f:
            f.write(b'not an archive at all')
        win = JobWindow('extract-here', [bad])
        try:
            pump(win.root, lambda: win.job is None and win.results, 15)
            time.sleep(0.2)
            win.root.update()
            self.assertTrue(win.result_box.winfo_ismapped())
            self.check(win.root, 'job')
        finally:
            win.root.destroy()

    def test_the_watcher_is_running(self):
        from sparkarchive import shared_widgets
        from sparkarchive.app import App
        app = App(None)
        try:
            self.assertIs(shared_widgets.T._watch_root, app.root)
        finally:
            app.root.destroy()


if __name__ == '__main__':
    unittest.main()
