"""Spark Welcome tests. Plain unittest:

    python -m unittest discover -s files/spark-welcome/tests -v

Logic tests run anywhere (the folder tests make symlinks and skip that part where the OS
won't). UI tests need a display (on CI: xvfb-run) and open real windows for a few seconds.
Nothing here touches the network or installs anything: flatpak is replaced by a fake.
"""

import glob
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import unittest
from typing import Optional
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(HERE)
sys.path.insert(0, APP_DIR)
for var in ('XDG_STATE_HOME', 'XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME'):
    os.environ[var] = tempfile.mkdtemp(prefix=f'spark-welcome-{var.lower()}-')
os.environ['SPARK_WELCOME_TEST'] = '1'
os.environ['SPARK_WELCOME_REDUCED_MOTION'] = '0'

import sparkwelcome  # noqa: E402
from sparkwelcome import catalog, checks, core, drives, flatpak, strings, switch, windows  # noqa: E402

FROM = strings.t('win.renamed')       # copies that would clash: 'x (from Windows).txt'

logging.getLogger(sparkwelcome.APP_SLUG).addHandler(logging.NullHandler())

FAKE_FLATPAK = r'''
import os, sys, time
log = os.environ['FAKE_FLATPAK_LOG']
with open(log, 'a') as f:
    f.write(' '.join(sys.argv[1:]) + '\n')
args = sys.argv[1:]
if args[0] == 'remotes':
    sys.exit(0)                       # no user remotes yet
if args[0] == 'remote-add':
    sys.exit(0)
if args[0] == 'install':
    app = args[-1]
    if 'Broken' in app:
        print('Looking for matches…', flush=True)
        print('error: No remote refs found for ‘%s’' % app, flush=True)
        sys.exit(1)
    for pct in (5, 40, 100):
        sys.stdout.write('Installing 1/2… ███ %d%%  1.2 MB/s\r' % pct)
        sys.stdout.flush()
        time.sleep(0.05)
    print('\nInstallation complete.')
    sys.exit(0)
sys.exit(3)
'''


def touch(path: str, data: bytes = b'x') -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)
    return path


def make_source(base: str, slug: str, **meta) -> str:
    """An optional Spark app's source folder, as Spark Store ships them."""
    src = os.path.join(base, slug)
    touch(os.path.join(src, 'install.sh'), b'#!/bin/bash\nexit 0\n')
    meta = {'id': f'dev.wolklaw.{slug}', 'name': slug, 'summary': f'{slug} does a thing.',
            'summary_fr': f'{slug} fait une chose.', **meta}
    touch(os.path.join(src, 'spark-app.json'), json.dumps(meta).encode('utf-8'))
    return src


def read(path: str) -> bytes:
    with open(path, 'rb') as f:
        return f.read()


def text_value(text: str):
    return (windows.REG_EXPAND_SZ, (text + '\0').encode('utf-16-le'))


def uuid_bytes(guid: str) -> bytes:
    import uuid
    return uuid.UUID(guid).bytes_le


def make_hive(path: str, key_path: str, values) -> None:
    """A Windows registry file holding one key (key_path, under a root key) with values
    {name: (type, data)}, in the same layout Windows writes."""
    make_hive_keys(path, {key_path: values})


