"""Spark Media follows the theme and glitch switches live: the photo library and the photo viewer
(with the edit bar and crop), the music library with its tabs and the now-playing bar, the full
player with its queue, the ask-for-a-name and music-folders dialogs are checked for colours from
another palette (or the channel slip with glitch off) after each switch. Pictures, cover art and
video are content and are not checked.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import unittest

from PIL import Image

import test_extras as base
from test_extras import fixtures, gst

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
    def check(self, name, root=None):
        app = self.app
        for theme, glitch in SWITCHES:
            looktest.switch(app.root, theme, glitch)
            self.pump(0.25)
            self.assertEqual(looktest.stale_colours(app.root, theme, glitch), [],
                             (name, theme, glitch))
            looktest.shoot(root or app.root,
                           f'media-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def ogg_songs(self):
        """Three tagged Ogg Vorbis songs (Vorbis encodes here when FLAC does not)."""
        made = []
        for n, (artist, album, title) in enumerate((('Alpha', 'First', 'One'),
                                                    ('Alpha', 'First', 'Two'),
                                                    ('Beta', 'Second', 'Three'))):
            path = os.path.join(self.music, artist, album, f'{n + 1:02d} {title}.ogg')
            os.makedirs(os.path.dirname(path), exist_ok=True)
            # no tags: this machine may lack GStreamer's taginject; names come from the files
            if not gst.available() or not fixtures.encode(gst, path, 3.0):
                raise unittest.SkipTest("needs GStreamer with a Vorbis encoder")
            made.append(path)
        return made

    def test_the_watcher_is_running(self):
        from sparkmedia import shared_widgets
        from sparkmedia.app import App
        self.app = App([], 'photo')
        self.pump(0.3)
        self.assertIs(shared_widgets.T._watch_root, self.app.root)

    def test_the_photo_library_and_viewer(self):
        from sparkmedia.app import App
        pics = os.path.join(self.home, 'Pictures')
        os.makedirs(os.path.join(pics, 'sub'))
        for i, colour in enumerate(('#3de8c8', '#ff4d8d', '#22d8ff')):      # content
            Image.new('RGB', (800, 600), colour).save(os.path.join(pics, f'p{i}.png'))
        self.app = App([pics], 'photo')
        self.pump(1.0)
        self.check('photos')
        self.app.view.selected = 1
        self.app.view._layout()
        self.check('photos-selected')
        self.app.view.activate(1)         # entry 0 is the folder
        self.pump(0.5)
        self.check('viewer')
        view = self.app.view
        from sparkmedia.viewer import PhotoView
        self.assertIsInstance(view, PhotoView)
        view.start_edit()
        self.pump(0.3)
        view.set_ratio('1:1')
        self.pump(0.3)
        self.check('viewer-edit')
        view.cancel_edit()
        view.zoom_to(2.0)
        self.pump(0.3)
        self.check('viewer-zoom')

    def test_the_photo_thumbs_follow_the_switch(self):
        # a transparent picture is drawn on its tile colour; after a switch the thumb must be
        # drawn on the new tile colour too, not on the one it was first cached with
        from sparkmedia import shared_widgets
        from sparkmedia.app import App
        pics = os.path.join(self.home, 'Pictures')
        os.makedirs(pics, exist_ok=True)
        Image.new('RGBA', (400, 300), (0, 0, 0, 0)).save(os.path.join(pics, 'clear.png'))
        self.app = App([pics], 'photo')
        view = self.app.view
        self.assertTrue(self.pump(10, until=lambda: 0 in view.photos))
        T = shared_widgets.T

        def corner():                                   # pixel (0, 0) of the drawn thumb
            return tuple(self.app.root.tk.call(str(view.photos[0]), 'get', 0, 0))

        def hex_rgb(h):
            return tuple(int(h[n:n + 2], 16) for n in (1, 3, 5))

        seen = []
        for theme in ('light', 'dark'):
            looktest.switch(self.app.root, theme, False)
            self.pump(0.3)
            self.assertIn(0, view.photos)
            seen.append(corner())
            self.assertEqual(corner(), hex_rgb(T['tile']), theme)
        self.assertNotEqual(seen[0], seen[1], 'the two palettes must differ in tile colour')

    def test_the_music_library_and_player(self):
        from sparkmedia.app import App
        from sparkmedia.musicview import MusicView
        from sparkmedia.playview import MusicPlayerView
        songs = self.ogg_songs()
        self.app = App([], 'music')
        app = self.app
        self.assertIsInstance(app.view, MusicView)
        self.assertTrue(self.pump(20, until=lambda: not app.scanning()))
        self.pump(0.3)
        view = app.view
        for tab in ('songs', 'albums', 'artists', 'playlists'):
            view._tab(tab)
            self.pump(0.2)
            self.check(f'music-{tab}')
        view._tab('songs')
        view.list.selected = 1
        view.list.redraw()
        self.check('music-selected')
        view._play([songs[0], songs[1], songs[2]])
        self.pump(1.0)
        self.check('music-now-bar')
        app.show_now_playing()
        self.assertIsInstance(app.view, MusicPlayerView)
        self.pump(0.5)
        self.check('player')
        app.go_back()

    def test_the_dialogs(self):
        from sparkmedia.app import App, FoldersDialog, ask_text
        self.app = App([], 'photo')
        app = self.app
        self.pump(0.3)
        dialog = FoldersDialog(app)
        self.pump(0.2)
        self.check('folders', dialog.top)
        dialog.close()
        problems = []

        def inside():
            tops = [w for w in app.root.winfo_children() if w.winfo_class() == 'Toplevel']
            if not tops:
                app.root.after(50, inside)
                return
            try:
                self.check('ask-text', tops[0])
            except AssertionError as exc:
                problems.append(exc)
            tops[0].destroy()

        app.root.after(100, inside)
        ask_text(app, 'Name', 'Name the playlist', 'Road trip')
        self.assertEqual(problems, [])


for _name in dir(base.UITests):          # the window tests run in test_extras.py
    if _name.startswith('test_') and _name not in LookTest.__dict__:
        setattr(LookTest, _name, None)

if __name__ == '__main__':
    unittest.main()
