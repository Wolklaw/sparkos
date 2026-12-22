"""Spark Torrent follows the theme and glitch switches live: the empty list, the list with a
selected torrent and each status line colour, the settings screen, and the add box and the file
box with their file lists are checked for colours from another palette (or the channel slip with
glitch off) after each switch.
Run: python3 -m unittest discover -s tests -v   (needs a display and libtorrent; Xvfb in CI)"""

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
@unittest.skipIf(base.lt is None, 'libtorrent is not installed')
class LookTest(base.Window):
    def check(self, name, root=None):
        for theme, glitch in SWITCHES:
            looktest.switch(self.app.root, theme, glitch)
            self.pump(0.3)
            self.assertEqual(looktest.stale_colours(self.app.root, theme, glitch), [],
                             (name, theme, glitch))
            looktest.shoot(root or self.app.root,
                           f'torrent-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_the_watcher_is_running(self):
        from sparktorrent import shared_widgets
        self.assertIs(shared_widgets.T._watch_root, self.app.root)

    def test_the_list_in_every_state(self):
        self.check('empty')
        path = base.make_torrent(os.path.join(self.tmp, 'Downloads'), 'one.bin', 50_000)
        tid = self.app.add_items([path])[0]
        self.pump(10, until=lambda: self.app.rows[tid].state in ('seeding', 'done'))
        self.check('list')
        for key, colour in (('status.error', 'pink'), ('status.exists', 'gold'),
                            ('status.ratio', 'muted')):
            self.app.set_status(key, colour, name='one.bin')
            self.check(key)

    def test_the_settings_screen(self):
        self.app.show(self.app.settings_screen)
        self.pump()
        self.check('settings')

    def test_the_boxes(self):
        from sparktorrent.app import AddBox
        from sparktorrent.engine import Peek, TorrentFile
        from sparktorrent.files import FilesBox
        files = [('pack/a.bin', 2000), ('pack/sub/b.bin', 3000), ('pack/sub/c.txt', 500)]
        box = AddBox(self.app, Peek('x' * 40, 'pack', 5500, 3, tuple(files)), self.downloads)
        self.pump()
        self.check('add-box', box.top)
        box.picker.free = 1000                 # a nearly full drive: the warning colour
        box.picker.update_summary()
        self.check('add-box-full', box.top)
        box.cancel()
        rows = [TorrentFile(path, size, False, 0) for path, size in files]
        box = FilesBox(self.app, 'pack', rows, self.downloads, True)
        self.pump()
        self.check('files-box', box.top)
        box.cancel()


for _name in dir(base.Window):          # the window tests run in test_ui.py
    if _name.startswith('test_') and _name not in LookTest.__dict__:
        setattr(LookTest, _name, None)

if __name__ == '__main__':
    unittest.main()