def make_hive_keys(path: str, keys) -> None:
    """A Windows registry file holding several keys {key path: {name: (type, data)}}."""
    import struct
    cells = bytearray(b'hbin' + b'\0' * 28)
    tree: dict = {}
    for key_path, values in keys.items():
        node = tree
        for part in key_path.split('\\'):
            node = node.setdefault(part, ({}, {}))[1]
        parent = tree
        for part in key_path.split('\\')[:-1]:
            parent = parent[part][1]
        parent[key_path.split('\\')[-1]][0].update(values)

    def add(data: bytes) -> int:
        offset, size = len(cells), len(data) + 4
        size += (-size) % 8
        cells.extend(struct.pack('<i', -size) + data + b'\0' * (size - 4 - len(data)))
        return offset

    def nk(name: str, subkeys: Optional[int], n_subkeys: int, value_list: Optional[int],
           n_values: int) -> int:
        raw = bytearray(0x4C)
        raw[0:2] = b'nk'
        struct.pack_into('<H', raw, 2, 0x20)
        struct.pack_into('<I', raw, 0x14, n_subkeys)
        struct.pack_into('<I', raw, 0x1C, subkeys if subkeys is not None else 0xFFFFFFFF)
        struct.pack_into('<I', raw, 0x24, n_values)
        struct.pack_into('<I', raw, 0x28, value_list if value_list is not None else 0xFFFFFFFF)
        struct.pack_into('<H', raw, 0x48, len(name))
        return add(bytes(raw) + name.encode('latin-1'))

    def build(name: str, values, children) -> int:
        value_list = None
        if values:
            offsets = []
            for vname, (vtype, data) in values.items():
                data_cell = add(data)
                offsets.append(add(b'vk' + struct.pack('<HIIIHH', len(vname), len(data),
                                                       data_cell, vtype, 1, 0)
                                   + vname.encode('latin-1')))
            value_list = add(b''.join(struct.pack('<I', o) for o in offsets))
        kids = [build(k, v, c) for k, (v, c) in children.items()]
        sub = None
        if kids:
            sig = b'li' if len(name) % 2 else b'lh'      # both list kinds Windows uses
            sub = add(sig + struct.pack('<H', len(kids)) + b''.join(
                struct.pack('<I', k) + (b'' if sig == b'li' else b'\0' * 4) for k in kids))
        return nk(name, sub, len(kids), value_list, len(values))

    root = build('ROOT', {}, tree)
    header = bytearray(0x1000)
    header[0:4] = b'regf'
    struct.pack_into('<I', header, 0x24, root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(bytes(header) + bytes(cells))


def try_symlink(target: str, link: str) -> bool:
    try:
        os.symlink(target, link, target_is_directory=os.path.isdir(target))
        return True
    except (OSError, NotImplementedError):
        return False


# ─── Catalog ──────────────────────────────────────────────────

class CatalogTests(unittest.TestCase):
    def test_keys_are_named_the_windows_way(self):
        # People coming from Windows know the Windows key; "Meta" is only ever explained once
        for table in (strings.EN, strings.FR):
            self.assertFalse([k for k, v in table.items() if 'Meta+' in v])
            self.assertEqual([k for k, v in table.items() if 'Meta' in v], ['swap.launcher.what'])

    def test_the_list_loads(self):
        cat = catalog.load()
        ids = [e.id for e in cat.launchers]
        # Spark Games does the other launchers: Steam, and RuneLite through Spark Games' Jagex Launcher
        self.assertEqual(ids, ['com.valvesoftware.Steam', 'games.jagex'])
        names = {e.name for e in cat.all()}
        for wanted in ('Discord', 'Signal', 'Telegram', 'Spotify', 'OBS Studio', 'Zoom', 'GIMP',
                       'Krita', 'Kdenlive', 'Blender', 'Bitwarden', 'WhatsApp (web)'):
            self.assertIn(wanted, names)
        for entry in cat.all():
            if entry.games:
                self.assertEqual(entry.id, f'games.{entry.games}')
            elif entry.run:
                self.assertEqual(entry.id, f'run.{entry.run}')
                self.assertIn(entry.run, flatpak.RUN_KEYS)
            elif entry.web:
                self.assertTrue(catalog.WEB_ID.match(entry.id), entry.id)
                self.assertTrue(entry.web.startswith('https://'), entry.id)
            else:
                self.assertTrue(catalog.FLATPAK_ID.match(entry.id), entry.id)
            self.assertTrue(entry.by and entry.blurb, entry.id)
        self.assertEqual(cat.find('org.gimp.GIMP').name, 'GIMP')
        amazon = cat.find('run.amazon-music')
        self.assertEqual((amazon.run, amazon.web), ('amazon-music', ''))
        self.assertEqual(amazon.label(), 'Amazon Music (Windows app, Ultra HD)')
        self.assertEqual(amazon.label('fr'), 'Amazon Music (application Windows, Ultra HD)')
        self.assertIn('Spark Run', amazon.text())
        self.assertIn('Spark Run', amazon.text('fr'))
        self.assertIsNone(cat.find('web.amazon-music'))

    def test_run_apps(self):
        """A Windows app that Spark Run installs: id run.<key> with a matching 'run' key."""
        good = {'id': 'run.amazon-music', 'name': 'A', 'by': 'B', 'blurb': 'C',
                'run': 'amazon-music'}
        self.assertEqual(catalog.parse({'launchers': [good]}).launchers[0].run, 'amazon-music')
        for bad in (dict(good, id='run.other'), dict(good, id='org.a.B'),
                    dict(good, web='https://x.ca')):
            with self.assertRaises(catalog.CatalogError):
                catalog.parse({'launchers': [bad]})

    def test_web_apps(self):
        """Amazon Music has no Linux app: Spark Welcome adds a menu entry for its web player."""
        good = {'id': 'web.amazon-music', 'name': 'Amazon Music', 'by': 'Amazon', 'blurb': 'C',
                'web': 'https://music.amazon.ca'}
        self.assertEqual(catalog.parse({'launchers': [good]}).launchers[0].web,
                         'https://music.amazon.ca')
        for bad in (dict(good, web='http://music.amazon.ca'), dict(good, id='com.amazon.Music'),
                    dict(good, web='https://x.ca" Exec=rm')):
            with self.assertRaises(catalog.CatalogError):
                catalog.parse({'launchers': [bad]})
        data = tempfile.mkdtemp()
        with mock.patch.dict(os.environ, {'XDG_DATA_HOME': data}):
            inst = flatpak.Installer(flatpak=['no-flatpak-here'])
            inst.add('web.amazon-music', 'Amazon Music', 'https://music.amazon.ca')
            self.assertTrue(inst.wait(10))
            inst.poll()
            self.assertEqual(inst.jobs['web.amazon-music'].state, flatpak.DONE)
            entry = read(flatpak.web_entry_path('web.amazon-music')).decode()
            self.assertIn('Name=Amazon Music\n', entry)
            self.assertIn('Exec=xdg-open https://music.amazon.ca\n', entry)
            self.assertIn('web.amazon-music', flatpak.installed_ids(['no-flatpak-here']))

    def test_bad_lists_are_refused(self):
        good = {'id': 'org.example.App', 'name': 'A', 'by': 'B', 'blurb': 'C'}
        with self.assertRaises(catalog.CatalogError):
            catalog.parse({'launchers': [good, dict(good)]})            # listed twice
        with self.assertRaises(catalog.CatalogError):
            catalog.parse({'launchers': [dict(good, id='steam')]})       # not an app id
        with self.assertRaises(catalog.CatalogError):
            catalog.parse({'launchers': [dict(good, by='')]})            # whose app?
        with self.assertRaises(catalog.CatalogError):
            catalog.parse({'launchers': []})
        path = os.path.join(tempfile.mkdtemp(), 'apps.json')
        touch(path, b'{not json')
        with self.assertRaises(catalog.CatalogError):
            catalog.load(path)

    def test_french_falls_back(self):
        entry = catalog.Entry('org.a.B', 'Name', 'Me', 'Blurb', blurb_fr='Texte')
        self.assertEqual(entry.text('fr'), 'Texte')
        self.assertEqual(entry.label('fr'), 'Name')


# ─── Flatpak ──────────────────────────────────────────────────

FAKE_SPARK_RUN = '''
import os, sys
with open(os.environ['FAKE_SPARK_RUN_LOG'], 'a') as f:
    f.write(' '.join(sys.argv[1:]) + '\\n')
key = sys.argv[2]
if key == 'fail':
    sys.stderr.write("spark-run: Couldn't download the installer.\\n")
    sys.exit(1)
print('download: 50%', flush=True)
base = os.environ['XDG_DATA_HOME']
os.makedirs(os.path.join(base, 'applications'), exist_ok=True)
open(os.path.join(base, 'applications', 'dev.wolklaw.SparkRun.app-' + key + '.desktop'), 'w').close()
'''


FAKE_SPARK_GAMES = '''
import os, sys, time
with open(os.environ['FAKE_SPARK_GAMES_LOG'], 'a') as f:
    f.write(' '.join(sys.argv[1:]) + '\\n')
flag, slug = sys.argv[1], sys.argv[2]
if slug == 'slow':
    time.sleep(5)
if flag == '--has-launcher':
    sys.exit(0 if slug == 'jagex' else 1)
if slug == 'fail':
    sys.stderr.write("The installer that was downloaded isn't the right file.\\n")
    sys.exit(1)
'''

RUNELITE = {'id': 'games.jagex', 'games': 'jagex', 'name': 'Old School RuneScape (RuneLite)',
            'by': 'Jagex', 'blurb': 'x'}


class FlatpakTests(unittest.TestCase):
    def test_games_entries(self):
        entry = catalog.parse({'launchers': [RUNELITE]}).launchers[0]
        self.assertEqual((entry.id, entry.games), ('games.jagex', 'jagex'))
        for bad in (dict(RUNELITE, games='other'), dict(RUNELITE, id='com.a.b'),
                    dict(RUNELITE, web='https://x.example')):
            with self.assertRaises(catalog.CatalogError, msg=bad):
                catalog.parse({'launchers': [bad]})
        shipped = [e.id for e in catalog.load().launchers]
        self.assertEqual(shipped[:2], ['com.valvesoftware.Steam', 'games.jagex'])

    def fake_spark_games(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        fake = touch(os.path.join(folder, 'fake_spark_games.py'), FAKE_SPARK_GAMES.encode('utf-8'))
        log_file = os.path.join(folder, 'calls.log')
        env = mock.patch.dict(os.environ, {'FAKE_SPARK_GAMES_LOG': log_file})
        env.start()
        self.addCleanup(env.stop)
        return [sys.executable, fake], log_file

    def test_games_installs_through_spark_games(self):
        cmd, log_file = self.fake_spark_games()
        self.assertEqual(flatpak.games_cmd('jagex'), ['spark-games', '--add-launcher', 'jagex'])
        inst = flatpak.Installer(['no-flatpak-here'], spark_games=cmd)
        inst.add('games.jagex', 'RuneLite', games='jagex')
        inst.add('games.fail', 'Broken', games='fail')
        self.assertTrue(inst.wait(30))
        inst.poll()
        self.assertEqual(inst.jobs['games.jagex'].state, flatpak.DONE)
        self.assertEqual(inst.jobs['games.fail'].state, flatpak.FAILED)
        self.assertIn("isn't the right file", inst.jobs['games.fail'].error)
        self.assertEqual(flatpak.games_installed(['jagex', 'other'], cmd), {'games.jagex'})
        with open(log_file) as f:
            self.assertEqual(f.read().splitlines()[:2], ['--add-launcher jagex', '--add-launcher fail'])

    def test_games_installed_without_spark_games(self):
        self.assertEqual(flatpak.games_installed(['jagex'], ['no-such-program-here']), set())
        cmd, _log = self.fake_spark_games()
        start = time.time()
        self.assertEqual(flatpak.games_installed(['slow'], cmd, timeout=1), set())
        self.assertLess(time.time() - start, 3)

    def test_commands(self):
        self.assertEqual(flatpak.install_cmd('com.valvesoftware.Steam'),
                         ['flatpak', 'install', '--user', '--noninteractive', 'flathub',
                          'com.valvesoftware.Steam'])
        self.assertEqual(flatpak.remote_add_cmd(),
                         ['flatpak', 'remote-add', '--user', '--if-not-exists', 'flathub',
                          'https://dl.flathub.org/repo/flathub.flatpakrepo'])
        self.assertEqual(flatpak.remotes_cmd()[-2:], ['--user', '--columns=name'])

    def test_parsing(self):
        self.assertTrue(flatpak.has_remote('fedora\nflathub\n'))
        self.assertFalse(flatpak.has_remote('flathub-beta\n'))
        self.assertEqual(flatpak.parse_list('org.a.B\ncom.c.D\n\n'), {'org.a.B', 'com.c.D'})
        self.assertEqual(flatpak.parse_progress('Installing 2/5… ████  45%  3.1 MB/s'),
                         (45, (2, 5)))
        self.assertEqual(flatpak.parse_progress('Looking for matches…'), (None, None))
        self.assertEqual(flatpak.error_from(['a', 'error: No remote refs found', '']),
                         'No remote refs found')
        self.assertEqual(flatpak.error_from(['a', 'last words']), 'last words')

    def test_spark_run_apps(self):
        self.assertEqual(flatpak.run_cmd('amazon-music'),
                         ['spark-run', '--get', 'amazon-music', '--no-window'])
        folder = tempfile.mkdtemp()
        fake = touch(os.path.join(folder, 'fake_spark_run.py'), FAKE_SPARK_RUN.encode('utf-8'))
        data = os.path.join(folder, 'data')
        log_file = os.path.join(folder, 'calls.log')
        with mock.patch.dict(os.environ, {'XDG_DATA_HOME': data, 'FAKE_SPARK_RUN_LOG': log_file,
                                          'PYTHONIOENCODING': 'utf-8'}):
            self.assertNotIn('run.amazon-music', flatpak.installed_ids(['no-flatpak-here']))
            inst = flatpak.Installer(['no-flatpak-here'], spark_run=[sys.executable, fake])
            inst.add('run.amazon-music', 'Amazon Music', run='amazon-music')
            self.assertTrue(inst.wait(30))
            inst.poll()
            job = inst.jobs['run.amazon-music']
            self.assertEqual((job.state, job.percent), (flatpak.DONE, 100))
            self.assertIn('run.amazon-music', flatpak.installed_ids(['no-flatpak-here']))
            bad = flatpak.Installer(['no-flatpak-here'], spark_run=[sys.executable, fake])
            bad.add('run.fail', 'Broken', run='fail')
            self.assertTrue(bad.wait(30))
            self.assertEqual(bad.jobs['run.fail'].state, flatpak.FAILED)
            self.assertIn('Couldn', bad.jobs['run.fail'].error)
        with open(log_file) as f:
            self.assertEqual(f.read().splitlines(),
                             ['--get amazon-music --no-window', '--get fail --no-window'])

    def test_optional_spark_apps_install_from_their_source(self):
        self.assertEqual(flatpak.spark_cmd('/usr/share/spark-store/sources/spark-space'),
                         ['bash', '/usr/share/spark-store/sources/spark-space/install.sh',
                          '--user'])
        folder = tempfile.mkdtemp()
        log_file = os.path.join(folder, 'calls.log')
        src = os.path.join(folder, 'spark-good')
        touch(os.path.join(src, 'install.sh'),
              f'echo "$@" >> "{log_file}"\n'.encode('utf-8'))
        bad = touch(os.path.join(folder, 'spark-bad', 'install.sh'),
                    b'echo "no room on the disk" >&2\nexit 1\n')
        # flatpak is never run for them: no Flathub remote is needed
        inst = flatpak.Installer(['no-flatpak-here'])
        inst.add('spark.spark-good', 'Spark Good', source=src)
        inst.add('spark.spark-bad', 'Spark Bad', source=os.path.dirname(bad))
        self.assertTrue(inst.wait(30))
        inst.poll()
        self.assertEqual(inst.jobs['spark.spark-good'].state, flatpak.DONE)
        self.assertEqual(inst.jobs['spark.spark-bad'].state, flatpak.FAILED)
        self.assertIn('no room', inst.jobs['spark.spark-bad'].error)
        self.assertEqual(inst.retry('spark.spark-bad').source, os.path.dirname(bad))
        self.assertTrue(inst.wait(30))
        with open(log_file) as f:
            self.assertEqual(f.read().splitlines(), ['--user'])

    def test_installer_queue(self):
        folder = tempfile.mkdtemp()
        fake = touch(os.path.join(folder, 'fake_flatpak.py'), FAKE_FLATPAK.encode('utf-8'))
        log_file = os.path.join(folder, 'calls.log')
        changes = []
        with mock.patch.dict(os.environ, {'FAKE_FLATPAK_LOG': log_file,
                                          'PYTHONIOENCODING': 'utf-8'}):
            inst = flatpak.Installer([sys.executable, fake], on_change=changes.append)
            inst.add('org.example.Good', 'Good')
            inst.add('org.example.Broken', 'Broken')
            inst.add('org.example.Good', 'Good')                  # already queued: ignored
            deadline = time.time() + 30
            while inst.busy() and time.time() < deadline:
                inst.poll()
                time.sleep(0.05)
            inst.poll()
            self.assertTrue(inst.wait(10))
            self.assertEqual(inst.jobs['org.example.Good'].state, flatpak.DONE)
            broken = inst.jobs['org.example.Broken']
            self.assertEqual(broken.state, flatpak.FAILED)
            self.assertIn('No remote refs found', broken.error)
            self.assertIn(100, [c.percent for c in changes if c.app_id == 'org.example.Good'])
            # retry runs it again, and a new worker starts after the first one ended
            inst.retry('org.example.Broken')
            deadline = time.time() + 30
            while inst.busy() and time.time() < deadline:
                time.sleep(0.05)
            self.assertEqual(inst.jobs['org.example.Broken'].state, flatpak.FAILED)
        with open(log_file) as f:
            calls = f.read().splitlines()
        self.assertEqual(sum(1 for c in calls if c.startswith('remote-add')), 1)
        self.assertEqual(calls[0], 'remotes --user --columns=name')
        self.assertIn('install --user --noninteractive flathub org.example.Good', calls)
        self.assertEqual(sum(1 for c in calls if c.startswith('install')), 3)


# ─── Files from Windows ───────────────────────────────────────

LSBLK = json.dumps({"blockdevices": [
    {"name": "nvme0n1", "path": "/dev/nvme0n1", "fstype": None, "label": None,
     "mountpoint": None, "size": 1000204886016, "children": [
         {"name": "nvme0n1p1", "path": "/dev/nvme0n1p1", "fstype": "vfat", "label": None,
          "mountpoint": "/boot/efi", "size": 104857600},
         {"name": "nvme0n1p3", "path": "/dev/nvme0n1p3", "fstype": "ntfs", "label": "Windows",
          "mountpoint": None, "size": 500000000000},
         {"name": "nvme0n1p4", "path": "/dev/nvme0n1p4", "fstype": "BitLocker", "label": None,
          "mountpoint": None, "size": 200000000000}]},
    {"name": "sda", "fstype": None, "children": [
        {"name": "sda1", "fstype": "ntfs", "label": "Games", "mountpoint": "/run/media/u/Games",
         "size": "2000000000000"}]}]})


class WindowsTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='spark-welcome-test-')

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_partitions(self):
        parts = windows.parse_lsblk(LSBLK)
        self.assertEqual([p.name for p in parts], ['nvme0n1p3', 'nvme0n1p4', 'sda1'])
        self.assertFalse(parts[0].locked)
        self.assertTrue(parts[1].locked)
        self.assertEqual(parts[2].path, '/dev/sda1')
        self.assertEqual(parts[2].mountpoint, '/run/media/u/Games')
        self.assertEqual(parts[2].size, 2000000000000)
        self.assertEqual(windows.parse_lsblk('not json'), [])
        self.assertEqual(windows.parse_mount_output('Mounted /dev/sda3 at /run/media/u/Win.\n'),
                         '/run/media/u/Win')
        self.assertEqual(strings.t('win.err.hibernated'), windows.explain_mount_error(
            'Error mounting: wrong fs type... The disk contains an unclean file system (0, 0).'))
        locked = windows.Partition('x', '/dev/x', 'BitLocker', '', '', 1)
        point, problem = windows.mount_read_only(locked)
        self.assertIsNone(point)
        self.assertIn('BitLocker', problem)
        mounted = windows.Partition('y', '/dev/y', 'ntfs', '', '/mnt/win', 1)
        self.assertEqual(windows.mount_read_only(mounted), ('/mnt/win', ''))

    def _windows_tree(self):
        root = os.path.join(self.dir, 'win')
        users = os.path.join(root, 'Users')
        touch(os.path.join(users, 'Ann', 'Documents', 'letter.txt'), b'hello')
        touch(os.path.join(users, 'Ann', 'Music', 'Band', 'song.mp3'), b'12345678')
        touch(os.path.join(users, 'Ann', 'Desktop', 'desktop.ini'))      # clutter only
        os.makedirs(os.path.join(users, 'Ann', 'Pictures', 'Empty'))      # folders, no files
        touch(os.path.join(users, 'Ann', 'Downloads', 'setup.exe'), b'MZ')
        touch(os.path.join(users, 'Bob', 'videos', 'clip.mp4'), b'vid')   # lower-case name
        touch(os.path.join(users, 'Public', 'Documents', 'shared.txt'))
        touch(os.path.join(users, 'Default', 'Documents', 'template.txt'))
        os.makedirs(os.path.join(users, 'Empty', 'Documents'))
        touch(os.path.join(users, 'desktop.ini'))
        # junctions show up as symlinks on Linux
        linked = try_symlink(os.path.join(users, 'Default'), os.path.join(users, 'Default User'))
        try_symlink(os.path.join(users, 'Ann', 'Music'),
                    os.path.join(users, 'Ann', 'Documents', 'My Music'))
        try_symlink(os.path.join(users, 'Bob'), os.path.join(users, 'Carl'))
        return root, linked

    def test_find_users(self):
        root, _linked = self._windows_tree()
        found = windows.find_users(root)
        self.assertEqual([u.name for u in found], ['Ann', 'Bob'])
        ann, bob = found
        self.assertEqual([f.key for f in ann.folders], ['Documents', 'Music', 'Downloads'])
        self.assertEqual([f.key for f in bob.folders], ['Videos'])
        self.assertEqual(bob.folders[0].xdg, 'VIDEOS')
        # sizes skip junctions, so Ann's Music isn't counted twice through Documents/My Music
        self.assertEqual(windows.measure(ann.folders[0].path), (5, 1))
        self.assertEqual(windows.measure(ann.folders[1].path), (8, 1))
        self.assertEqual(windows.find_users(os.path.join(self.dir, 'nothing')), [])

    def test_registry_reader(self):
        values = {'Personal': text_value(r'%USERPROFILE%\OneDrive\Documentos'),
                  'My Video': text_value('D:\\Videos')}
        path = os.path.join(self.dir, 'NTUSER.DAT')
        make_hive(path, windows.SHELL_FOLDERS_KEY, values)
        hive = windows.read_hive(path)
        self.assertEqual(windows.reg_text(hive.values(windows.SHELL_FOLDERS_KEY)['personal']),
                         r'%USERPROFILE%\OneDrive\Documentos')
        self.assertEqual(hive.values(r'Software\Nothing'), {})
        self.assertIsNone(windows.read_hive(touch(os.path.join(self.dir, 'junk'), b'x' * 5000)))
        self.assertIsNone(windows.read_hive(os.path.join(self.dir, 'missing')))

    def _redirected_tree(self):
        """The layout Windows 11 often has: Desktop, Documents and Pictures in OneDrive (with
        Spanish names), Videos and Downloads on drive D:, the account's own folders empty."""
        root = os.path.join(self.dir, 'c')
        profile = os.path.join(root, 'Users', 'Ann')
        touch(os.path.join(profile, 'OneDrive', 'Desktop', 'notes.txt'), b'desk')
        touch(os.path.join(profile, 'OneDrive', 'Documentos', 'cv.pdf'), b'pdf')
        touch(os.path.join(profile, 'OneDrive', 'Pictures', 'cat.jpg'), b'jpg')
        os.makedirs(os.path.join(profile, 'Documents'))
        os.makedirs(os.path.join(profile, 'Music'))
        d = os.path.join(self.dir, 'd')
        touch(os.path.join(d, 'Videos', 'clip.mp4'), b'vid')
        touch(os.path.join(d, 'Downloads', 'setup.exe'), b'MZ')
        return root, profile, d

    def test_folders_where_windows_keeps_them(self):
        root, profile, d = self._redirected_tree()
        make_hive(os.path.join(profile, 'NTUSER.DAT'), windows.SHELL_FOLDERS_KEY, {
            'Desktop': text_value(r'%USERPROFILE%\OneDrive\Desktop'),
            'Personal': text_value(r'C:\Users\Ann\OneDrive\Documentos'),
            'My Pictures': text_value(r'%USERPROFILE%\OneDrive\Pictures'),
            'My Video': text_value('D:\\Videos'),
            'My Music': text_value(r'%USERPROFILE%\Music'),
            '{374DE290-123F-4565-9164-39C4925E467B}': text_value('d:\\downloads'),
        })
        c_guid, d_guid = '38c2cadb-0c51-4f5b-b136-fc35b957fd52', '3deaedc9-42ae-457d-bd5b-55e513f546d0'
        make_hive(os.path.join(root, 'Windows', 'System32', 'config', 'SYSTEM'), 'MountedDevices', {
            '\\DosDevices\\C:': (3, b'DMIO:ID:' + uuid_bytes(c_guid)),
            '\\DosDevices\\D:': (3, b'DMIO:ID:' + uuid_bytes(d_guid)),
            '\\DosDevices\\G:': (3, b'\x12\x34\x56\x78' + b'\0' * 8),     # an MBR disk
        })
        c = windows.Partition('nvme1n1p3', '/dev/nvme1n1p3', 'ntfs', '', root, 1, c_guid)
        dpart = windows.Partition('nvme0n1p2', '/dev/nvme0n1p2', 'ntfs', 'Scrap', d, 1, d_guid)
        self.assertEqual(windows.drive_letters(root), {'C': c_guid, 'D': d_guid})
        [user] = windows.find_users(root, c, [c, dpart])
        got = {f.key: (os.path.relpath(f.path, self.dir), f.where) for f in user.folders}
        self.assertEqual(got, {
            'Desktop': (os.path.join('c', 'Users', 'Ann', 'OneDrive', 'Desktop'),
                        r'C:\Users\Ann\OneDrive\Desktop'),
            'Documents': (os.path.join('c', 'Users', 'Ann', 'OneDrive', 'Documentos'),
                          r'C:\Users\Ann\OneDrive\Documentos'),
            'Pictures': (os.path.join('c', 'Users', 'Ann', 'OneDrive', 'Pictures'),
                         r'C:\Users\Ann\OneDrive\Pictures'),
            'Videos': (os.path.join('d', 'Videos'), 'D:\\Videos'),
            'Downloads': (os.path.join('d', 'Downloads'), 'd:\\downloads'),
        })
        # A drive that isn't there (or won't open) just leaves its folders out.
        [user] = windows.find_users(root, c, [c])
        self.assertEqual([f.key for f in user.folders], ['Desktop', 'Documents', 'Pictures'])

    def test_onedrive_without_the_registry_file(self):
        root, _profile, _d = self._redirected_tree()
        [user] = windows.find_users(root)
        self.assertEqual({f.key: f.where for f in user.folders}, {
            'Desktop': r'C:\Users\Ann\OneDrive\Desktop',
            'Documents': r'C:\Users\Ann\OneDrive\Documentos',
            'Pictures': r'C:\Users\Ann\OneDrive\Pictures',
        })

    def test_not_enough_space(self):
        src = os.path.join(self.dir, 'src')
        touch(os.path.join(src, 'big.bin'), b'0123456789')
        plan = windows.plan_copy(src, os.path.join(self.dir, 'dst'))
        with mock.patch.object(windows, 'free_space', return_value=windows.RESERVE + 5):
            self.assertEqual(windows.check_space(plan, self.dir), (10, windows.RESERVE + 5))
        with mock.patch.object(windows, 'free_space', return_value=windows.RESERVE + 10):
            self.assertIsNone(windows.check_space(plan, self.dir))
        self.assertIsNotNone(windows.free_space(os.path.join(self.dir, 'not', 'made', 'yet')))

    def test_copy_never_touches_a_users_part_file(self):
        src, dst = os.path.join(self.dir, 'src'), os.path.join(self.dir, 'dst')
        touch(os.path.join(src, 'movie.mkv'), b'new')
        plan = windows.plan_copy(src, dst)
        touch(os.path.join(dst, 'movie.mkv.part'), b'mine')
        summary = windows.copy_plan(plan)
        self.assertEqual(summary.copied, 1)
        with open(os.path.join(dst, 'movie.mkv.part'), 'rb') as f:
            self.assertEqual(f.read(), b'mine')
        self.assertEqual(sorted(os.listdir(dst)), ['movie.mkv', 'movie.mkv.part'])
        if os.name == 'posix':
            self.assertFalse(os.stat(os.path.join(dst, 'movie.mkv')).st_mode & 0o111)

    def test_plan_and_copy(self):
        src = os.path.join(self.dir, 'src')
        dst = os.path.join(self.dir, 'dst')
        touch(os.path.join(src, 'same.txt'), b'12345')
        touch(os.path.join(src, 'clash.txt'), b'windows version')
        touch(os.path.join(src, 'new.txt'), b'new')
        touch(os.path.join(src, 'sub', 'deep.txt'), b'deep')
        touch(os.path.join(src, 'Thumbs.db'), b'junk')
        touch(os.path.join(src, '.hidden'), b'h')
        touch(os.path.join(dst, 'same.txt'), b'abcde')                     # same size: skip
        touch(os.path.join(dst, 'clash.txt'), b'linux')                    # different: keep
        touch(os.path.join(dst, f'clash ({FROM}).txt'), b'older')            # taken too
        touch(os.path.join(dst, 'sub'), b'a file where the folder goes')
        plan = windows.plan_copy(src, dst)
        actions = {os.path.relpath(i.dst, dst): i.action for i in plan.items}
        self.assertEqual(actions, {
            'same.txt': windows.SKIP,
            f'clash ({FROM} 2).txt': windows.COPY,
            'new.txt': windows.COPY,
            '.hidden': windows.COPY,
            os.path.join(f'sub ({FROM})', 'deep.txt'): windows.COPY,
        })
        self.assertEqual(plan.bytes, len(b'windows version') + 3 + 4 + 1)
        before = {p: read(p) for p in glob.glob(os.path.join(src, '**'),
                                                              recursive=True)
                  if os.path.isfile(p)}
        seen = []
        summary = windows.copy_plan(plan, lambda d, t, n: seen.append((d, t)))
        self.assertEqual((summary.copied, summary.skipped, summary.renamed), (4, 1, 1))
        self.assertEqual(summary.failed, [])
        self.assertFalse(summary.cancelled)
        self.assertEqual(seen[-1], (plan.bytes, plan.bytes))
        with open(os.path.join(dst, f'clash ({FROM} 2).txt'), 'rb') as f:
            self.assertEqual(f.read(), b'windows version')
        with open(os.path.join(dst, 'clash.txt'), 'rb') as f:
            self.assertEqual(f.read(), b'linux')                          # never overwritten
        self.assertEqual(os.path.getmtime(os.path.join(dst, 'new.txt')),
                         os.path.getmtime(os.path.join(src, 'new.txt')))
        self.assertFalse(glob.glob(os.path.join(dst, '**', '*.part'), recursive=True))
        self.assertFalse(os.path.exists(os.path.join(dst, 'Thumbs.db')))
        after = {p: read(p) for p in before}
        self.assertEqual(before, after)                                   # source untouched
        # a second run finds every file already there, renamed copy included
        self.assertEqual(windows.plan_copy(src, dst).to_copy, [])

    def test_second_run_skips_everything_without_clashes(self):
        src = os.path.join(self.dir, 'src')
        dst = os.path.join(self.dir, 'dst')
        touch(os.path.join(src, 'a.txt'), b'aaa')
        touch(os.path.join(src, 'b', 'c.txt'), b'cc')
        windows.copy_plan(windows.plan_copy(src, dst))
        again = windows.plan_copy(src, dst)
        self.assertEqual(again.to_copy, [])
        self.assertEqual(len(again.skipped), 2)

    def test_cancel(self):
        src = os.path.join(self.dir, 'src')
        touch(os.path.join(src, 'a.txt'), b'aaa')
        stop = threading.Event()
        stop.set()
        summary = windows.copy_plan(windows.plan_copy(src, os.path.join(self.dir, 'dst')),
                                    cancel=stop)
        self.assertTrue(summary.cancelled)
        self.assertEqual(summary.copied, 0)
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'dst', 'a.txt')))

    def test_two_folders_into_one_plan(self):
        claimed = set()
        a = os.path.join(self.dir, 'a')
        b = os.path.join(self.dir, 'b')
        touch(os.path.join(a, 'x.txt'), b'1')
        touch(os.path.join(b, 'x.txt'), b'22')
        dst = os.path.join(self.dir, 'dst')
        plan = windows.plan_copy(a, dst, claimed)
        plan.extend(windows.plan_copy(b, dst, claimed))
        self.assertEqual(sorted(os.path.basename(i.dst) for i in plan.to_copy),
                         [f'x ({FROM}).txt', 'x.txt'])


