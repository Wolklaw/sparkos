"""Spark Torrent without a window: links, the single-window socket, settings, numbers, and the
libtorrent engine, with a real transfer between two sessions on 127.0.0.1 (no DHT, no LSD, no
UPnP: nothing leaves this PC). Everything is written to temporary folders."""

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
for var in ('XDG_STATE_HOME', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_RUNTIME_DIR'):
    os.environ[var] = tempfile.mkdtemp(prefix=f'spark-torrent-{var.lower()}-')
os.environ['SPARK_LANG'] = os.environ.get('SPARK_LANG', 'en')

from sparktorrent import core, ipc, links  # noqa: E402

try:
    import libtorrent as lt
    from sparktorrent.engine import BadTorrent, Engine
except ImportError:          # the link and socket tests still run without it
    lt = None

HASH = 'c9e15763f722f23e98a29decdfae341b98d53056'
MAGNET = f'magnet:?xt=urn:btih:{HASH}&dn=Some+File&tr=udp%3A%2F%2Ftracker.example%3A80'


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='spark-torrent-test-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)


class Links(Temp):
    def test_magnet(self):
        item = links.classify(MAGNET)
        self.assertEqual(item.kind, 'magnet')
        self.assertEqual(links.magnet_name(MAGNET), 'Some File')
        self.assertEqual(links.magnet_name(f'magnet:?xt=urn:btih:{HASH}'), HASH[:16])

    def test_base32_and_v2(self):
        self.assertEqual(links.classify('magnet:?xt=urn:btih:' + 'A' * 32).kind, 'magnet')
        self.assertEqual(links.classify('magnet:?xt=urn:btmh:1220' + 'a' * 64).kind, 'magnet')

    def test_bad_magnets(self):
        for uri in ('magnet:?dn=nothing', 'magnet:?xt=urn:btih:xyz', 'magnet:'):
            self.assertEqual(links.classify(uri), links.Item('bad', uri, 'no_hash'))

    def test_files(self):
        path = os.path.join(self.tmp, 'a b.torrent')
        with open(path, 'wb') as f:
            f.write(b'd4:infod4:name1:aee')
        self.assertEqual(links.classify(path), links.Item('file', path))
        self.assertEqual(links.classify('file://' + path.replace(' ', '%20')).value, path)
        self.assertEqual(links.classify('a b.torrent', cwd=self.tmp).value, path)
        self.assertEqual(links.classify(path + '.gone').reason, 'missing')
        self.assertEqual(links.classify('https://example.org/x.torrent').reason, 'web')
        self.assertEqual(links.classify('file://elsewhere/x.torrent').reason, 'unknown')
        self.assertEqual(links.classify('ftp://x').reason, 'unknown')

    def test_find_in_text(self):
        self.assertEqual(links.find_in_text(f'look: {MAGNET} thanks'), MAGNET)
        self.assertIsNone(links.find_in_text('no link here'))


class Socket(Temp):
    def test_second_start_hands_over(self):
        path = os.path.join(self.tmp, 's.sock')
        got, ready = [], threading.Event()
        server = ipc.Server(lambda items: (got.extend(items), ready.set()), path)
        self.assertTrue(server.start())
        self.addCleanup(server.stop)
        self.assertFalse(ipc.Server(lambda items: None, path).start())   # already taken
        self.assertTrue(ipc.send([MAGNET, '/x.torrent'], path))
        self.assertTrue(ready.wait(3))
        self.assertEqual(got, [MAGNET, '/x.torrent'])
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_stale_socket(self):
        path = os.path.join(self.tmp, 's.sock')
        first = ipc.Server(lambda items: None, path)
        first.start()
        first.sock.close()                     # a crash: the file stays, nobody listens
        self.assertFalse(ipc.send([], path))
        second = ipc.Server(lambda items: None, path)
        self.assertTrue(second.start())
        second.stop()
        self.assertFalse(os.path.exists(path))


class Settings(Temp):
    def test_clean(self):
        os.makedirs(core.config_dir(), exist_ok=True)
        with open(core.settings_path(), 'w') as f:
            json.dump({'ratio': '7', 'ask': 'yes', 'down_kb': 1024, 'folder': 3}, f)
        s = core.load_settings()
        self.assertEqual((s['ratio'], s['ask'], s['down_kb'], s['folder']), ('1', True, 1024, ''))
        s['ratio'] = 'none'
        core.save_settings(s)
        self.assertEqual(core.load_settings()['ratio'], 'none')
        self.assertIsNone(core.ratio_limit('none'))

    def test_numbers(self):
        self.assertEqual(core.human_size(1536), core.local_units('1.5 KB'))
        self.assertEqual(core.human_rate(100), '')
        self.assertEqual(core.eta(42), '42 s')
        self.assertEqual(core.eta(3 * 3600 + 5 * 60), '3 h 05')
        self.assertEqual(core.eta(None), '')


@unittest.skipIf(lt is None, 'libtorrent is not installed')
class Transfer(Temp):
    """A seeder and a downloader in this process, talking over 127.0.0.1."""

    SETTINGS = dict(core.DEFAULTS, ratio='none')

    def make_torrent(self, files):
        src = os.path.join(self.tmp, 'seed')
        root = os.path.join(src, 'pack')
        for name, size in files.items():
            path = os.path.join(root, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'wb') as f:
                f.write(os.urandom(size))
        fs = lt.file_storage()
        lt.add_files(fs, root if len(files) > 1 else os.path.join(root, next(iter(files))))
        t = lt.create_torrent(fs, 16 * 1024)
        lt.set_piece_hashes(t, os.path.dirname(root) if len(files) > 1 else root)
        path = os.path.join(self.tmp, 'pack.torrent')
        with open(path, 'wb') as f:
            f.write(lt.bencode(t.generate()))
        return path, (src if len(files) > 1 else root)

    def engine(self, name, settings=None):
        eng = Engine(os.path.join(self.tmp, name), settings or self.SETTINGS, test=True)
        return eng

    def run_until(self, engines, test, seconds=30):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            for e in engines:
                e.tick()
            if test():
                return True
            time.sleep(0.1)
        return False

    def transfer(self, files, settings=None):
        path, seed_dir = self.make_torrent(files)
        seeder = self.engine('seeder')
        self.addCleanup(seeder.close)
        tid, new = seeder.add('file', path, seed_dir)
        self.assertTrue(new)
        self.assertTrue(self.run_until([seeder], lambda: seeder.snapshot(tid).state == 'seeding'))
        down = self.engine('down', settings)
        out = os.path.join(self.tmp, 'out')
        self.assertEqual(down.add('file', path, out), (tid, True))
        self.assertEqual(down.add('file', path, out), (tid, False))   # already in the list
        down.handles[tid].connect_peer(('127.0.0.1', seeder.port()))
        return seeder, down, tid, out

    def test_multi_file_transfer_and_restart(self):
        files = {'a.bin': 200_000, 'sub/b.bin': 70_000}
        seeder, down, tid, out = self.transfer(files)
        events = []

        def finished():
            events.extend(down.events)
            return down.snapshot(tid).state == 'seeding'
        self.assertTrue(self.run_until([seeder, down], finished), down.snapshot(tid))
        for name in files:
            with open(os.path.join(out, 'pack', name), 'rb') as a, \
                    open(os.path.join(self.tmp, 'seed', 'pack', name), 'rb') as b:
                self.assertEqual(a.read(), b.read())
        snap = down.snapshot(tid)
        self.assertEqual((snap.size, snap.progress, snap.name), (270_000, 1.0, 'pack'))
        self.assertEqual(down.location(tid), (os.path.join(out, 'pack'), False))

        down.pause(tid)
        down.tick()
        self.assertEqual(down.snapshot(tid).state, 'done')
        down.close()
        self.assertTrue(os.path.exists(os.path.join(self.tmp, 'down', 'torrents', tid + '.resume')))

        again = self.engine('down')
        self.addCleanup(again.close)
        self.assertEqual(list(again.handles), [tid])
        self.assertTrue(self.run_until([again], lambda: again.snapshot(tid).progress == 1.0))
        self.assertEqual(again.snapshot(tid).state, 'done')         # stays paused
        again.remove(tid, delete_files=True)
        again.tick()
        self.assertEqual(again.list(), [])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'down', 'torrents', tid + '.resume')))
        self.assertTrue(self.run_until([again], lambda: not os.path.exists(
            os.path.join(out, 'pack', 'a.bin')), 10))

    def test_single_file_and_ratio_stop(self):
        seeder, down, tid, out = self.transfer({'only.bin': 100_000}, dict(core.DEFAULTS, ratio='0'))
        self.addCleanup(down.close)
        stopped = []

        def done():
            stopped.extend(e for e in down.tick() if e[0] == 'ratio')
            return down.snapshot(tid).state == 'done'
        self.assertTrue(self.run_until([seeder], done), down.snapshot(tid))
        self.assertEqual(stopped, [('ratio', 'only.bin')])
        self.assertEqual(down.location(tid), (os.path.join(out, 'only.bin'), True))
        down.resume(tid)                       # share anyway: the limit no longer stops it
        self.assertTrue(down.meta[tid]['keep_seeding'])
        self.assertTrue(self.run_until([down], lambda: down.snapshot(tid).state == 'seeding'))

    def test_some_files_of_a_torrent_file(self):
        path, seed_dir = self.make_torrent({'a.bin': 120_000, 'b.bin': 90_000, 'c/d.bin': 40_000})
        seeder = self.engine('seeder')
        self.addCleanup(seeder.close)
        tid, _ = seeder.add('file', path, seed_dir)
        self.assertTrue(self.run_until([seeder], lambda: seeder.snapshot(tid).state == 'seeding'))
        peek = seeder.peek('file', path)
        names = [p for p, _s in peek.file_list]
        down = self.engine('down')
        self.addCleanup(down.close)
        out = os.path.join(self.tmp, 'out')
        down.add('file', path, out, wanted=[names.index(os.path.join('pack', 'b.bin'))])
        down.handles[tid].connect_peer(('127.0.0.1', seeder.port()))
        self.assertTrue(self.run_until([seeder, down],
                                       lambda: down.snapshot(tid).state == 'seeding'))
        self.assertEqual(down.snapshot(tid).size, 90_000)
        self.assertTrue(os.path.exists(os.path.join(out, 'pack', 'b.bin')))
        self.assertFalse(os.path.exists(os.path.join(out, 'pack', 'c', 'd.bin')))
        self.assertEqual([f.wanted for f in down.files(tid)],
                         [n == os.path.join('pack', 'b.bin') for n in names])

    def test_a_magnet_waits_for_a_choice(self):
        files = {'a.bin': 150_000, 'b.bin': 60_000}
        path, seed_dir = self.make_torrent(files)
        seeder = self.engine('seeder')
        self.addCleanup(seeder.close)
        tid, _ = seeder.add('file', path, seed_dir)
        self.assertTrue(self.run_until([seeder], lambda: seeder.snapshot(tid).state == 'seeding'))
        down = self.engine('down')
        out = os.path.join(self.tmp, 'out')
        down.add('magnet', f'magnet:?xt=urn:btih:{tid}&dn=pack', out)
        down.handles[tid].connect_peer(('127.0.0.1', seeder.port()))
        events = []

        def listed():
            events.extend(down.tick())
            return down.snapshot(tid).state == 'choose'
        self.assertTrue(self.run_until([seeder], listed), down.snapshot(tid))
        self.assertIn(('choose', tid), events)
        self.assertTrue(down.needs_choice(tid))
        time.sleep(1)                           # nothing is fetched while it waits
        down.tick()
        snap = down.snapshot(tid)
        self.assertEqual((snap.state, snap.size, snap.done), ('choose', 210_000, 0))
        self.assertFalse(os.path.exists(os.path.join(out, 'pack', 'a.bin')))
        self.assertFalse(any(e[0] == 'finished' for e in events + down.tick()))

        # the choice survives a restart
        down.close()
        down = self.engine('down')
        self.addCleanup(down.close)
        self.assertTrue(self.run_until([down], lambda: down.needs_choice(tid), 10))
        names = [f.path for f in down.files(tid)]
        down.choose(tid, [names.index(os.path.join('pack', 'a.bin'))])
        self.assertFalse(down.needs_choice(tid))
        down.handles[tid].connect_peer(('127.0.0.1', seeder.port()))
        self.assertTrue(self.run_until([seeder, down],
                                       lambda: down.snapshot(tid).state == 'seeding'),
                        down.snapshot(tid))
        self.assertEqual(down.snapshot(tid).size, 150_000)
        self.assertFalse(os.path.exists(os.path.join(out, 'pack', 'b.bin')))

    def test_free_space(self):
        self.assertGreater(core.free_space(self.tmp), 0)
        self.assertEqual(core.free_space(os.path.join(self.tmp, 'not', 'yet')),
                         core.free_space(self.tmp))

    def test_magnet_and_bad_input(self):
        eng = self.engine('m')
        self.addCleanup(eng.close)
        peek = eng.peek('magnet', MAGNET)
        self.assertEqual((peek.id, peek.name, peek.size), (HASH, 'Some File', None))
        tid, new = eng.add('magnet', MAGNET, os.path.join(self.tmp, 'out'))
        self.assertEqual((tid, new), (HASH, True))
        self.assertEqual(eng.snapshot(tid).state, 'metadata')
        self.assertEqual(eng.snapshot(tid).size, 0)
        bad = os.path.join(self.tmp, 'bad.torrent')
        with open(bad, 'wb') as f:
            f.write(b'not bencode')
        with self.assertRaises(BadTorrent):
            eng.peek('file', bad)
        with self.assertRaises(BadTorrent):
            eng.add('magnet', 'magnet:?dn=x', self.tmp)


if __name__ == '__main__':
    unittest.main()
