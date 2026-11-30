"""The window, under a display (Xvfb in CI): add a .torrent whose files are already here (it
checks and shares), pause, resume, show in folder, settings, a pasted magnet, a link handed
over by a later start, bad links, and removing with and without the files. The engine runs in
test mode (127.0.0.1, no DHT, no LSD, no UPnP); everything is written to temporary folders,
the dialogs are answered by the test and "show in folder" is recorded, not run."""

import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
for var in ('XDG_STATE_HOME', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_RUNTIME_DIR'):
    os.environ[var] = tempfile.mkdtemp(prefix=f'spark-torrent-{var.lower()}-')
os.environ['SPARK_TORRENT_REDUCED_MOTION'] = '1'

try:
    import libtorrent as lt
except ImportError:
    lt = None

MAGNET = 'magnet:?xt=urn:btih:c9e15763f722f23e98a29decdfae341b98d53056&dn=Some+File'


def have_display() -> bool:
    return bool(os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'))


def make_torrent(folder: str, name: str, size: int) -> str:
    """A one-file torrent whose data sits in folder (so adding it there means it is done)."""
    os.makedirs(folder, exist_ok=True)
    data = os.path.join(folder, name)
    with open(data, 'wb') as f:
        f.write(os.urandom(size))
    fs = lt.file_storage()
    lt.add_files(fs, data)
    ct = lt.create_torrent(fs, 16 * 1024)
    lt.set_piece_hashes(ct, folder)
    path = os.path.join(os.path.dirname(folder), name + '.torrent')
    with open(path, 'wb') as f:
        f.write(lt.bencode(ct.generate()))
    return path


@unittest.skipUnless(have_display(), "needs a display")
@unittest.skipIf(lt is None, "libtorrent is not installed")
class Window(unittest.TestCase):
    def setUp(self):
        from sparktorrent import core
        from sparktorrent.app import App
        from sparktorrent.engine import Engine
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='spark-torrent-ui-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        os.environ['XDG_CONFIG_HOME'] = os.path.join(self.tmp, 'config')   # fresh settings
        self.downloads = os.path.join(self.tmp, 'Downloads')
        self.opened, self.asked, self.errors, self.told, self.boxes = [], [], [], [], []
        self.answer = True
        self.add_answer = self.downloads
        self.picked, self.pick_answer = [], None
        self.clip = ''
        engine = Engine(os.path.join(self.tmp, 'data'), dict(core.DEFAULTS), test=True)
        self.app = App(engine=engine, opener=lambda argv: self.opened.append(argv) or True,
                       confirm_add=self._confirm, ask=self._ask, pick_files=self._pick,
                       tell=lambda *a, **k: self.told.append(a),
                       error=lambda *a, **k: self.errors.append(a),
                       clipboard=lambda: self.clip)
        self.addCleanup(self.app.close)
        self.app.root.geometry('1100x600')
        self.pump()

    def _confirm(self, app, peek, folder):
        self.boxes.append(peek)
        return None if self.add_answer is None else (self.add_answer, None)

    def _pick(self, app, name, files, folder, first):
        self.picked.append((name, [f.path for f in files], first))
        return self.pick_answer

    def _ask(self, title, message, **kw):
        self.asked.append(message)
        return self.answer

    def pump(self, seconds: float = 0.3, until=None):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.app.root.update()
            if until is not None and until():
                return
            time.sleep(0.01)

    def row(self, tid):
        return self.app.list_screen.tree.item(tid, 'values')

    def test_empty_state(self):
        ls = self.app.list_screen
        self.assertEqual(ls.shown, 'empty')
        self.assertTrue(ls.empty.winfo_ismapped())
        self.assertFalse(ls.b_pause.enabled)

    def test_add_a_torrent_pause_resume_show_remove(self):
        app, ls = self.app, self.app.list_screen
        path = make_torrent(os.path.join(self.tmp, 'Downloads'), 'disk image.iso', 300_000)
        ids = app.add_items([path])
        self.assertEqual(len(ids), 1)
        tid = ids[0]
        self.assertEqual(self.boxes[0].name, 'disk image.iso')
        self.assertEqual(self.boxes[0].size, 300_000)
        self.assertEqual(ls.shown, 'table')
        self.assertEqual(ls.selected(), tid)
        # the files are already there: it checks them and then shares (or is done)
        self.pump(15, until=lambda: app.rows[tid].state in ('seeding', 'done'))
        self.assertIn(app.rows[tid].state, ('seeding', 'done'))
        from sparktorrent.core import pct
        self.assertEqual(self.row(tid)[2], pct(1.0))

        # the same torrent again: no second row, no second box
        self.assertEqual(app.add_items([path]), [tid])
        self.assertEqual(len(self.boxes), 1)
        self.assertEqual(len(ls.tree.get_children()), 1)

        app.pause(tid)
        # a paused download that has every piece reads "Done"
        self.pump(3, until=lambda: app.rows[tid].state in ('paused', 'done'))
        self.assertIn(app.rows[tid].state, ('paused', 'done'))
        self.assertTrue(ls.b_resume.enabled)
        self.assertFalse(ls.b_pause.enabled)
        app.resume(tid)
        self.pump(5, until=lambda: app.rows[tid].state not in ('paused', 'done'))
        self.assertEqual(app.rows[tid].state, 'seeding')

        app.show_in_folder(tid)
        from sparktorrent.app import show_command
        self.assertEqual(self.opened[-1],
                         show_command(os.path.join(self.downloads, 'disk image.iso'), True))

        self.answer = False                                   # "No" keeps it
        self.assertFalse(app.remove(tid))
        self.assertIn(tid, app.rows)
        self.answer = True
        self.assertTrue(app.remove(tid))
        self.assertNotIn(tid, app.rows)
        self.assertTrue(os.path.exists(os.path.join(self.downloads, 'disk image.iso')))
        self.assertEqual(ls.shown, 'empty')

    def test_remove_and_delete_files(self):
        app = self.app
        path = make_torrent(os.path.join(self.tmp, 'Downloads'), 'old.bin', 50_000)
        tid = app.add_items([path])[0]
        self.pump(10, until=lambda: app.rows[tid].state in ('seeding', 'done'))
        self.assertIn(app.rows[tid].state, ('seeding', 'done'))
        self.assertTrue(app.remove(tid, delete_files=True))
        from sparktorrent.text import t
        self.assertEqual(self.asked[-1], t('delete.ask', name='old.bin'))
        data = os.path.join(self.downloads, 'old.bin')
        self.pump(5, until=lambda: not os.path.exists(data))
        self.assertFalse(os.path.exists(data))

    def test_cancel_in_the_add_box_adds_nothing(self):
        self.add_answer = None
        self.clip = 'look: ' + MAGNET
        self.app.paste()
        self.assertEqual(len(self.boxes), 1)
        self.assertEqual(self.boxes[0].name, 'Some File')
        self.assertIsNone(self.boxes[0].size)
        self.assertEqual(self.app.rows, {})

    def test_pasted_magnet_waits_for_the_file_list(self):
        self.clip = MAGNET
        self.app.paste()
        self.assertEqual(len(self.app.rows), 1)
        snap = next(iter(self.app.rows.values()))
        self.assertEqual(snap.state, 'metadata')
        self.assertEqual(snap.name, 'Some File')

    def test_the_file_box_and_the_add_box(self):
        from sparktorrent.app import AddBox
        from sparktorrent.engine import Peek
        from sparktorrent.files import FilePicker
        files = [('pack/a.bin', 2000), ('pack/sub/b.bin', 3000), ('pack/sub/c.txt', 500)]
        picker = FilePicker(self.app.root, self.app, files, [True] * 3, self.tmp)
        self.assertEqual(picker.wanted(), [0, 1, 2])
        picker.toggle('d/pack/sub')
        self.assertEqual(picker.wanted(), [0])
        self.assertTrue(picker.tree.item('d/pack', 'text').startswith('[-]'))
        picker.query.set('txt')
        picker._search()
        self.assertEqual(picker.shown, [2])
        picker.set_shown(True)
        self.assertEqual(picker.wanted(), [0, 2])
        picker.free = 1000                     # a nearly full drive
        picker.update_summary()
        self.assertFalse(picker.ok())
        picker.set_shown(False)
        picker.toggle('f0')
        picker.toggle('f0')
        self.assertFalse(picker.ok())          # nothing chosen
        picker.destroy()

        box = AddBox(self.app, Peek('x' * 40, 'pack', 5500, 3, tuple(files)), self.downloads)
        self.assertIsNotNone(box.picker)
        box.picker.toggle('f1')
        box.ok()
        self.assertEqual(box.result, (self.downloads, [0, 2]))
        big = AddBox(self.app, Peek('y' * 40, 'huge', 1 << 60, 1, (('huge', 1 << 60),)),
                     self.downloads)
        self.assertFalse(big.fits())
        self.assertFalse(big.b_ok.enabled)
        big.ok()                               # refused: it stays open
        self.assertIsNone(big.result)
        big.cancel()

        from sparktorrent.engine import TorrentFile
        from sparktorrent.files import FilesBox
        rows = [TorrentFile(path, size, False, 0) for path, size in files]
        for first in (True, False):            # the real box the FILES button opens
            box = FilesBox(self.app, 'pack', rows, self.downloads, first)
            self.assertEqual(box.b_ok.enabled, first)
            box.picker.toggle('f1')
            box.ok()
            self.assertEqual(box.result, [0, 2] if first else [1])

    def test_files_button_follows_the_selection(self):
        app, ls = self.app, self.app.list_screen
        path = make_torrent(os.path.join(self.tmp, 'Downloads'), 'one.bin', 50_000)
        tid = app.add_items([path])[0]
        self.assertTrue(ls.b_files.enabled)
        self.pick_answer = [0]
        self.assertTrue(app.choose_files(tid))
        self.assertEqual(self.picked[-1], ('one.bin', ['one.bin'], False))
        self.clip = MAGNET
        app.paste()
        mag = next(s.id for s in app.rows.values() if s.state == 'metadata')
        ls.select(mag)
        self.assertFalse(ls.b_files.enabled)   # no file list yet

    def test_nothing_to_paste(self):
        self.clip = 'just some words'
        self.app.paste()
        self.assertEqual(len(self.told), 1)
        self.assertEqual(self.boxes, [])

    def test_bad_links_say_why(self):
        from sparktorrent.text import t
        junk = os.path.join(self.tmp, 'junk.torrent')
        with open(junk, 'wb') as f:
            f.write(b'not a torrent')
        self.app.add_items(['https://example.org/x.torrent', 'magnet:?dn=nothing', junk,
                            os.path.join(self.tmp, 'missing.torrent')])
        messages = [e[1] for e in self.errors]
        self.assertEqual(len(messages), 4)
        self.assertEqual(messages[0], t('bad.web', value='https://example.org/x.torrent'))
        self.assertEqual(messages[2], t('bad.torrent'))
        self.assertEqual(self.app.rows, {})

    def test_a_later_start_hands_its_link_over(self):
        self.app.receive([MAGNET])
        self.pump(2, until=lambda: self.app.rows)
        self.assertEqual(len(self.app.rows), 1)

    def test_ask_off_skips_the_box(self):
        from sparktorrent import core
        self.app.change_settings(ask=False, folder=self.downloads)
        self.app.add_items([MAGNET])
        self.assertEqual(self.boxes, [])
        snap = next(iter(self.app.rows.values()))
        self.assertEqual(snap.folder, self.downloads)
        self.assertFalse(core.load_settings()['ask'])

    def test_settings_screen(self):
        from sparktorrent import core
        app, s = self.app, self.app.settings_screen
        app.show(s)
        self.pump()
        self.assertIs(app.screen, s)
        s.ratio.set('2', fire=True)
        s.down.set('1024', fire=True)
        s.ask.set(False, fire=True)
        saved = core.load_settings()
        self.assertEqual((saved['ratio'], saved['down_kb'], saved['ask']), ('2', 1024, False))
        self.assertEqual(app.engine.limit, 2.0)
        s.default_folder()
        self.assertEqual(core.load_settings()['folder'], '')
        app.show(app.list_screen)
        self.assertIs(app.screen, app.list_screen)


if __name__ == '__main__':
    unittest.main()