# ─── Checks ───────────────────────────────────────────────────

VULKAN = """==========
VULKANINFO
==========
Devices:
========
GPU0:
\tapiVersion         = 1.4.311
\tdeviceType         = PHYSICAL_DEVICE_TYPE_DISCRETE_GPU
\tdeviceName         = AMD Radeon RX 7800 XT (RADV NAVI32)
\tdriverID           = DRIVER_ID_MESA_RADV
\tdriverName         = radv
GPU1:
\tdeviceType         = PHYSICAL_DEVICE_TYPE_CPU
\tdeviceName         = llvmpipe (LLVM 19.1.7, 256 bits)
\tdriverName         = llvmpipe
"""

WPCTL = """PipeWire 'pipewire-0' [1.4.2, user@pc, cookie:1]
 └─ Clients:
        33. WirePlumber                         [1.4.2, user@pc, pid:1400]

Audio
 ├─ Devices:
 │      48. Navi 31 HDMI/DP Audio               [alsa]
 │      49. Starship/Matisse HD Audio Controller [alsa]
 │
 ├─ Sinks:
 │      55. Navi 31 HDMI/DP Audio Digital Stereo (HDMI) [vol: 1.00]
 │  *   57. Starship/Matisse HD Audio Controller Analog Stereo [vol: 0.40]
 │
 ├─ Sources:
 │  *   58. Starship/Matisse HD Audio Controller Analog Stereo [vol: 1.00]
 │
 └─ Streams:

Video
 ├─ Devices:
 ├─ Sinks:
 │      70. Not audio                           [vol: 1.00]
 └─ Sources:
"""

OSTREE = json.dumps({"deployments": [
    {"booted": False, "staged": True, "timestamp": 1763600000},
    {"booted": True, "timestamp": 1763000000, "version": "45.20251113",
     "container-image-reference": "ostree-image-signed:docker://ghcr.io/wolklaw/sparkos:latest"},
]})


class CheckTests(unittest.TestCase):
    def test_vulkan(self):
        gpus = checks.parse_vulkan_summary(VULKAN)
        self.assertEqual([g['deviceName'] for g in gpus],
                         ['AMD Radeon RX 7800 XT (RADV NAVI32)', 'llvmpipe (LLVM 19.1.7, 256 bits)'])
        self.assertEqual(gpus[0]['driverName'], 'radv')

    def test_wpctl(self):
        self.assertEqual(checks.parse_wpctl_sinks(WPCTL),
                         ['Starship/Matisse HD Audio Controller Analog Stereo',
                          'Navi 31 HDMI/DP Audio Digital Stereo (HDMI)'])
        self.assertEqual(checks.parse_wpctl_sinks('Audio\n ├─ Sinks:\n │\n ├─ Sources:\n'), [])

    def test_printers_scanners_network(self):
        self.assertEqual(checks.parse_lpstat('Canon_TS5300_series\nOffice\n'),
                         ['Canon_TS5300_series', 'Office'])
        self.assertEqual(checks.parse_lpstat('No destinations added.\n'), [])
        self.assertEqual(checks.parse_scanimage(
            "device `airscan:e0:Canon TS5300 series' is a eSCL Canon TS5300 series ip=192.168.1.20\n"),
            ['eSCL Canon TS5300 series ip=192.168.1.20'])
        self.assertEqual(checks.parse_scanimage('No scanners were identified.\n'), [])
        self.assertEqual(checks.parse_nmcli_devices(
            'ethernet:connected:Wired connection 1\nwifi:disconnected:\nloopback:connected '
            '(externally):lo\nwifi:connected:Home\\:5G\n'),
            [('ethernet', 'connected', 'Wired connection 1'), ('wifi', 'disconnected', ''),
             ('wifi', 'connected', 'Home:5G')])

    def test_rpm_ostree(self):
        info = checks.parse_rpm_ostree(OSTREE)
        self.assertEqual(info['image'], 'ghcr.io/wolklaw/sparkos:latest')
        self.assertTrue(info['staged'])
        self.assertEqual(info['timestamp'], 1763000000)
        self.assertIsNone(checks.parse_rpm_ostree('{}'))
        self.assertIsNone(checks.parse_rpm_ostree('nope'))

    def test_checks_run_anywhere(self):
        found = checks.run_all()
        self.assertEqual([c.key for c in found],
                         ['graphics', 'sound', 'printers', 'network', 'updates', 'secureboot'])
        for c in found:
            self.assertIn(c.status, (checks.OK, checks.WARN))
            self.assertTrue(c.summary)

    def test_secureboot_state(self):
        st = checks.secureboot_state
        self.assertEqual(st('EFI variables are not supported on this system\n', '', ''), 'nouefi')
        self.assertEqual(st('SecureBoot disabled\n', '', ''), 'off')
        self.assertEqual(st('SecureBoot enabled\n',
                            '/usr/share/sparkos/secureboot/sparkos-kmods.der is already enrolled\n',
                            ''), 'enrolled')
        self.assertEqual(st('SecureBoot enabled\n', 'x.der is not enrolled\n', ''), 'missing')
        self.assertEqual(st('SecureBoot enabled\n', 'x.der is not enrolled\n',
                            '[key 1]\n        Subject: CN=SparkOS kernel modules\n'), 'pending')
        self.assertEqual(st('', '', ''), 'unknown')

    def test_secureboot_missing_offers_enroll(self):
        answers = {'--sb-state': (0, 'SecureBoot enabled\n', ''),
                   '--test-key': (1, 'x.der is not enrolled\n', ''),
                   '--list-new': (1, 'MokNew is empty\n', '')}
        with mock.patch.object(checks.os.path, 'isfile', return_value=True), \
                mock.patch.object(checks.shutil, 'which', return_value='/usr/bin/mokutil'), \
                mock.patch.object(checks, 'run', side_effect=lambda cmd, **_: answers[cmd[1]]):
            result = checks.check_secureboot()
        self.assertEqual(result.status, checks.WARN)
        self.assertEqual(result.fixes[0][1], 'secureboot_enroll')
        with mock.patch.object(checks.shutil, 'which', return_value='/usr/bin/x'):
            self.assertEqual(checks.secureboot_enroll_cmd()[-3:], ['spark', 'secureboot', 'enroll'])

    def test_graphics_with_fake_vulkaninfo(self):
        with mock.patch.object(checks.shutil, 'which', return_value='/usr/bin/vulkaninfo'), \
                mock.patch.object(checks, 'run', return_value=(0, VULKAN, '')):
            result = checks.check_graphics()
        self.assertEqual(result.status, checks.OK)
        self.assertIn('RX 7800 XT', result.summary)


# ─── First login, strings, packaging ──────────────────────────

class FirstLoginTests(unittest.TestCase):
    def setUp(self):
        self.config = tempfile.mkdtemp()
        self.env = mock.patch.dict(os.environ, {'XDG_CONFIG_HOME': self.config})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_markers(self):
        with mock.patch.object(core, 'live_session', return_value=False):
            self.assertIsNone(core.skip_first_login())
            core.mark_done(False)
            self.assertTrue(os.path.isfile(os.path.join(self.config, 'spark-welcome', 'done')))
            self.assertEqual(core.skip_first_login(), 'already done')
            core.mark_done(True)                    # "Show Spark Welcome at login" ticked
            self.assertIsNone(core.skip_first_login())
            core.mark_done(False)
            self.assertEqual(core.skip_first_login(), 'already done')

    def test_live_session(self):
        with mock.patch.object(core.getpass, 'getuser', return_value='liveuser'):
            self.assertTrue(core.live_session())
            self.assertEqual(core.skip_first_login(), 'live session')

    def test_first_login_exits_at_once(self):
        core.mark_done(False)
        env = dict(os.environ, XDG_CONFIG_HOME=self.config, DISPLAY=':nowhere',
                   WAYLAND_DISPLAY='')
        start = time.monotonic()
        done = subprocess.run([sys.executable, os.path.join(APP_DIR, 'spark_welcome.py'),
                               '--first-login'], env=env, capture_output=True, text=True,
                              timeout=30)
        took = time.monotonic() - start
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout + done.stderr, '')
        self.assertLess(took, 5)
        # and tkinter was never imported on the way out
        script = os.path.join(APP_DIR, 'spark_welcome.py')
        code = ("import runpy, sys\n"
                f"sys.argv = [{script!r}, '--first-login']\n"
                "try:\n"
                f"    runpy.run_path({script!r}, run_name='__main__')\n"
                "except SystemExit:\n"
                "    pass\n"
                "print('tkinter' in sys.modules)\n")
        probe = subprocess.run([sys.executable, '-c', code], env=env, capture_output=True,
                               text=True, timeout=30, cwd=APP_DIR)
        self.assertEqual(probe.stdout.strip(), 'False', probe.stderr)


class InstalledTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='welcome-installed-')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def report(self, *entries):
        path = os.path.join(self.tmp, 'report.json')
        with open(path, 'w') as f:
            json.dump([dict({'label': '', 'device': '/dev/x', 'mode': 'rw', 'problem': ''}, **e)
                       for e in entries], f)
        return path

    def test_windows_is_found_on_a_drive(self):
        c_dir = os.path.join(self.tmp, 'c')
        os.makedirs(os.path.join(c_dir, 'WINDOWS', 'system32'))
        self.assertTrue(windows.installed(self.report({'letter': 'C', 'mountpoint': c_dir})))

    def test_data_drives_only_mean_no_windows(self):
        d_dir = os.path.join(self.tmp, 'd')
        os.makedirs(os.path.join(d_dir, 'Windows'))            # a folder named Windows, no System32
        self.assertFalse(windows.installed(self.report({'letter': 'D', 'mountpoint': d_dir})))
        self.assertFalse(windows.installed(self.report()))

    def test_a_damaged_report_keeps_the_steps(self):
        for data in (b'{not json', b'\xff\xfe[]'):
            path = os.path.join(self.tmp, 'damaged.json')
            with open(path, 'wb') as f:
                f.write(data)
            self.assertIsNone(drives.windows_drives(path), data)
            self.assertTrue(windows.installed(path), data)

    def test_needs_gi_for_adding_drives(self):
        with open(os.path.join(APP_DIR, 'spark-app.json'), encoding='utf-8') as f:
            needs = json.load(f)['needs']['python_modules']
        self.assertIn('gi', needs)

    def test_install_deps_bring_gi(self):
        # install.sh --deps installs from its own list: gi (adding a drive) must be on it
        with open(os.path.join(APP_DIR, 'install.sh'), encoding='utf-8') as f:
            self.assertIn('python3-gobject', f.read())

    def test_unsure_keeps_the_steps(self):
        self.assertTrue(windows.installed(os.path.join(self.tmp, 'missing.json')))
        self.assertTrue(windows.installed(self.report({'letter': 'C', 'mountpoint': '/nowhere',
                                                       'mode': 'off', 'problem': 'bitlocker'})))
        self.assertTrue(windows.installed(self.report({'letter': 'C', 'mountpoint': '',
                                                       'mode': 'off'})))


class DrivesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='welcome-drives-')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    LSBLK = json.dumps({'blockdevices': [
        {'name': 'nvme0n1', 'path': '/dev/nvme0n1', 'type': 'disk', 'hotplug': False, 'children': [
            {'name': 'nvme0n1p1', 'path': '/dev/nvme0n1p1', 'type': 'part', 'fstype': 'vfat',
             'parttype': 'c12a7328-f81f-11d2-ba4b-00a0c93ec93b', 'mountpoints': ['/boot/efi'],
             'size': 600 * 2 ** 20},
            {'name': 'nvme0n1p2', 'path': '/dev/nvme0n1p2', 'type': 'part', 'fstype': 'btrfs',
             'mountpoints': ['/sysroot', '/var', '/home'], 'size': 2 ** 40},
            {'name': 'nvme0n1p3', 'path': '/dev/nvme0n1p3', 'type': 'part', 'fstype': 'ntfs',
             'mountpoints': ['/var/mnt/c'], 'size': 2 ** 39}]},
        {'name': 'sdb', 'path': '/dev/sdb', 'type': 'disk', 'hotplug': False, 'children': [
            {'name': 'sdb1', 'path': '/dev/sdb1', 'type': 'part', 'fstype': 'exfat',
             'label': 'Photos', 'uuid': 'ABCD-1234', 'mountpoints': [None], 'size': 2 ** 41},
            {'name': 'sdb2', 'path': '/dev/sdb2', 'type': 'part', 'fstype': 'ext4',
             'uuid': '0f0e0d0c-aaaa-bbbb-cccc-121212121212',
             'mountpoints': ['/run/media/ann/x'], 'size': 2 ** 30},
            {'name': 'sdb3', 'path': '/dev/sdb3', 'type': 'part', 'fstype': 'swap',
             'mountpoints': ['[SWAP]'], 'size': 2 ** 30}]},
        {'name': 'sdc', 'path': '/dev/sdc', 'type': 'disk', 'hotplug': True, 'children': [
            {'name': 'sdc1', 'path': '/dev/sdc1', 'type': 'part', 'fstype': 'vfat',
             'mountpoints': ['/run/media/ann/USB'], 'size': 2 ** 33}]},
        {'name': 'zram0', 'path': '/dev/zram0', 'type': 'disk', 'mountpoints': ['[SWAP]']},
    ]})

    def test_only_data_drives_are_listed(self):
        found = drives.parse_other_drives(self.LSBLK, 'UUID=0f0e0d0c-aaaa-bbbb-cccc-121212121212 '
                                                      '/var/mnt/x ext4 defaults 0 0\n')
        self.assertEqual([d.name for d in found], ['sdb1', 'sdb2'])
        photos, other = found
        self.assertFalse(photos.added)
        self.assertTrue(other.added)
        self.assertEqual(other.open_now, '/run/media/ann/x')
        self.assertEqual(photos.title, 'Photos')
        self.assertEqual(drives.parse_other_drives('not json'), [])

    def test_another_systems_partitions_are_not_offered(self):
        esp = 'C12A7328-F81F-11D2-BA4B-00A0C93EC93B'
        lsblk = json.dumps({'blockdevices': [
            {'name': 'nvme1n1', 'path': '/dev/nvme1n1', 'type': 'disk', 'children': [
                {'name': 'nvme1n1p1', 'path': '/dev/nvme1n1p1', 'type': 'part', 'fstype': 'ntfs',
                 'label': 'Games', 'mountpoints': ['/var/mnt/e'], 'size': 2 ** 40},
                {'name': 'nvme1n1p2', 'path': '/dev/nvme1n1p2', 'type': 'part', 'fstype': 'vfat',
                 'parttype': esp, 'mountpoints': [None], 'size': 2 ** 30},
                {'name': 'nvme1n1p3', 'path': '/dev/nvme1n1p3', 'type': 'part', 'fstype': 'ext4',
                 'label': 'bazzite_xboot', 'uuid': 'b1', 'mountpoints': [None], 'size': 2 ** 30},
                {'name': 'nvme1n1p4', 'path': '/dev/nvme1n1p4', 'type': 'part', 'fstype': 'btrfs',
                 'label': 'sparkos', 'uuid': 'b2', 'mountpoints': [None], 'size': 2 ** 38}]},
            {'name': 'sdb', 'path': '/dev/sdb', 'type': 'disk', 'children': [
                {'name': 'sdb1', 'path': '/dev/sdb1', 'type': 'part', 'fstype': 'ext4',
                 'label': 'Data', 'uuid': 'd1', 'mountpoints': [None], 'size': 2 ** 40}]}]})
        self.assertEqual([d.name for d in drives.parse_other_drives(lsblk)], ['sdb1'])

    def test_fstab_matches_every_way_of_naming_a_drive(self):
        d = drives.OtherDrive('sdb1', '/dev/sdb1', 'exfat', 'Photos', 'ABCD-1234', '1-2', 1, ())
        for line in ('UUID=ABCD-1234 /x exfat d 0 0', '/dev/disk/by-uuid/ABCD-1234 /x e d 0 0',
                     'PARTUUID=1-2 /x e d 0 0', 'LABEL=Photos /x e d 0 0', '/dev/sdb1 /x e d 0 0'):
            self.assertTrue(drives.in_fstab(d, line), line)
        self.assertFalse(drives.in_fstab(d, '# UUID=ABCD-1234 /x exfat d 0 0'))
        self.assertFalse(drives.in_fstab(d, 'UUID=other / btrfs d 0 0'))

    def test_folder_names_and_options(self):
        d = drives.OtherDrive('sdb1', '/dev/sdb1', 'exfat', 'My Photos!', 'ABCD-1234', '', 1, ())
        taken = {'c', 'd', 'my-photos'}
        self.assertEqual(drives.folder_for(d, taken), '/var/mnt/my-photos-2')
        d.label = ''
        self.assertEqual(drives.folder_for(d, taken), '/var/mnt/abcd-123')
        opts = drives.mount_options('exfat', 1000, 1000)
        self.assertIn('nofail', opts)
        self.assertIn('uid=1000', opts)
        self.assertIn('umask=077', opts)   # only the PC's own user reads it, not other accounts
        self.assertNotIn('uid=', drives.mount_options('ext4', 1000, 1000))

    def test_fstab_details_are_nul_terminated_bytes(self):
        d = drives.OtherDrive('sdb1', '/dev/sdb1', 'exfat', '', 'ABCD-1234', '', 1, ())
        details = drives.fstab_details(d, '/var/mnt/photos', 'nosuid,nodev')
        self.assertEqual(details['fsname'], b'UUID=ABCD-1234\0')
        self.assertEqual(details['dir'], b'/var/mnt/photos\0')
        self.assertEqual(details['type'], b'exfat\0')
        self.assertEqual(details['opts'], b'nosuid,nodev\0')
        self.assertEqual((details['freq'], details['passno']), (0, 0))
        d.uuid = ''
        self.assertEqual(drives.source_for(d), '/dev/sdb1')

    def test_udisks_gets_the_bytes_through_gio(self):
        from gi.repository import Gio
        sent = {}

        class Bus:
            def call_sync(self, *args):
                sent['args'] = args
        d = drives.OtherDrive('sdb1', '/dev/sdb1', 'exfat', '', 'ABCD-1234', '', 1, ())
        with mock.patch.object(Gio, 'bus_get_sync', return_value=Bus()):
            drives._udisks_add('sdb1', drives.fstab_details(d, "/var/mnt/it's", 'nofail'))
        name, path, iface, method, params = sent['args'][:5]
        self.assertEqual((name, path, iface, method),
                         ('org.freedesktop.UDisks2', '/org/freedesktop/UDisks2/block_devices/sdb1',
                          'org.freedesktop.UDisks2.Block', 'AddConfigurationItem'))
        self.assertEqual(params.get_type_string(), '((sa{sv})a{sv})')
        (kind, item), options = params.unpack()
        self.assertEqual(kind, 'fstab')
        self.assertEqual(bytes(item['fsname']), b'UUID=ABCD-1234\0')
        self.assertEqual(bytes(item['dir']), b"/var/mnt/it's\0")
        self.assertEqual((item['freq'], item['passno'], options), (0, 0, {}))
        self.assertTrue(sent['args'][6] & Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION)
        self.assertEqual(sent['args'][7], 300000)

    def fstab_file(self, text=b''):
        path = os.path.join(self.tmp, 'fstab')
        with open(path, 'wb') as f:
            f.write(text)
        return mock.patch.object(drives, 'FSTAB', path), path

    def test_add_drive_never_formats(self):
        d = drives.OtherDrive('sdb1', '/dev/sdb1', 'exfat', 'Photos', 'ABCD-1234', '', 1, ())
        calls, added = [], []
        patch_fstab, path = self.fstab_file()

        def fake_add(name, details):
            added.append((name, details))
            with open(path, 'ab') as f:
                f.write(b' '.join(details[k].rstrip(b'\0') for k in ('fsname', 'dir', 'type', 'opts'))
                        + b' 0 0\n')

        def fake_run(cmd, timeout=0):
            calls.append(cmd)
            return 0, 'Mounted /dev/sdb1 at /var/mnt/photos', ''
        with patch_fstab, mock.patch.object(drives, 'run', side_effect=fake_run), \
                mock.patch.object(drives, '_udisks_add', side_effect=fake_add), \
                mock.patch.object(drives.os, 'access', return_value=True):
            where, problem = drives.add_drive(d, '/var/mnt/photos')
        self.assertEqual((where, problem), ('/var/mnt/photos', ''))
        self.assertTrue(d.added)
        self.assertEqual([n for n, _ in added], ['sdb1'])
        self.assertEqual([c[0] for c in calls], ['udisksctl'])
        self.assertFalse(any('format' in ' '.join(c).lower() for c in calls))
        # a refused password stops before mounting
        d2 = drives.OtherDrive('sdb2', '/dev/sdb2', 'ext4', '', 'u', '', 1, ())
        refused = RuntimeError('GDBus.Error:org.freedesktop.UDisks2.Error.NotAuthorized')
        with patch_fstab, mock.patch.object(drives, '_udisks_add', side_effect=refused), \
                mock.patch.object(drives, 'run') as run:
            where, problem = drives.add_drive(d2, '/var/mnt/u')
        self.assertEqual(where, '')
        self.assertEqual(problem, strings.t('drives.err.password'))
        self.assertFalse(d2.added)
        run.assert_not_called()

    def test_add_drive_checks_the_line_landed(self):
        d = drives.OtherDrive('sdb1', '/dev/sdb1', 'exfat', 'Photos', 'ABCD-1234', '', 1, ())
        patch_fstab, _path = self.fstab_file(b'UUID=other / btrfs defaults 0 0\n')
        with patch_fstab, mock.patch.object(drives, '_udisks_add'), \
                mock.patch.object(drives, 'run') as run:
            where, problem = drives.add_drive(d, '/var/mnt/photos')
        self.assertEqual((where, problem), ('', strings.t('drives.err.not_written')))
        self.assertFalse(d.added)
        run.assert_not_called()

    def test_add_drive_checks_the_folder_too(self):
        d = drives.OtherDrive('sdb1', '/dev/sdb1', 'exfat', 'Photos', 'ABCD-1234', '', 1, ())
        patch_fstab, path = self.fstab_file()

        def wrong_line(name, details):
            with open(path, 'ab') as f:
                f.write(b'UUID=ABCD-1234 /var/mnt/elsewhere exfat nofail 0 0\n')
        with patch_fstab, mock.patch.object(drives, '_udisks_add', side_effect=wrong_line), \
                mock.patch.object(drives, 'run') as run:
            where, problem = drives.add_drive(d, '/var/mnt/photos')
        self.assertEqual((where, problem), ('', strings.t('drives.err.not_written')))
        run.assert_not_called()

    def test_damaged_fstab_still_lists_drives(self):
        damaged = (b'UUID=x / btrfs defaults 0 0\n'
                   b'\xd0\x27\xf7S\xddU \xd0\x27\xf7S btrfs nosuid,nodev,nofail 0 0\n')
        patch_fstab, _path = self.fstab_file(damaged)
        with patch_fstab, mock.patch.object(drives, 'run', return_value=(0, self.LSBLK, '')):
            found, err = drives.list_other_drives()
        self.assertEqual(([d.name for d in found], err), (['sdb1', 'sdb2'], ''))

    def test_windows_report(self):
        text = json.dumps([
            {'letter': 'E', 'label': 'Games', 'device': '/dev/nvme1n1p1', 'mountpoint': '/var/mnt/e',
             'mode': 'rw', 'problem': ''},
            {'letter': 'C', 'label': '', 'device': '/dev/nvme0n1p3', 'mountpoint': '/var/mnt/c',
             'mode': 'ro', 'problem': 'mounted read-only: read-write failed (x)'},
            {'letter': 'D', 'label': 'Scrap', 'device': '/dev/sda2', 'mountpoint': '/var/mnt/d',
             'mode': 'ro', 'problem': ''},
            {'letter': '', 'label': 'Old', 'device': '/dev/sdz1', 'mountpoint': '', 'mode': 'off',
             'problem': 'locked with BitLocker'},
        ])
        found = drives.parse_windows_drives(text)
        self.assertEqual([d.name for d in found], ['C:', 'D:', 'E:', 'Old'])
        c, d, _e, old = found
        self.assertTrue(c.hibernated and not c.by_choice)
        self.assertTrue(d.by_choice)
        self.assertTrue(old.locked)
        self.assertEqual(drives.parse_windows_drives('{'), [])
        self.assertIsNone(drives.windows_drives('/nonexistent/windows-drives.json'))


class PackagingTests(unittest.TestCase):
    def test_every_string_exists(self):
        used = set()
        for path in glob.glob(os.path.join(APP_DIR, 'sparkwelcome', '*.py')):
            with open(path, encoding='utf-8') as f:
                used |= set(re.findall(r"""\bt\(\s*f?['"]([\w.]+)['"]""", f.read()))
        used = {k for k in used if not k.endswith('.')}
        missing = sorted(k for k in used if k not in strings.EN)
        self.assertEqual(missing, [])
        for name in sparkwelcome.PAGES:
            self.assertIn(f'nav.{name}', strings.EN)
        for fn in checks.CHECKS:
            self.assertIn('check.' + fn.__name__[6:], strings.EN)
        for key in ('store', 'keys', 'settings'):
            for part in ('', '.title'):
                self.assertIn(f'done.{key}{part}', strings.EN)
        for item in switch.SWAPS:
            self.assertIn(f'swap.{item.key}.win', strings.EN)
            self.assertIn(f'swap.{item.key}.what', strings.EN)
        for slug in switch.OPTIONAL_WIN:
            self.assertIn(f'optional.{slug}.win', strings.EN)
        for _pattern, (kind, key) in switch.PROGRAMS:
            if kind == 'note':
                self.assertIn(key, strings.EN)

    def test_language(self):
        from sparkwelcome.lang import ui_language
        self.assertEqual(ui_language({'LC_ALL': '', 'LC_MESSAGES': '', 'LANG': 'fr_CA.UTF-8'}),
                         'fr')
        self.assertEqual(ui_language({'LC_MESSAGES': 'en_CA', 'LANG': 'fr_CA.UTF-8'}), 'en')
        self.assertEqual(strings.t('status.installed', name='STEAM'),
                         {'en': 'STEAM INSTALLED', 'fr': 'STEAM INSTALLÉ'}[strings.LANG])
        self.assertEqual(strings.t('no.such.key'), 'no.such.key')

    def test_catalog_speaks_the_language(self):
        cat = catalog.load()
        steam = cat.find('com.valvesoftware.Steam')
        self.assertTrue(steam.text('fr') and steam.text('fr') != steam.text('en'))
        signal = cat.find('org.signal.Signal')
        self.assertEqual(signal.who('fr'), 'la Signal Foundation')
        self.assertEqual(signal.who('en'), 'the Signal Foundation')
        for entry in cat.all():
            self.assertTrue(entry.blurb_fr, entry.id)
        for cat_ in cat.categories:
            self.assertTrue(cat_.name_fr, cat_.name)

    def test_spark_app_json(self):
        with open(os.path.join(APP_DIR, 'spark-app.json'), encoding='utf-8') as f:
            meta = json.load(f)
        self.assertEqual(meta['id'], sparkwelcome.APP_ID)
        self.assertEqual(meta['slug'], sparkwelcome.APP_SLUG)
        self.assertEqual(meta['version'], sparkwelcome.VERSION)
        self.assertFalse(meta['needs']['root'])
        self.assertTrue(meta['description'] and len(meta['description']) < 160)

    def test_desktop_entries(self):
        with open(os.path.join(APP_DIR, f'{sparkwelcome.APP_ID}.desktop'), encoding='utf-8') as f:
            menu = f.read()
        with open(os.path.join(APP_DIR, f'{sparkwelcome.APP_ID}-autostart.desktop'),
                  encoding='utf-8') as f:
            auto = f.read()
        self.assertIn('Exec=spark-welcome\n', menu)
        self.assertIn(f'StartupWMClass={sparkwelcome.APP_CLASS}', menu)
        self.assertIn('Exec=spark-welcome --first-login\n', auto)
        self.assertIn('NoDisplay=true', auto)

    def test_icons_exist(self):
        for size in (16, 22, 24, 32, 48, 64, 128, 256):
            self.assertTrue(os.path.isfile(os.path.join(APP_DIR, 'icons',
                                                        f'spark-welcome-{size}.png')))
        for size in (160, 240, 320):
            self.assertTrue(os.path.isfile(os.path.join(APP_DIR, 'icons',
                                                        f'sparkos-bot-{size}.png')))

    def test_self_test_runs(self):
        done = subprocess.run([sys.executable, os.path.join(APP_DIR, 'spark_welcome.py'),
                               '--self-test'], capture_output=True, text=True, timeout=60)
        self.assertIn('catalog: ok', done.stdout)
        self.assertIn(done.returncode, (0, 1))


# ─── UI (needs a display) ─────────────────────────────────────

def have_display() -> bool:
    try:
        import tkinter
        root = tkinter.Tk()
        root.destroy()
        return True
    except Exception:          # noqa: BLE001
        return False


# ─── Moving from Windows: Spark apps, programs, Steam ────────

def reg_sz(text: str):
    return (1, (text + '\0').encode('utf-16-le'))


class SwitchTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='spark-welcome-switch-')

    def test_every_swap_is_a_spark_app(self):
        keys = [s.key for s in switch.SWAPS]
        self.assertEqual(len(keys), len(set(keys)))
        for item in switch.SWAPS:
            if item.command:
                self.assertTrue(re.fullmatch(r'(spark-[a-z]+|soot|freesuite)', item.command))
        self.assertIsNone(switch.swap('nope'))
        self.assertFalse(switch.swap_installed(switch.swap('launcher')))   # nothing to open
        for _pattern, (kind, key) in switch.PROGRAMS:
            if kind == 'spark':
                self.assertIsNotNone(switch.swap(key), key)
            elif kind == 'app':
                self.assertIsNotNone(catalog.load().find(key), key)
            elif kind == 'optional':
                self.assertIn(key, switch.OPTIONAL_WIN)

    def test_programs_get_the_right_answer(self):
        cases = {
            'Google Chrome': ('spark', 'browser'), 'Microsoft Edge': ('spark', 'browser'),
            'Mozilla Firefox (x64 en-US)': ('spark', 'browser'),
            'Microsoft 365 - en-us': ('spark', 'office'),
            'Adobe Acrobat (64-bit)': ('spark', 'office'),
            '7-Zip 24.08 (x64)': ('spark', 'archive'), 'WinRAR 7.01 (64-bit)': ('spark', 'archive'),
            'Notepad++ (64-bit x64)': ('spark', 'edit'), 'ShareX': ('spark', 'snip'),
            'VLC media player': ('spark', 'media'), 'HWiNFO64': ('spark', 'monitor'),
            'ARMOURY CRATE Service': ('spark', 'controller'), 'Git': ('spark', 'terminal'),
            'WinDirStat 1.1.2': ('optional', 'spark-space'),
            'CapFrameX': ('optional', 'spark-bench'),
            'Steam': ('app', 'com.valvesoftware.Steam'),
            'Epic Games Launcher': ('games', ''), 'GOG GALAXY': ('games', ''),
            'Battle.net': ('games', ''), 'EA app': ('games', ''), 'Ubisoft Connect': ('games', ''),
            'Riot Vanguard': ('note', 'prog.anticheat'),
            'Discord': ('app', 'com.discordapp.Discord'),
            'Spotify': ('app', 'com.spotify.Client'),
            'SpotifyAB.SpotifyMusic': ('app', 'com.spotify.Client'),
            '5319275A.WhatsAppDesktop': ('app', 'web.whatsapp'),
            'OBS Studio': ('app', 'com.obsproject.Studio'),
            'Microsoft OneDrive': ('note', 'prog.onedrive'),
            'AMD Software': ('note', 'prog.drivers'),
            'NVIDIA Graphics Driver 566.36': ('note', 'prog.drivers'),
            'Logitech G HUB': ('note', 'prog.peripherals'),
        }
        for name, want in cases.items():
            self.assertEqual(switch.answer_for(name), want, name)
        for name in ('Some Game Mod Manager', 'Steamworks Common Redistributables',
                     'Gitter'):
            self.assertIsNone(switch.answer_for(name), name)

    def test_sorting_keeps_one_line_per_answer_and_drops_noise(self):
        found = switch.sort_programs([
            'Discord', 'Discord PTB', '  ', 'Microsoft Visual C++ 2015-2022 Redistributable',
            'Microsoft .NET Runtime - 8.0.11', 'Steam', 'Google Chrome', 'Microsoft Edge',
            'Microsoft OneDrive', 'Paint.NET', 'Audacity 3.7', 'audacity 3.7', 'Epic Games Launcher',
            'Microsoft.WindowsCalculator', 'WinDirStat'])
        self.assertEqual([p.name for p in found.matched],
                         ['Google Chrome', 'Epic Games Launcher', 'Discord', 'Steam',
                          'WinDirStat', 'Microsoft OneDrive'])
        self.assertEqual(found.others, ['Audacity 3.7', 'Paint.NET'])

    def test_programs_from_the_windows_drive(self):
        root = os.path.join(self.dir, 'C')
        key = switch.UNINSTALL
        make_hive_keys(os.path.join(root, 'Windows', 'System32', 'config', 'SOFTWARE'), {
            key + '\\Steam': {'DisplayName': reg_sz('Steam')},
            key + '\\{7-zip}': {'DisplayName': reg_sz('7-Zip 24.08 (x64)')},
            key + '\\Hidden': {'DisplayName': reg_sz('Hidden Part'),
                                'SystemComponent': (4, b'\x01\0\0\0')},
            key + '\\KB123': {'DisplayName': reg_sz('Patch'), 'ParentKeyName': reg_sz('x')},
            key + '\\NoName': {'Publisher': reg_sz('Nobody')},
            'WOW6432Node\\' + key + '\\Old': {'DisplayName': reg_sz('Audacity 2.4')},
        })
        profile = os.path.join(root, 'Users', 'Ann')
        make_hive_keys(os.path.join(profile, 'NTUSER.DAT'), {
            'Software\\' + key + '\\Discord': {'DisplayName': reg_sz('Discord')}})
        os.makedirs(os.path.join(root, 'Program Files', 'WindowsApps',
                                 'SpotifyAB.SpotifyMusic_1.2.3_x64__zpdnekdrzrea0'))
        names = switch.program_names(root, [profile])
        self.assertEqual(sorted(names), ['7-Zip 24.08 (x64)', 'Audacity 2.4', 'Discord',
                                         'SpotifyAB.SpotifyMusic', 'Steam'])
        found = switch.find_programs(root, [profile])
        self.assertEqual(found.others, ['Audacity 2.4'])
        self.assertIn('Spotify Music', [p.name for p in found.matched])
        self.assertEqual(switch.program_names(os.path.join(self.dir, 'empty')), [])

    def test_hive_subkeys(self):
        path = os.path.join(self.dir, 'hive')
        make_hive_keys(path, {r'A\B\One': {'x': reg_sz('1')}, r'A\B\Two': {}, r'A\C': {}})
        hive = windows.read_hive(path)
        self.assertEqual(sorted(hive.subkeys(r'A\B')), ['One', 'Two'])
        self.assertEqual(sorted(hive.subkeys('a')), ['B', 'C'])
        self.assertEqual(hive.subkeys(r'A\B\One'), [])
        self.assertEqual(hive.subkeys('Missing'), [])

    def test_optional_apps_from_the_store_sources(self):
        user, image = os.path.join(self.dir, 'user'), os.path.join(self.dir, 'image')
        make_source(image, 'spark-space', name='Spark Space', name_fr='Spark Espace',
                    command='spark-space', id='dev.wolklaw.SparkSpace')
        make_source(image, 'spark-bench', name='Spark Bench', summary='', summary_fr='',
                    description='Benchmarks.', description_fr='Mesures.')
        make_source(user, 'spark-bench', name='Spark Bench (mine)')    # the user's copy wins
        touch(os.path.join(image, 'spark-broken', 'install.sh'))       # no spark-app.json
        touch(os.path.join(image, 'spark-nameless', 'install.sh'))
        touch(os.path.join(image, 'spark-nameless', 'spark-app.json'), b'[1]')
        touch(os.path.join(image, 'not-spark', 'install.sh'))
        os.makedirs(os.path.join(image, 'spark-noinstall'))
        apps = {e.id: e for e in switch.optional_apps([user, image, '/no/such/dir'])}
        self.assertEqual(sorted(apps), ['spark.spark-bench', 'spark.spark-space'])
        bench, space = apps['spark.spark-bench'], apps['spark.spark-space']
        self.assertEqual(bench.name, 'Spark Bench (mine)')
        self.assertEqual(bench.source, os.path.join(user, 'spark-bench'))
        self.assertEqual(space.label('fr'), 'Spark Espace')
        self.assertEqual((space.by, space.text('fr')), ('SparkOS', 'spark-space fait une chose.'))
        self.assertEqual((space.command, space.desktop), ('spark-space', 'dev.wolklaw.SparkSpace'))
        data = os.path.join(self.dir, 'data')
        with mock.patch.dict(os.environ, {'XDG_DATA_HOME': data, 'XDG_DATA_DIRS': data,
                                          'PATH': self.dir}):
            self.assertEqual(switch.optional_installed(list(apps.values())), set())
            touch(os.path.join(data, 'applications', 'dev.wolklaw.SparkSpace.desktop'))
            self.assertEqual(switch.optional_installed(list(apps.values())),
                             {'spark.spark-space'})

    def test_optional_apps_accepts_nova_slug(self):
        image = os.path.join(self.dir, 'image')
        make_source(image, 'nova', name='SuperNova', id='dev.wolklaw.Nova', command='nova',
                    author='Wolklaw', updates='self')
        make_source(image, 'spark-space', name='Spark Space')
        apps = {e.id: e for e in switch.optional_apps([image])}
        self.assertEqual(sorted(apps), ['spark.nova', 'spark.spark-space'])
        nova = apps['spark.nova']
        self.assertEqual((nova.name, nova.by, nova.command, nova.desktop),
                         ('SuperNova', 'Wolklaw', 'nova', 'dev.wolklaw.Nova'))
        self.assertEqual(apps['spark.spark-space'].by, 'SparkOS')
        self.assertTrue(switch.is_agent(nova))
        self.assertFalse(switch.is_agent(apps['spark.spark-space']))

    def test_optional_apps_rejects_bad_slug(self):
        image = os.path.join(self.dir, 'image')
        for slug in ('Nova', '.hidden', 'a b', '-dash', 'x_y'):
            make_source(image, slug, name=slug)
        self.assertEqual(switch.optional_apps([image]), [])

    def test_user_fonts_are_offered(self):
        root = os.path.join(self.dir, 'C')
        touch(os.path.join(root, 'Users', 'Ann', 'Documents', 'a.txt'))
        touch(os.path.join(root, 'Users', 'Ann', 'AppData', 'Local', 'Microsoft', 'Windows',
                           'Fonts', 'Inter.ttf'))
        users = windows.find_users(root)
        fonts = [f for f in users[0].folders if f.key == 'Fonts']
        self.assertEqual(len(fonts), 1)
        with mock.patch.dict(os.environ, {'XDG_DATA_HOME': os.path.join(self.dir, 'data')}):
            self.assertEqual(windows.destination(fonts[0]),
                             os.path.join(self.dir, 'data', 'fonts'))

    def test_steam_libraries(self):
        root = os.path.join(self.dir, 'C')
        steam = os.path.join(root, 'Program Files (x86)', 'Steam')
        touch(os.path.join(steam, 'steamapps', 'common', 'Hades', 'Hades.exe'))
        os.makedirs(os.path.join(steam, 'steamapps', 'common', 'Steamworks Shared'))
        touch(os.path.join(root, 'Games', 'steamapps', 'common', 'Celeste', 'Celeste.exe'))
        touch(os.path.join(steam, 'steamapps', 'libraryfolders.vdf'), b'''"libraryfolders"
{
	"0"	{ "path"		"C:\\\\Program Files (x86)\\\\Steam" }
	"1"	{ "path"		"C:\\\\Games" }
	"2"	{ "path"		"D:\\\\SteamLibrary" }
}''')
        libs = switch.steam_libraries(root)
        self.assertEqual([(lib.where, lib.games) for lib in libs],
                         [(r'C:\Program Files (x86)\Steam', ['Hades']),
                          (r'C:\Games', ['Celeste']), (r'D:\SteamLibrary', [])])
        self.assertEqual(libs[1].common, os.path.join(root, 'Games', 'steamapps', 'common'))
        self.assertEqual(libs[2].common, '')
        # another drive is found by its letter, through windows.Drives
        other = os.path.join(self.dir, 'D')
        touch(os.path.join(other, 'SteamLibrary', 'steamapps', 'common', 'Doom', 'doom.exe'))
        drives = mock.Mock(windows_letter='C')
        drives.mount_point.side_effect = lambda letter: other if letter == 'D' else None
        libs = switch.steam_libraries(root, drives)
        self.assertEqual(libs[2].games, ['Doom'])
        drives.mount_point.assert_called_once_with('D')
        self.assertEqual(switch.steam_libraries(os.path.join(self.dir, 'nothing')), [])

    def test_store_package_names_are_readable(self):
        self.assertEqual(switch.display_name('SpotifyAB.SpotifyMusic'), 'Spotify Music')
        self.assertEqual(switch.display_name('Microsoft.Paint'), 'Paint')
        self.assertEqual(switch.display_name('Battle.net'), 'Battle.net')
        self.assertEqual(switch.display_name('Paint.NET'), 'Paint.NET')
        self.assertEqual(switch.display_name('7-Zip 24.08 (x64)'), '7-Zip 24.08 (x64)')
        self.assertEqual(switch.answer_for('Battle.net'), ('games', ''))
        found = switch.sort_programs(['Microsoft.MicrosoftOfficeHub'])
        self.assertEqual([(p.name, p.answer) for p in found.matched],
                         [('Microsoft Office Hub', ('spark', 'office'))])


@unittest.skipUnless(have_display(), "no display")
class UITests(unittest.TestCase):
    def setUp(self):
        self.config = tempfile.mkdtemp()
        self.env = mock.patch.dict(os.environ, {'XDG_CONFIG_HOME': self.config})
        self.env.start()
        sources = os.path.join(self.config, 'sources')         # one optional Spark app
        make_source(sources, 'spark-fake', name='Spark Fake')
        self.sources = mock.patch.object(switch, 'source_dirs', return_value=[sources])
        self.sources.start()
        self.report = os.path.join(self.config, 'windows-drives.json')   # missing: not sure
        self.state = mock.patch.object(drives, 'STATE', self.report)
        self.state.start()
        self.games = mock.patch.object(flatpak, 'games_installed', return_value=set())
        self.games.start()                                        # not this PC's Spark Games
        from sparkwelcome.app import App
        self.App = App
        self.app = None

    def tearDown(self):
        if self.app is not None and not self.app.closing:
            self.app.ask = False                      # no real question left on screen
            self.app.close()
        self.sources.stop()
        self.state.stop()
        self.games.stop()
        self.env.stop()

    def pump(self, seconds: float = 0.3, until=None):
        deadline = time.time() + seconds
        while time.time() < deadline:
            self.app.root.update()
            if until and until():
                return True
            time.sleep(0.02)
        return bool(until and until())

    def done_file(self) -> str:
        return os.path.join(self.config, 'spark-welcome', 'done')

    def test_no_windows_steps_without_windows(self):
        d_dir = os.path.join(self.config, 'd')
        os.makedirs(os.path.join(d_dir, 'Games'))
        with open(self.report, 'w') as f:
            json.dump([{'letter': 'D', 'label': 'Scrap', 'device': '/dev/sda2', 'mountpoint': d_dir,
                        'mode': 'rw', 'problem': ''}], f)
        self.assertFalse(windows.installed())
        self.app = self.App(start_page='drives')
        self.pump()
        self.assertNotIn('windows', self.app.order)
        self.assertNotIn('erase', self.app.order)
        self.assertNotIn('windows', self.app.steps)
        self.app.next()
        self.assertEqual(self.app.page, 'games')
        self.app.back()
        self.assertEqual(self.app.page, 'drives')
        self.app.go('windows')                       # --page windows still opens it
        self.assertEqual(self.app.page, 'windows')
        self.app.next()
        self.assertEqual(self.app.page, 'games')

    def test_welcome_page_sets_theme_and_glitch(self):
        from sparkwelcome.widgets import Segmented
        user = os.path.join(self.config, 'spark', 'appearance.json')
        os.makedirs(os.path.dirname(user))
        with open(user, 'w') as f:
            json.dump({'text_scale': 1.5}, f)                  # keys it doesn't set are kept
        self.app = self.App()
        self.pump()

        def walk(widget):
            for child in widget.winfo_children():
                yield child
                yield from walk(child)
        page = self.app.pages['welcome']
        segs = [w for w in walk(page) if isinstance(w, Segmented)]
        themes = [w for w in segs if set(w.labels) == {'dark', 'light'}]
        glitches = [w for w in segs if set(w.labels) == {'on', 'off'}]
        self.assertEqual((len(themes), len(glitches)), (1, 1))
        themes[0].set('light', fire=True)
        glitches[0].set('off', fire=True)
        self.pump(0.2)
        with open(user) as f:
            data = json.load(f)
        self.assertEqual((data['theme'], data['glitch'], data['text_scale']), ('light', False, 1.5))

    def test_every_page_renders(self):
        self.app = self.App()
        self.pump()
        for name in sparkwelcome.PAGES:
            self.app.go(name)
            self.pump(0.2)
            page = self.app.pages[name]
            self.assertTrue(page.winfo_ismapped(), name)
            self.assertIsNotNone(page.heading, name)
            self.assertGreater(len(page.col.winfo_children()), 1, name)
        rows = self.app.pages['games'].rows
        self.assertEqual([r.entry.id for r in rows], ['com.valvesoftware.Steam', 'games.jagex'])
        apps = self.app.pages['apps'].rows
        self.assertGreaterEqual(len(apps), 12)
        # the optional Spark apps come before the other companies' apps
        self.assertEqual([r.entry.id for r in apps[:1]], ['spark.spark-fake'])
        # the checks finish and every row gets a verdict
        checks_page = self.app.pages['checks']
        self.assertTrue(self.pump(60, until=lambda: not checks_page.running))
        self.pump(0.2)

    def test_apps_page_puts_nova_under_its_own_heading(self):
        make_source(os.path.join(self.config, 'sources'), 'nova', name='SuperNova',
                    id='dev.wolklaw.Nova', command='nova', author='Wolklaw')
        self.app = self.App('apps')
        self.pump()
        page = self.app.pages['apps']
        ids = [r.entry.id for r in page.rows]
        self.assertEqual(ids[:2], ['spark.spark-fake', 'spark.nova'])
        texts = [w.cget('text') for w in page.col.winfo_children() if isinstance(w, tk.Label)]
        heading = strings.t('apps.agent').upper()
        self.assertIn(heading, texts)
        self.assertLess(texts.index(strings.t('apps.spark').upper()), texts.index(heading))
        self.assertLess(texts.index(heading), texts.index(strings.t('apps.others').upper()))
        intro = strings.t('apps.agent.intro')
        self.assertTrue(any(intro in str(t) for t in texts) or self.has_text(page, intro))

    def has_text(self, page, text):
        stack = list(page.col.winfo_children())
        while stack:
            w = stack.pop()
            stack.extend(w.winfo_children())
            try:
                if text in str(w.cget('text')):
                    return True
            except tk.TclError:
                pass
        return False

    def test_next_through_every_page_writes_done(self):
        self.app = self.App()
        self.pump()
        self.assertFalse(os.path.exists(self.done_file()))
        for expected in sparkwelcome.PAGES[1:]:
            self.app.next()
            self.pump(0.1)
            self.assertEqual(self.app.page, expected)
        self.assertTrue(os.path.exists(self.done_file()))
        self.assertFalse(os.path.exists(os.path.join(self.config, 'spark-welcome',
                                                     'show-at-login')))
        self.app.next()                                     # "Close" on the last page
        self.assertTrue(self.app.closing)

    def test_closing_early_writes_done(self):
        self.app = self.App('games')
        self.pump()
        self.app.close()
        self.assertTrue(os.path.exists(self.done_file()))

    def test_show_at_login_box(self):
        self.app = self.App('done')
        self.pump()
        self.app.pages['done'].show_again.set(True, fire=True)
        self.assertTrue(os.path.exists(os.path.join(self.config, 'spark-welcome',
                                                    'show-at-login')))
        with mock.patch.object(core, 'live_session', return_value=False):
            self.assertIsNone(core.skip_first_login())

    def test_ticks_and_install_states(self):
        self.app = self.App('apps')
        self.pump()
        page = self.app.pages['apps']
        self.assertEqual(self.app.footer_text(), '')
        row = page.rows[0]
        row.tick.set(True, fire=True)
        self.assertEqual(list(self.app.chosen), [row.entry.id])
        self.assertEqual(self.app.footer_text(), strings.t('list.count', n=1))
        # what the installer reports shows on the row
        job = flatpak.Job(row.entry.id, row.entry.name, flatpak.WORKING, 40)
        self.app.install_changed(job)
        self.assertIn('40%', row.state.cget('text'))
        self.assertTrue(row.tick.locked)
        job = flatpak.Job(row.entry.id, row.entry.name, flatpak.FAILED, error='no network')
        self.app.install_changed(job)
        self.pump(0.1)
        self.assertEqual(row.error.cget('text'), 'no network')
        self.assertTrue(row.retry_btn.winfo_ismapped())
        self.assertFalse(row.tick.locked)
        self.app.install_changed(flatpak.Job(row.entry.id, row.entry.name, flatpak.DONE))
        self.pump(0.1)
        self.assertTrue(row.tick.locked)
        self.assertFalse(row.retry_btn.winfo_ismapped())

    def row_for(self, page: str, app_id: str):
        return next(r for r in self.app.pages[page].rows if r.entry.id == app_id)

    def test_ticks_follow_you_across_pages(self):
        self.app = self.App('games')
        self.pump()
        self.row_for('games', 'com.valvesoftware.Steam').tick.set(True, fire=True)
        self.app.go('apps')
        self.pump(0.1)
        first = self.app.pages['apps'].rows[0]
        first.tick.set(True, fire=True)
        self.pump(0.1)
        self.assertEqual(list(self.app.chosen), ['com.valvesoftware.Steam', first.entry.id])
        self.assertEqual(self.app.footer_text(), strings.t('list.count', n=2))
        self.assertTrue(self.app.install_now_btn.winfo_ismapped())
        self.app.go('games')
        self.pump(0.1)
        self.assertTrue(self.row_for('games', 'com.valvesoftware.Steam').tick.value)
        # untick drops it from the list
        self.row_for('games', 'com.valvesoftware.Steam').tick.set(False, fire=True)
        self.assertEqual(list(self.app.chosen), [first.entry.id])

    def test_install_now_queues_the_list(self):
        self.app = self.App('apps')
        self.pump()
        rows = self.app.pages['apps'].rows
        for row in rows[:2]:
            row.tick.set(True, fire=True)
        queued = []
        with mock.patch.object(self.app.installer, 'add',
                               side_effect=lambda app_id, *_a, **_k: queued.append(app_id)):
            self.app.install_now_btn.command()
        self.pump(0.1)
        self.assertEqual(queued, [r.entry.id for r in rows[:2]])
        self.assertEqual(self.app.chosen, {})
        self.assertEqual(self.app.footer_text(), '')
        self.assertFalse(self.app.install_now_btn.winfo_ismapped())

    def test_an_app_installed_elsewhere_leaves_the_list(self):
        self.app = self.App('apps')
        self.pump()
        discord = self.row_for('apps', 'com.discordapp.Discord')
        discord.tick.set(True, fire=True)
        self.assertIn('com.discordapp.Discord', self.app.chosen)
        with mock.patch.object(self.app.installer, 'add'):
            self.app.install([discord.entry])            # the Your files page's Install button
        self.assertNotIn('com.discordapp.Discord', self.app.chosen)
        self.app.go('games')
        self.pump(0.1)
        self.row_for('games', 'com.valvesoftware.Steam').tick.set(True, fire=True)
        self.assertIn('com.valvesoftware.Steam', self.app.chosen)
        self.app._got_installed({'com.valvesoftware.Steam'})
        self.assertNotIn('com.valvesoftware.Steam', self.app.chosen)
        self.assertEqual(self.app.footer_text(), '')

    def labels_in(self, widget) -> list:
        out = []
        for child in widget.winfo_children():
            if isinstance(child, tk.Label):
                out.append(child.cget('text'))
            out += self.labels_in(child)
        return out

    def test_done_lists_what_is_left(self):
        self.app = self.App('games')
        self.pump()
        steam = self.row_for('games', 'com.valvesoftware.Steam')
        self.app.choose(steam.entry, True)                 # Steam may be on this PC already
        self.app.go('apps')
        self.pump(0.1)
        self.row_for('apps', 'com.discordapp.Discord').tick.set(True, fire=True)
        self.app.go('done')
        self.pump(0.1)
        page = self.app.pages['done']
        self.assertEqual(page.panel_state(), 'list')
        texts = self.labels_in(page.top)
        self.assertTrue(any('Steam' in x for x in texts), texts)
        self.assertTrue(any('Discord' in x for x in texts), texts)
        self.assertEqual(page.install_btn.label.cget('text'),
                         strings.t('done.list.install', n=2).upper())
        self.assertFalse(self.app.install_now_btn.winfo_ismapped())
        queued = []
        with mock.patch.object(self.app.installer, 'add',
                               side_effect=lambda app_id, *_a, **_k: queued.append(app_id)), \
                mock.patch.object(self.app.installer, 'busy', return_value=True):
            page.install_btn.command()
            self.assertEqual(queued, ['com.valvesoftware.Steam', 'com.discordapp.Discord'])
            self.assertEqual(page.panel_state(), 'busy')
            self.pump(0.1)
            self.assertTrue(page.top.winfo_ismapped())

    def test_done_offers_retry_for_a_failed_install(self):
        self.app = self.App('done')
        self.pump()
        page = self.app.pages['done']
        self.assertEqual(page.panel_state(), '')
        self.assertFalse(page.top.winfo_manager())
        job = flatpak.Job('com.discordapp.Discord', 'Discord', flatpak.FAILED, error='no network')
        self.app.installer.jobs[job.app_id] = job
        self.app.install_changed(job)
        self.pump(0.1)
        self.assertEqual(page.panel_state(), 'failed')
        self.assertIn(strings.t('done.list.failed', name='Discord'), self.labels_in(page.top))
        with mock.patch.object(self.app, 'retry') as retry:
            page.retry_btns['com.discordapp.Discord'].command()
        retry.assert_called_once_with('com.discordapp.Discord')

    def test_done_panel_keeps_still_through_percent_updates(self):
        self.app = self.App('done')
        self.pump()
        page = self.app.pages['done']
        job = flatpak.Job('com.discordapp.Discord', 'Discord', flatpak.WORKING, 10)
        with mock.patch.object(self.app.installer, 'busy', return_value=True), \
                mock.patch.object(self.app.installer, 'counts', return_value=(0, 2)):
            self.app.install_changed(job)
            before = page.top.winfo_children()
            self.assertTrue(before)
            self.app.install_changed(flatpak.Job('com.discordapp.Discord', 'Discord',
                                                 flatpak.WORKING, 55))
            self.assertEqual(page.top.winfo_children(), before)       # not rebuilt
        with mock.patch.object(self.app.installer, 'busy', return_value=True), \
                mock.patch.object(self.app.installer, 'counts', return_value=(1, 2)):
            self.app.install_changed(job)
            self.assertIn(strings.t('done.list.busy', done=2, total=2), self.labels_in(page.top))

    def test_close_with_a_list_asks(self):
        self.app = self.App('apps')
        self.pump()
        self.assertEqual(self.app.close_question(), '')
        discord = self.row_for('apps', 'com.discordapp.Discord')
        discord.tick.set(True, fire=True)
        self.assertEqual(self.app.close_question(), 'list')
        self.app.ask = True
        from sparkwelcome import app as app_mod
        with mock.patch.object(app_mod.messagebox, 'askbuttons', return_value=None) as q:
            self.app.close()
        self.assertIn('Discord', q.call_args[0][1])
        labels = [b[0] for b in q.call_args[0][2]]
        self.assertEqual(labels, [strings.t('close.cancel'), strings.t('close.close'),
                                  strings.t('close.install')])
        self.assertFalse(self.app.closing)
        with mock.patch.object(app_mod.messagebox, 'askbuttons', return_value=True), \
                mock.patch.object(self.app.installer, 'add') as add:
            self.app.close()
        add.assert_called_once()
        self.assertFalse(self.app.closing)
        self.assertEqual(self.app.chosen, {})
        discord.tick.set(True, fire=True)
        with mock.patch.object(self.app.installer, 'busy', return_value=True):
            self.assertEqual(self.app.close_question(), 'both')
        with mock.patch.object(app_mod.messagebox, 'askbuttons', return_value=False):
            self.app.close()
        self.assertTrue(self.app.closing)

    def close_text(self, jobs) -> str:
        """What the Close question says with these installer jobs running or waiting."""
        from sparkwelcome import app as app_mod
        self.app.installer.jobs.update({j.app_id: j for j in jobs})
        self.app.ask = True
        with mock.patch.object(app_mod.messagebox, 'askbuttons', return_value=None) as q, \
                mock.patch.object(app_mod.messagebox, 'askyesno', return_value=False) as yn:
            self.app.close()
        self.assertFalse(self.app.closing)
        return (q.call_args or yn.call_args)[0][1]

    def test_close_says_what_stops(self):
        self.app = self.App('apps')
        self.pump()
        steam = flatpak.Job('com.valvesoftware.Steam', 'Steam', flatpak.WORKING)
        jagex_waiting = flatpak.Job('games.jagex', 'RuneLite', flatpak.QUEUED, games='jagex')
        text = self.close_text([steam, jagex_waiting])          # busy only
        self.assertIn(strings.t('close.stops'), text)
        self.assertNotIn('Spark Games', text)                   # the waiting one stops too
        self.row_for('apps', 'com.discordapp.Discord').tick.set(True, fire=True)
        text = self.close_text([])                              # list and busy
        self.assertIn('Discord', text)
        self.assertIn(strings.t('close.stops'), text)
        self.app.installer.jobs.clear()
        jagex = flatpak.Job('games.jagex', 'RuneLite', flatpak.WORKING, games='jagex')
        text = self.close_text([jagex])
        self.assertIn(strings.t('close.stops_jagex'), text)

    def test_copy_matches_the_rows(self):
        # the Games heading covers both launcher rows; the last page doesn't claim all is done
        self.assertNotIn('Steam', strings.t('games.launchers'))
        self.assertNotIn(strings.t('done.title').lower(), ("you're set", "c'est prêt"))

    def test_installs_use_the_window_language(self):
        self.app = self.App('apps')
        self.pump()
        entry = self.app.entry('run.amazon-music')
        with mock.patch.object(self.app.installer, 'add') as add:
            self.app.install([entry])
        self.assertEqual(add.call_args[0][1], entry.label(strings.LANG))

    def test_drives_page(self):
        found = [drives.WindowsDrive('C', '', '/dev/x1', '/var/mnt/c', 'rw', ''),
                 drives.WindowsDrive('D', 'Scrap', '/dev/x2', '/var/mnt/d', 'ro', ''),
                 drives.WindowsDrive('', 'Old', '/dev/x3', '', 'off', 'locked with BitLocker')]
        other = [drives.OtherDrive('sdb1', '/dev/sdb1', 'exfat', 'Photos', 'AB-12', '', 2 ** 40, ()),
                 drives.OtherDrive('sdb2', '/dev/sdb2', 'ext4', 'Done', 'u', '', 2 ** 30,
                                   ('/var/mnt/done',), True)]
        added = []

        def fake_add(d, point):
            added.append((d.name, point))
            d.added, d.mountpoints = True, (point,)
            return point, ''
        with mock.patch.object(drives, 'windows_drives', return_value=found), \
                mock.patch.object(drives, 'list_other_drives', return_value=(other, '')), \
                mock.patch.object(drives, 'taken_names', return_value={'c', 'd'}), \
                mock.patch.object(drives, 'add_drive', side_effect=fake_add):
            self.app = self.App('drives')
            page = self.app.pages['drives']
            self.assertTrue(self.pump(10, until=lambda: page.ticks and not self.app._busy))
            self.assertEqual(len(page.win_area.winfo_children()), 4)   # 3 drives + the note
            self.assertEqual(list(page.ticks), ['/dev/sdb1'])            # the added one has none
            self.assertTrue(page.ticks['/dev/sdb1'].value)
            self.assertTrue(page.add_btn.enabled)
            page.ticks['/dev/sdb1'].set(False, fire=True)
            self.assertFalse(page.add_btn.enabled)
            page.ticks['/dev/sdb1'].set(True, fire=True)
            page.add()
            self.assertTrue(self.pump(10, until=lambda: not page.adding and not self.app._busy))
        self.assertEqual(added, [('sdb1', '/var/mnt/photos')])

    def test_buttons_name_their_action(self):
        def text(btn):
            return btn.label.cget('text')
        other = [drives.OtherDrive('sdb1', '/dev/sdb1', 'exfat', 'Photos', 'AB-12', '', 2 ** 40, ()),
                 drives.OtherDrive('sdb2', '/dev/sdb2', 'ext4', 'Music', 'u', '', 2 ** 30, ())]
        with mock.patch.object(drives, 'windows_drives', return_value=[]), \
                mock.patch.object(drives, 'list_other_drives', return_value=(other, '')), \
                mock.patch.object(drives, 'taken_names', return_value=set()):
            self.app = self.App('drives')
            page = self.app.pages['drives']
            self.assertTrue(self.pump(10, until=lambda: page.ticks and not self.app._busy))
            self.assertEqual(text(page.add_btn), strings.t('drives.add', n=2).upper())
            page.ticks['/dev/sdb2'].set(False, fire=True)
            self.assertEqual(text(page.add_btn), strings.t('drives.add_one').upper())
            page.ticks['/dev/sdb1'].set(False, fire=True)
            self.assertEqual(text(page.add_btn), strings.t('drives.add_none').upper())
        root = tempfile.mkdtemp()
        for folder in ('Documents', 'Pictures', 'Downloads'):
            touch(os.path.join(root, 'Users', 'Ann', folder, 'a.txt'), b'x')
        os.makedirs(os.path.join(root, 'Windows', 'System32', 'config'))
        part = windows.Partition('sdz1', '/dev/sdz1', 'ntfs', 'Windows', root, 10 ** 9)
        with mock.patch.object(windows, 'list_partitions', return_value=([part], '')):
            self.app.go('windows')
            page = self.app.pages['windows']
            self.assertTrue(self.pump(10, until=lambda: page.drives.winfo_children()
                                      and not self.app._busy))
            page.mount(part)
            self.assertTrue(self.pump(10, until=lambda: page.user is not None
                                      and not self.app._busy))
            self.assertFalse(page.ticks['Downloads'].value)
            self.assertEqual(text(page.copy_btn), strings.t('win.copy', n=2).upper())
            page.ticks['Downloads'].set(True, fire=True)
            self.assertEqual(text(page.copy_btn), strings.t('win.copy', n=3).upper())
            page.ticks['Documents'].set(False, fire=True)
            page.ticks['Pictures'].set(False, fire=True)
            self.assertEqual(text(page.copy_btn), strings.t('win.copy_one').upper())
            page.ticks['Downloads'].set(False, fire=True)
            self.assertEqual(text(page.copy_btn), strings.t('win.copy_none').upper())

    def test_erase_page_lists_what_stays(self):
        found = [drives.WindowsDrive('C', '', '/dev/x1', '/var/mnt/c', 'rw', ''),
                 drives.WindowsDrive('E', 'Games', '/dev/x2', '/var/mnt/e', 'rw', '')]
        with mock.patch.object(drives, 'windows_drives', return_value=found):
            self.app = self.App('erase')
            self.pump()
        page = self.app.pages['erase']
        self.assertEqual(len(page.drive_area.winfo_children()), 2)       # C: goes, E: stays

    def test_toggle_reads_as_a_tick_box(self):
        self.app = self.App('done')
        self.pump()
        box = self.app.pages['done'].show_again
        self.assertFalse(box.value)
        box.label.focus_force()
        box.label.event_generate('<space>')
        self.pump(0.1)
        self.assertTrue(box.value)

    def test_windows_page_with_a_fake_drive(self):
        root = tempfile.mkdtemp()
        touch(os.path.join(root, 'Users', 'Ann', 'Documents', 'a.txt'), b'hello')
        touch(os.path.join(root, 'Users', 'Ann', 'Pictures', 'p.jpg'), b'jpg')
        make_hive_keys(os.path.join(root, 'Windows', 'System32', 'config', 'SOFTWARE'), {
            switch.UNINSTALL + '\\Discord': {'DisplayName': reg_sz('Discord')},
            switch.UNINSTALL + '\\Paint': {'DisplayName': reg_sz('Some Paint Program')},
            switch.UNINSTALL + '\\Chrome': {'DisplayName': reg_sz('Google Chrome')},
        })
        touch(os.path.join(root, 'Program Files (x86)', 'Steam', 'steamapps', 'common', 'Hades',
                           'Hades.exe'))
        home = tempfile.mkdtemp()
        part = windows.Partition('sdz1', '/dev/sdz1', 'ntfs', 'Windows', root, 10 ** 9)
        with mock.patch.object(windows, 'list_partitions', return_value=([part], '')), \
                mock.patch.object(windows, 'destination',
                                  side_effect=lambda f: os.path.join(home, f.fallback)):
            self.app = self.App('windows')
            page = self.app.pages['windows']
            self.assertTrue(self.pump(10, until=lambda: page.drives.winfo_children()
                                      and not self.app._busy))
            page.mount(part)
            self.assertTrue(self.pump(10, until=lambda: page.user is not None
                                      and not self.app._busy))
            self.assertEqual(sorted(page.ticks), ['Documents', 'Pictures'])
            # the programs found get a line each, and installing one queues it
            self.assertIn(('app', 'com.discordapp.Discord'), page.install_btns)
            with mock.patch.object(self.app, 'install') as install:
                page.queue(self.app.entry('com.discordapp.Discord'))
            install.assert_called_once()
            self.assertFalse(page.install_btns[('app', 'com.discordapp.Discord')].enabled)
            page.copy()
            self.assertTrue(self.pump(10, until=lambda: not page.copying))
        with open(os.path.join(home, 'Documents', 'a.txt'), 'rb') as f:
            self.assertEqual(f.read(), b'hello')
        self.assertTrue(os.path.isfile(os.path.join(home, 'Pictures', 'p.jpg')))


if __name__ == '__main__':
    unittest.main()
