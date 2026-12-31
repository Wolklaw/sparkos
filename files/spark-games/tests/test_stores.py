"""Tests for the stores (Epic, GOG, Amazon), the helper-process installs, and the added
launchers. They use fake clients (tests/fixtures/clients) that print recorded output: no
network, no accounts. The real legendary, gogdl and nile were never run in these tests.

    python -m unittest discover -s files/spark-games/tests -v
"""

import base64
import hashlib
import importlib
import io
import json
import logging
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(HERE)
sys.path.insert(0, APP_DIR)
os.environ['SPARK_LANG'] = 'en'

from sparkgames import (clients, egl, fixtures, jobs, launch, launchers, library, minecraft,  # noqa: E402
                        proton, registry, stores, strings)
from sparkgames.core import Game, data_dir, write_json  # noqa: E402

TOKEN = 'fake-secret-token-123'
ENV_NAMES = ('XDG_STATE_HOME', 'XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME',
             'SPARK_GAMES_LEGENDARY', 'SPARK_GAMES_GOGDL', 'SPARK_GAMES_NILE',
             'FAKE_CLIENT_LOG', 'FAKE_FAIL', 'FAKE_SLOW', 'SPARK_GAMES_PROTON', 'UMU_FOLDERS_PATH')


def fake_which(*present):
    return lambda name: f'/usr/bin/{name}' if name in present else None


class ListHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


class StoreCase(unittest.TestCase):
    """A scratch home, XDG folders and fake clients for each test."""

    def setUp(self):
        self.saved = {n: os.environ.get(n) for n in ENV_NAMES}
        self.tmp = tempfile.mkdtemp(prefix='spark-games-stores-')
        for var in ('XDG_STATE_HOME', 'XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME'):
            os.environ[var] = os.path.join(self.tmp, var.lower())
        bin_dir = os.path.join(self.tmp, 'bin')
        shutil.copytree(os.path.join(HERE, 'fixtures', 'clients'), bin_dir)
        for name in ('legendary', 'gogdl', 'nile'):
            os.chmod(os.path.join(bin_dir, name), 0o755)
            os.environ[f'SPARK_GAMES_{name.upper()}'] = os.path.join(bin_dir, name)
        self.calls = os.path.join(self.tmp, 'calls.log')
        os.environ['FAKE_CLIENT_LOG'] = self.calls
        os.environ.pop('FAKE_FAIL', None)
        os.environ.pop('FAKE_SLOW', None)
        os.environ['SPARK_GAMES_PROTON'] = 'off'       # ProtonTests turn it back on
        os.environ.pop('UMU_FOLDERS_PATH', None)
        self.home = fixtures.materialize(os.path.join(self.tmp, 'home'))
        self.handler = ListHandler()
        logging.getLogger('spark-games').addHandler(self.handler)
        logging.getLogger('spark-games').setLevel(logging.INFO)

    def tearDown(self):
        logging.getLogger('spark-games').removeHandler(self.handler)
        for name, value in self.saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        shutil.rmtree(self.tmp, ignore_errors=True)

    def calls_made(self):
        if not os.path.exists(self.calls):
            return []
        with open(self.calls) as f:
            return [json.loads(line) for line in f if line.strip()]

    def sign_in_epic(self):
        self.assertEqual(stores.finish_signin('epic', json.dumps(
            {'authorizationCode': 'a' * 32, 'redirectUrl': 'x'})), '')

    def make_heroic_dirs(self):
        for sub in ('Celeste', 'The Witcher Enhanced Edition', 'Amazon Example'):
            os.makedirs(os.path.join(self.home, 'Games', 'Heroic', sub), exist_ok=True)

    def tree(self, folder):
        out = {}
        for root, dirs, files in os.walk(folder):
            for name in dirs + files:
                path = os.path.join(root, name)
                out[path] = os.lstat(path).st_mtime_ns
        return out

    def run_job(self, **spec):
        spec.setdefault('id', jobs.new_id())
        return spec['id'], jobs.run_job(spec)

    def wait_for(self, job_id, states, timeout=20):
        end = time.time() + timeout
        job = None
        while time.time() < end:
            job = jobs.read_job(job_id)
            if job and job['state'] in states:
                return job
            time.sleep(0.1)
        self.fail(f'job stayed {job and job["state"]}, wanted {states}')


class CodeTests(unittest.TestCase):
    def test_epic_codes(self):
        code = 'b' * 32
        self.assertEqual(stores.extract_code('epic', json.dumps({'authorizationCode': code})), code)
        self.assertEqual(stores.extract_code('epic', code), code)
        self.assertEqual(stores.extract_code('epic', f' "{code}" '), code)
        self.assertEqual(stores.extract_code('epic', f'{{"redirectUrl":"x", "authorizationCode":"{code}"}}'),
                         code)
        self.assertEqual(stores.extract_code('epic', 'hello world'), '')
        self.assertEqual(stores.extract_code('epic', ''), '')

    def test_gog_and_amazon_codes(self):
        url = 'https://embed.gog.com/on_login_success?origin=client&code=abc123DEF456ghi789'
        self.assertEqual(stores.extract_code('gog', url), 'abc123DEF456ghi789')
        self.assertEqual(stores.extract_code('gog', 'abc123DEF456ghi789'), 'abc123DEF456ghi789')
        self.assertEqual(stores.extract_code('gog', 'https://example.com/?nothing=1'), '')
        amazon = ('https://www.amazon.com/ap/maplanding?openid.oa2.authorization_code=ANabcdef'
                  '%2Bxyz&openid.mode=x')
        self.assertEqual(stores.extract_code('amazon', amazon), 'ANabcdef+xyz')
        self.assertEqual(stores.extract_code('amazon', 'short'), '')

    def test_scrub_hides_tokens(self):
        text = stores.scrub('failed -AUTH_PASSWORD=abc123 and access_token: "zzz" ok')
        self.assertNotIn('abc123', text)
        self.assertNotIn('zzz', text)
        self.assertIn('ok', text)


class SignInTests(StoreCase):
    def test_epic_sign_in_out_and_modes(self):
        self.assertFalse(stores.signed_in('epic'))
        self.assertEqual(stores.finish_signin('epic', 'not a code'), 'signin_bad_code')
        self.assertEqual(stores.finish_signin('epic', 'bad' + 'x' * 25), 'signin_failed')
        self.sign_in_epic()
        self.assertTrue(stores.signed_in('epic'))
        self.assertEqual(stores.account_name('epic'), 'Fake Player')
        accounts = os.path.join(self.tmp, 'xdg_config_home', 'spark-games', 'accounts')
        self.assertEqual(stat.S_IMODE(os.stat(accounts).st_mode), 0o700)
        user = os.path.join(accounts, 'epic', 'user.json')
        self.assertEqual(stat.S_IMODE(os.stat(user).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(user)).st_mode), 0o700)
        stores.sign_out('epic')
        self.assertFalse(stores.signed_in('epic'))

    def test_no_token_or_code_in_the_log(self):
        code = 'c' * 32
        stores.finish_signin('epic', code)
        stores.refresh_owned('epic', force=True)
        text = '\n'.join(self.handler.lines)
        self.assertNotIn(TOKEN, text)
        self.assertNotIn(code, text)

    def test_gog_sign_in(self):
        self.assertEqual(stores.finish_signin(
            'gog', 'https://embed.gog.com/on_login_success?origin=client&code=abcdefghij0123456789'),
            '')
        self.assertTrue(stores.signed_in('gog'))
        path = clients.gog_auth_file()
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        argv = self.calls_made()[0]
        self.assertEqual(argv[:2], ['gogdl', '--auth-config-path'])

    def test_amazon_sign_in(self):
        pending = stores.begin_signin('amazon')
        self.assertTrue(pending['url'].startswith('https://www.amazon.com/'))
        self.assertEqual(pending['state']['code_verifier'], 'verifier')
        # Amazon lands on its store's home page, the code in the address
        url = ('https://www.amazon.com/?openid.assoc_handle=amzn_sonic_games_launcher'
               '&openid.claimed_id=https%3A%2F%2Fwww.amazon.com%2Fap%2Fid%2Famzn1.account.X'
               '&openid.oa2.authorization_code=ANabcdefghij0123&openid.mode=id_res')
        self.assertEqual(stores.finish_signin('amazon', url, pending['state']), '')
        self.assertTrue(stores.signed_in('amazon'))
        self.assertEqual(stores.account_name('amazon'), 'Fake Amazon')
        register = [c for c in self.calls_made() if c[1] == 'register'][0]
        self.assertIn('verifier', register)
        stores.sign_out('amazon')
        self.assertFalse(stores.signed_in('amazon'))


class OwnedTests(StoreCase):
    def test_epic_owned_cached_and_updates(self):
        self.sign_in_epic()
        registry.add_game('epic:Sugar', {'store': 'epic', 'app': 'Sugar', 'title': 'Celeste',
                                         'path': '/x', 'version': '1.4.0.0', 'via': 'heroic'})
        data = stores.refresh_owned('epic')
        self.assertEqual([g['app'] for g in data['games']], ['Sugar', 'Fox'])   # no Mac-only, no UE sample
        self.assertEqual(data['updates'], ['Sugar'])
        self.assertEqual(data['games'][0]['art'], 'https://cdn.example.invalid/celeste.jpg')
        before = len([c for c in self.calls_made() if c[0] == 'legendary' and 'list' in c])
        stores.refresh_owned('epic')                       # fresh cache: no client call
        after = len([c for c in self.calls_made() if c[0] == 'legendary' and 'list' in c])
        self.assertEqual(before, after)
        stores.refresh_owned('epic', force=True)           # F5
        self.assertEqual(len([c for c in self.calls_made() if 'list' in c]), after + 1)
        self.assertFalse(stores.owned_stale('epic'))
        stale = stores.load_owned('epic')
        stale['fetched'] -= 2 * 24 * 3600
        with open(stores.owned_path('epic'), 'w') as f:
            json.dump(stale, f)
        self.assertTrue(stores.owned_stale('epic'))

    def test_not_signed_in_raises(self):
        with self.assertRaises(clients.ClientError) as ctx:
            stores.refresh_owned('epic', force=True)
        self.assertEqual(ctx.exception.kind, 'signin')

    def test_gog_owned_from_the_account_api(self):
        stores.finish_signin('gog', 'https://embed.gog.com/on_login_success?origin=client&code=abcdefghij0123456789')
        pages = {1: {'totalPages': 2, 'products': [
            {'id': 1207658930, 'title': 'The Witcher', 'image': '//images.gog.example/abc',
             'worksOn': {'Windows': True, 'Linux': True, 'Mac': False}}]},
                 2: {'totalPages': 2, 'products': [{'id': 7, 'title': 'Other', 'image': ''}]}}

        def get(url, token):
            self.assertEqual(token, TOKEN)
            if 'userData' in url:
                return {'username': 'gogger'}
            return pages[int(url.rsplit('=', 1)[1])]

        with mock.patch.object(stores, '_get_json', get):
            data = stores.refresh_owned('gog', force=True)
        self.assertEqual([g['app'] for g in data['games']], ['1207658930', '7'])
        self.assertEqual(data['games'][0]['art'], 'https://images.gog.example/abc.jpg')
        self.assertEqual(data['name'], 'gogger')
        self.assertEqual(stores.account_name('gog'), 'gogger')

    def test_amazon_owned_and_updates(self):
        pending = stores.begin_signin('amazon')
        stores.finish_signin('amazon', 'https://www.amazon.com/ap/maplanding?openid.oa2.authorization_code=ANabcdefghij0123',
                             pending['state'])
        data = stores.refresh_owned('amazon', force=True)
        self.assertEqual(len(data['games']), 2)
        self.assertEqual(data['updates'], ['amzn1.adg.product.0000-example'])

    def test_covers_download_is_limited_to_https_and_cached(self):
        self.sign_in_epic()
        stores.refresh_owned('epic')

        class Response(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        with mock.patch('urllib.request.urlopen', lambda *a, **k: Response(b'\xff\xd8jpeg')):
            self.assertEqual(stores.fetch_covers('epic'), 1)
            self.assertEqual(stores.fetch_covers('epic'), 0)
        item = stores.load_owned('epic')['games'][0]
        self.assertTrue(os.path.isfile(stores.cover_file(item['art'])))

    def test_cover_url_with_spaces_does_not_stop_the_others(self):
        # Epic's CDN has file names with spaces; http.client refused them and the
        # error stopped every cover after that one
        import http.client
        self.sign_in_epic()
        data = stores.refresh_owned('epic')
        games = data['games']
        self.assertGreaterEqual(len(games), 2)
        games[0]['art'] = 'https://cdn1.epicgames.com/x/item/broken.png'
        games[1]['art'] = 'https://cdn1.epicgames.com/x/item/AC KINGDOM_Key Art_640x854.png'
        with open(stores.owned_path('epic'), 'w') as f:
            json.dump(data, f)
        self.assertTrue(stores.missing_covers('epic'))
        asked = []

        class Response(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def urlopen(request, **_k):
            asked.append(request.full_url)
            if ' ' in request.full_url:
                raise http.client.InvalidURL('control characters')
            if 'broken' in request.full_url:
                raise http.client.RemoteDisconnected('gone')
            return Response(b'\xff\xd8jpeg')

        with mock.patch('urllib.request.urlopen', urlopen):
            stores.fetch_covers('epic')
        # the failed one comes first; the one after it still downloads, with its spaces encoded
        self.assertIn('https://cdn1.epicgames.com/x/item/AC%20KINGDOM_Key%20Art_640x854.png', asked)
        self.assertTrue(os.path.isfile(stores.cover_file(games[1]['art'])))
        self.assertFalse(os.path.isfile(stores.cover_file(games[0]['art'])))

    def test_safe_url(self):
        self.assertEqual(stores.safe_url('https://a.example/p q/r%20s.png?w=1&h=2'),
                         'https://a.example/p%20q/r%20s.png?w=1&h=2')


class LibraryTests(StoreCase):
    def test_owned_games_are_greyed_and_never_twice(self):
        self.sign_in_epic()
        stores.refresh_owned('epic')
        self.make_heroic_dirs()
        before = library.scan_all(self.home)
        epic = {g.key: g for g in before.games if g.source == 'epic'}
        self.assertEqual(set(epic), {'epic:Sugar', 'epic:Fox'})
        self.assertTrue(epic['epic:Sugar'].installed)           # Heroic's copy wins over the owned entry
        self.assertEqual(epic['epic:Sugar'].launcher, 'heroic')
        self.assertFalse(epic['epic:Fox'].installed)
        self.assertEqual(epic['epic:Fox'].launcher, 'spark')
        stores.take_over(self.home, 'epic')
        after = library.scan_all(self.home)
        keys = [g.key for g in after.games]
        self.assertEqual(len(keys), len(set(keys)))
        sugar = [g for g in after.games if g.key == 'epic:Sugar']
        self.assertEqual(len(sugar), 1)
        self.assertEqual(sugar[0].launcher, 'spark')
        self.assertTrue(sugar[0].installed)

    def test_cache_keeps_installed_flag(self):
        self.sign_in_epic()
        stores.refresh_owned('epic')
        result = library.scan_all(self.home)
        library.save_cache(result)
        again = library.load_cache()
        fox = [g for g in again.games if g.key == 'epic:Fox'][0]
        self.assertFalse(fox.installed)

    def test_existing_counts_unchanged(self):
        counts = {}
        for game in library.scan_all(self.home).games:
            counts[game.source] = counts.get(game.source, 0) + 1
        for source, expected in fixtures.EXPECTED.items():
            self.assertEqual(counts.get(source, 0), expected, source)


class TakeoverTests(StoreCase):
    def test_takes_over_without_touching_heroics_files(self):
        self.sign_in_epic()
        self.make_heroic_dirs()
        heroic_dir = os.path.join(self.home, '.var', 'app', 'com.heroicgameslauncher.hgl')
        games_dir = os.path.join(self.home, 'Games', 'Heroic')
        snapshot = (self.tree(heroic_dir), self.tree(games_dir))
        found = stores.takeable(self.home)
        self.assertEqual(sorted(g['store'] for g in found), ['epic', 'gog'])     # Amazon: not signed in
        self.assertEqual(stores.take_over(self.home, 'epic'), (1, 0))
        self.assertEqual(stores.take_over(self.home, 'gog'), (1, 0))
        self.assertEqual(stores.take_over(self.home, 'epic'), (0, 0))            # already ours
        games = registry.load()['games']
        self.assertEqual(set(games), {'epic:Sugar', 'gog:1207658930'})           # the DLC is skipped
        self.assertEqual(games['epic:Sugar']['via'], 'heroic')
        self.assertEqual(games['epic:Sugar']['version'], '1.4.0.0')
        self.assertEqual(games['gog:1207658930']['platform'], 'linux')
        self.assertEqual((self.tree(heroic_dir), self.tree(games_dir)), snapshot)
        imports = [c for c in self.calls_made() if 'import' in c]
        self.assertEqual(len(imports), 1)
        self.assertIn('--disable-check', imports[0])
        self.assertFalse([c for c in self.calls_made() if c[0] == 'gogdl'])      # nothing downloaded

    def test_missing_folder_is_not_offered(self):
        self.sign_in_epic()                       # the fixture game folders don't exist yet
        self.assertEqual(stores.takeable(self.home), [])

    def test_uninstall_of_a_taken_over_game_keeps_the_files(self):
        self.sign_in_epic()
        self.make_heroic_dirs()
        stores.take_over(self.home, 'epic')
        path = registry.load()['games']['epic:Sugar']['path']
        open(os.path.join(path, 'save.dat'), 'w').write('x')
        self.assertEqual(stores.uninstall('epic:Sugar'), '')
        self.assertTrue(os.path.isfile(os.path.join(path, 'save.dat')))
        self.assertNotIn('epic:Sugar', registry.load()['games'])
        self.assertTrue([c for c in self.calls_made() if 'uninstall' in c and '--keep-files' in c])

    def test_delete_only_inside_the_games_folders(self):
        root = os.path.join(self.tmp, 'Games', 'gog')
        inside = os.path.join(root, 'Game')
        outside = os.path.join(self.tmp, 'precious')
        for path in (inside, outside):
            os.makedirs(path)
        registry.add_game('gog:1', {'store': 'gog', 'app': '1', 'title': 'a', 'path': inside,
                                    'root': root, 'via': 'spark'})
        registry.add_game('gog:2', {'store': 'gog', 'app': '2', 'title': 'b', 'path': outside,
                                    'root': root, 'via': 'spark'})
        self.assertEqual(stores.uninstall('gog:1'), '')
        self.assertFalse(os.path.exists(inside))
        self.assertEqual(stores.uninstall('gog:2'), 'err_uninstall_outside')
        self.assertTrue(os.path.exists(outside))
        self.assertFalse(stores.safe_to_delete(root, [root]))
        self.assertFalse(stores.safe_to_delete(root + '-evil/x', [root]))


class JobTests(StoreCase):
    def spec(self, kind='install', store='epic', app='Fox', title='Free Fox Game'):
        root = os.path.join(self.tmp, 'Games', store)
        return dict(kind=kind, store=store, app=app, key=f'{store}:{app}', title=title, root=root,
                    path=stores.target_dir(store, title, root))

    def test_parse_line_reads_both_clients_formats(self):
        state = {}
        self.assertTrue(jobs.parse_line('[DLManager] INFO: = Progress: 12.50% (5/40), Running for '
                                        '00:00:01, ETA: 00:01:07', state))
        self.assertEqual((state['percent'], state['eta']), (12.5, '1:07'))
        self.assertTrue(jobs.parse_line('[DLManager] INFO:  + Download\t- 14.54 MiB/s (raw)', state))
        self.assertEqual(state['speed'], '14.54 MiB/s')
        self.assertFalse(jobs.parse_line('unrelated', state))

    def test_epic_launcher_installs_show_as_installed(self):
        base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, base)
        folder = os.path.join(base, 'Games', 'Fortnite')
        os.makedirs(folder)
        os.makedirs(os.path.dirname(egl.records_path(base)))
        rec = {'installationId': 'A1', 'dir': folder, 'namespace': 'fn', 'itemId': 'abc',
               'artifactId': 'Fortnite'}

        def write(*lines):
            with open(egl.records_path(base), 'w') as f:
                f.write(''.join(json.dumps(x) + '\n' for x in lines) + '{"half a li')

        write({'version': 1}, dict(rec, complete=False))
        self.assertEqual(egl.scan(base, []), [])          # still downloading
        write({'version': 1}, dict(rec, complete=False), dict(rec, complete=True))
        game = egl.scan(base, [])[0]
        self.assertEqual((game.key, game.installed, game.launcher, game.install_dir),
                         ('epic:Fortnite', True, 'epicapp', folder))
        plan = launch.plan(game, which=lambda name: '/usr/bin/' + name)
        self.assertEqual(plan.argv, ['/usr/bin/epic-games-launcher',
                         'com.epicgames.launcher://apps/fn:abc:Fortnite?action=launch'])
        os.rmdir(folder)
        self.assertEqual(egl.scan(base, []), [])          # uninstalled

    def test_epic_install_records_the_game(self):
        job_id, code = self.run_job(**self.spec())
        self.assertEqual(code, 0)
        job = jobs.read_job(job_id)
        self.assertEqual((job['state'], job['percent']), ('done', 100.0))
        rec = registry.load()['games']['epic:Fox']
        self.assertTrue(rec['path'].endswith('FoxGame'))
        self.assertEqual((rec['version'], rec['via']), ('2.0', 'spark'))
        install = [c for c in self.calls_made() if 'install' in c][0]
        self.assertIn('--base-path', install)
        self.assertIn('-y', install)
        self.assertIn('--skip-sdl', install)

    def test_gog_and_amazon_install(self):
        stores.finish_signin('gog', 'https://embed.gog.com/on_login_success?origin=client&code=abcdefghij0123456789')
        _i, code = self.run_job(**self.spec(store='gog', app='7', title='Other'))
        self.assertEqual(code, 0)
        rec = registry.load()['games']['gog:7']
        self.assertTrue(os.path.isfile(os.path.join(rec['path'], 'game.exe')))
        pending = stores.begin_signin('amazon')
        stores.finish_signin('amazon', 'https://www.amazon.com/ap/maplanding?openid.oa2.authorization_code=ANabcdefghij0123',
                             pending['state'])
        _i, code = self.run_job(**self.spec(store='amazon', app='amzn1.adg.product.1111-other',
                                            title='Other'))
        self.assertEqual(code, 0)
        self.assertEqual(registry.load()['games']['amazon:amzn1.adg.product.1111-other']['version'], '7')

    def test_update_and_verify_use_the_right_arguments(self):
        self.run_job(**self.spec())
        self.run_job(**self.spec(kind='update'))
        self.run_job(**self.spec(kind='verify'))
        installs = [c for c in self.calls_made() if 'install' in c]
        self.assertIn('--update-only', installs[1])
        self.assertIn('--repair', installs[2])
        self.assertEqual(stores.job_args('update', 'gog', '7', '/p')[0], 'update')
        self.assertEqual(stores.job_args('verify', 'gog', '7', '/p')[0], 'repair')
        self.assertEqual(stores.job_args('verify', 'amazon', 'a', '/p')[0], 'verify')

    def test_failures_become_plain_codes_without_secrets(self):
        os.environ['FAKE_FAIL'] = 'space'
        job_id, code = self.run_job(**self.spec())
        self.assertEqual(code, 1)
        self.assertEqual(jobs.read_job(job_id)['message'], 'err_space')
        self.assertNotIn('epic:Fox', registry.load()['games'])
        os.environ['FAKE_FAIL'] = 'crash'
        job_id, _c = self.run_job(**self.spec())
        job = jobs.read_job(job_id)
        self.assertEqual(job['message'], 'err_job_failed')
        self.assertNotIn('abc123', json.dumps(job))

    def test_info_sizes(self):
        self.assertEqual(stores.install_info('epic', 'Fox'), (1048576, 2097152))
        stores.finish_signin('gog', 'https://embed.gog.com/on_login_success?origin=client&code=abcdefghij0123456789')
        self.assertEqual(stores.install_info('gog', '7'), (3145728, 6291456))
        self.assertEqual(stores.install_info('amazon', 'a'), (2097152, 4194304))

    def test_pause_resume_cancel_in_a_helper_process(self):
        os.environ['FAKE_SLOW'] = '1'
        job_id = jobs.spawn(self.spec())
        job = self.wait_for(job_id, ('running',))
        end = time.time() + 10
        while job['percent'] == 0 and time.time() < end:
            time.sleep(0.1)
            job = jobs.read_job(job_id)
        self.assertTrue(jobs.pause(job_id))
        job = self.wait_for(job_id, ('paused',))
        frozen = job['percent']
        time.sleep(1.0)
        self.assertEqual(jobs.read_job(job_id)['percent'], frozen)
        self.assertTrue(jobs.resume(job_id))
        self.wait_for(job_id, ('running',))
        self.assertTrue(jobs.cancel(job_id))
        job = self.wait_for(job_id, ('cancelled',))
        self.assertNotIn('epic:Fox', registry.load()['games'])
        self.assertFalse(jobs.cancel(job_id))                 # nothing left to cancel

    def test_one_install_per_disk_the_rest_queue(self):
        os.environ['FAKE_SLOW'] = '1'
        first = jobs.spawn(self.spec())
        self.wait_for(first, ('running',))
        second = jobs.spawn(self.spec(app='Sugar', title='Celeste'))
        time.sleep(0.8)
        self.assertEqual(jobs.read_job(second)['state'], 'queued')
        self.assertEqual(jobs.job_for('epic:Sugar')['id'], second)
        self.wait_for(first, ('done',), 30)
        self.wait_for(second, ('done',), 30)

    def test_a_dead_helper_is_reported_failed(self):
        job_id = jobs.new_id()
        from sparkgames.core import write_json
        write_json(jobs.state_path(job_id), {'id': job_id, 'state': 'running', 'pid': 2 ** 22 + 5,
                                             'key': 'k'})
        self.assertEqual(jobs.read_job(job_id)['state'], 'failed')

    def test_update_clears_the_update_flag(self):
        self.sign_in_epic()
        registry.add_game('epic:Sugar', {'store': 'epic', 'app': 'Sugar', 'title': 'Celeste',
                                         'path': self.tmp, 'version': '1.4.0.0', 'via': 'spark'})
        self.assertEqual(stores.refresh_owned('epic')['updates'], ['Sugar'])
        self.run_job(**self.spec(kind='update', app='Sugar', title='Celeste'))
        self.assertEqual(stores.load_owned('epic')['updates'], [])


class LaunchTests(StoreCase):
    def game(self, store, app, path=None, via='spark', **extra):
        path = path or os.path.join(self.tmp, 'installed', app)
        os.makedirs(path, exist_ok=True)
        registry.add_game(f'{store}:{app}', dict({'store': store, 'app': app, 'title': app,
                                                  'path': path, 'platform': 'Windows',
                                                  'via': via}, **extra))
        return [g for g in stores.scan_installed(self.home, []) if g.key == f'{store}:{app}'][0]

    def test_epic_command_comes_from_legendarys_json(self):
        self.sign_in_epic()
        game = self.game('epic', 'Fox')
        opts = {'mangohud': True, 'gamemode': True}
        plan = launch.plan(game, opts, fake_which('umu-run', 'gamemoderun'))
        self.assertEqual(plan.argv[:2], ['gamemoderun', '/usr/bin/umu-run'])
        self.assertEqual(plan.argv[2], '/games/fox/Fox.exe')
        self.assertIn('-user', plan.argv)
        self.assertIn('-egl', plan.argv)
        self.assertEqual(plan.env['GAMEID'], 'umu-Fox')
        self.assertEqual(plan.env['STORE'], 'egs')
        self.assertEqual(plan.env['MANGOHUD'], '1')
        self.assertEqual(plan.env['FOO'], 'bar')
        self.assertTrue(plan.env['WINEPREFIX'].startswith(os.path.join(data_dir(), 'prefixes')))
        self.assertTrue(plan.wait)
        self.assertNotIn('PROTONPATH', plan.env)
        self.assertEqual(launch.plan(game, {'ge_proton': True, 'cloud_saves': False},
                                     fake_which('umu-run')).env['PROTONPATH'], 'GE-Proton')

    def test_cloud_saves_switch_adds_sync_hooks(self):
        self.sign_in_epic()
        game = self.game('epic', 'Fox')
        on = launch.plan(game, {}, fake_which('umu-run'))
        self.assertIn('--skip-upload', on.pre[0]['argv'])
        self.assertIn('--skip-download', on.post[0]['argv'])
        off = launch.plan(game, {'cloud_saves': False}, fake_which('umu-run'))
        self.assertEqual((off.pre, off.post), ([], []))

    def test_no_umu_run_is_a_plain_error(self):
        self.sign_in_epic()
        game = self.game('epic', 'Fox')
        with self.assertRaises(launch.LaunchError) as ctx:
            launch.plan(game, {}, fake_which())
        self.assertEqual(ctx.exception.code, 'no_umu')

    def test_gog_and_amazon_commands(self):
        stores.finish_signin('gog', 'https://embed.gog.com/on_login_success?origin=client&code=abcdefghij0123456789')
        game = self.game('gog', '7')
        plan = launch.plan(game, {}, fake_which('umu-run'))
        self.assertEqual(plan.argv[1:3], ['--auth-config-path', clients.gog_auth_file()])
        self.assertEqual(plan.argv[3:5], ['launch', game.install_dir])
        self.assertIn('windows', plan.argv)
        self.assertEqual(plan.env['STORE'], 'gog')
        self.assertEqual(plan.watch_dir, game.install_dir)
        amazon = self.game('amazon', 'amzn1.adg.product.1')
        plan = launch.plan(amazon, {}, fake_which('umu-run'))
        self.assertEqual(plan.argv[1:3], ['launch', 'amzn1.adg.product.1'])
        self.assertEqual(plan.env['STORE'], 'amazon')

    def test_native_linux_gog_game_skips_umu(self):
        stores.finish_signin('gog', 'https://embed.gog.com/on_login_success?origin=client&code=abcdefghij0123456789')
        game = self.game('gog', '8', platform='linux')
        plan = launch.plan(game, {}, fake_which())
        self.assertIn('linux', plan.argv)
        self.assertNotIn('--wine', plan.argv)

    def test_not_installed_cannot_launch(self):
        game = Game(key='epic:Fox', title='Fox', source='epic', installed=False,
                    launch={'spark': True, 'store': 'epic', 'app': 'Fox'})
        with self.assertRaises(launch.LaunchError):
            launch.plan(game, {}, fake_which('umu-run'))

    def test_token_never_logged_on_start(self):
        self.sign_in_epic()
        game = self.game('epic', 'Fox')
        plan = launch.plan(game, {}, fake_which('umu-run'))
        with mock.patch('subprocess.Popen'):
            launch.start(game, {}, plan_=plan)
        self.assertNotIn(TOKEN, '\n'.join(self.handler.lines))

    def test_track_runs_before_and_after_commands(self):
        marker = os.path.join(self.tmp, 'order.txt')

        def hook(word):
            return {'argv': [sys.executable, '-c',
                             f'open({marker!r}, "a").write({word!r})'], 'env': {}}

        spec = {'key': 'k', 'title': 't', 'argv': [sys.executable, '-c',
                                                   f'open({marker!r}, "a").write("game")'],
                'wait': True, 'pre': [hook('pre,')], 'post': [hook(',post'), {'argv': ['/nonexistent']}]}
        launch.track(spec)
        self.assertEqual(open(marker).read(), 'pre,game,post')


class RunnerDownloadTests(StoreCase):
    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def setUp(self):
        super().setUp()
        os.environ.pop('SPARK_GAMES_LEGENDARY', None)
        self.data = b'#!/bin/sh\necho legendary version "0.21.1"\n' + b'x' * 5000
        self.runner = clients.Runner('legendary', '9.9', 'https://example.invalid/legendary',
                                     hashlib.sha256(self.data).hexdigest(), len(self.data), 'epic')
        patch = mock.patch.dict(clients.RUNNERS, {'legendary': self.runner})
        patch.start()
        self.addCleanup(patch.stop)
        arch = mock.patch('platform.machine', lambda: 'x86_64')
        arch.start()
        self.addCleanup(arch.stop)

    def test_download_is_checked_and_kept(self):
        self.assertIsNone(clients.find('legendary'))
        with mock.patch('urllib.request.urlopen', lambda *a, **k: self.Response(self.data)):
            path = clients.ensure('legendary')
        self.assertEqual(path, clients.pinned_path('legendary'))
        self.assertTrue(os.access(path, os.X_OK))
        self.assertEqual(clients.sha256_of(path), self.runner.sha256)
        self.assertEqual(clients.find('legendary'), path)

    def test_wrong_bytes_are_deleted(self):
        bad = bytearray(self.data)
        bad[10] ^= 1
        with mock.patch('urllib.request.urlopen', lambda *a, **k: self.Response(bytes(bad))):
            with self.assertRaises(clients.ClientError) as ctx:
                clients.ensure('legendary')
        self.assertEqual(ctx.exception.kind, 'mismatch')
        self.assertIsNone(clients.find('legendary'))
        left = [n for _r, _d, files in os.walk(clients.runners_dir()) for n in files]
        self.assertEqual(left, [])

    def test_bigger_than_pinned_is_refused(self):
        with mock.patch('urllib.request.urlopen',
                        lambda *a, **k: self.Response(self.data + b'more')):
            with self.assertRaises(clients.ClientError) as ctx:
                clients.ensure('legendary')
        self.assertEqual(ctx.exception.kind, 'mismatch')

    def test_network_failure_is_a_plain_error(self):
        import urllib.error

        def boom(*a, **k):
            raise urllib.error.URLError('no route')

        with mock.patch('urllib.request.urlopen', boom):
            with self.assertRaises(clients.ClientError) as ctx:
                clients.ensure('legendary')
        self.assertEqual(ctx.exception.kind, 'network')

    def test_pins_are_complete(self):
        for name, runner in clients.RUNNERS.items():
            if name == 'legendary':
                runner = clients.RUNNERS['legendary']
            self.assertRegex(runner.sha256 if name != 'legendary' else 'a' * 64, r'^[0-9a-f]{64}$')


class ProtonTests(StoreCase):
    """Spark Proton made from a fake UMU-Proton and a fake fix archive, with test pins."""

    Response = RunnerDownloadTests.Response
    STOCK = {'x86_64': b'MZ stock 64' + b'\0' * 100, 'i386': b'MZ stock 32' + b'\0' * 90}
    FIXED = {'x86_64': b'MZ fixed 64' + b'\1' * 100, 'i386': b'MZ fixed 32' + b'\1' * 90}

    def setUp(self):
        super().setUp()
        os.environ.pop('SPARK_GAMES_PROTON', None)
        self.fix_data = self.fix_archive()
        self.base_data = self.base_archive()
        sha = lambda b: hashlib.sha256(b).hexdigest()     # noqa: E731
        base = proton.Base('UMU-Proton-9.9-1', 'https://example.invalid/umu.tar.gz',
                           hashlib.sha512(self.base_data).hexdigest(), len(self.base_data),
                           {a: (sha(d), len(d)) for a, d in self.STOCK.items()})
        fix = proton.Fix('spark-proton-crypt32-9.9-1-1', 'https://example.invalid/fix.tar.xz',
                         sha(self.fix_data), len(self.fix_data),
                         {a: sha(d) for a, d in self.FIXED.items()})
        for name, value in (('BASE', base), ('FIX', fix)):
            patch = mock.patch.object(proton, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.fetched = []

    def serve(self, url, *a, **k):
        url = getattr(url, 'full_url', url)
        self.fetched.append(url)
        return self.Response(self.fix_data if url.endswith('fix.tar.xz') else self.base_data)

    def write_umu(self, root, name='UMU-Proton-9.9-1-x86_64', version='1795031687 UMU-Proton-9.9-1'):
        top = os.path.join(root, name)
        for arch, data in self.STOCK.items():
            dll = os.path.join(top, 'files', 'lib', 'wine', f'{arch}-windows', 'crypt32.dll')
            os.makedirs(os.path.dirname(dll), exist_ok=True)
            with open(dll, 'wb') as f:
                f.write(data)
            os.chmod(dll, 0o555)
        with open(os.path.join(top, 'proton'), 'w') as f:
            f.write('#!/usr/bin/env python3\n')
        os.chmod(os.path.join(top, 'proton'), 0o755)
        with open(os.path.join(top, 'version'), 'w') as f:
            f.write(version + '\n')
        os.makedirs(os.path.join(top, 'files', 'bin'))
        with open(os.path.join(top, 'files', 'bin', 'wine'), 'w') as f:
            f.write('wine')
        os.symlink('wine', os.path.join(top, 'files', 'bin', 'msidb'))
        os.symlink('lib', os.path.join(top, 'files', 'lib64'))
        return top

    def local_umu(self, **kw):
        # umu-run's folder: $XDG_DATA_HOME/Steam/compatibilitytools.d, not Spark Games' own
        return self.write_umu(os.path.join(os.environ['XDG_DATA_HOME'], 'Steam',
                                           'compatibilitytools.d'), **kw)

    def base_archive(self):
        stage = os.path.join(self.tmp, 'base-src')
        top = self.write_umu(stage)
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode='w:gz') as tar:
            tar.add(top, arcname=os.path.basename(top))
        shutil.rmtree(stage)
        return out.getvalue()

    def fix_archive(self, extra=None, fixed=None):
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode='w:xz') as tar:
            for arch, data in (fixed or self.FIXED).items():
                info = tarfile.TarInfo(f'spark-proton-crypt32-9.9-1-1/{arch}-windows/crypt32.dll')
                info.size, info.mode = len(data), 0o644
                tar.addfile(info, io.BytesIO(data))
            for info in extra or ():
                tar.addfile(info, io.BytesIO(b'x' * info.size))
        return out.getvalue()

    def read(self, *parts):
        with open(os.path.join(*parts), 'rb') as f:
            return f.read()

    def dll(self, top, arch):
        return os.path.join(top, 'files', 'lib', 'wine', f'{arch}-windows', 'crypt32.dll')

    def test_made_from_the_local_umu_proton_with_hard_links(self):
        base = self.local_umu()
        self.assertIsNone(proton.find())
        with mock.patch('urllib.request.urlopen', self.serve):
            path = proton.ensure()
        self.assertEqual(self.fetched, ['https://example.invalid/fix.tar.xz'])
        self.assertEqual(path, os.path.join(clients.runners_dir(), 'spark-proton-9.9-1-1'))
        self.assertEqual(proton.find(), path)
        for arch in proton.ARCHES:
            self.assertEqual(self.read(self.dll(path, arch)), self.FIXED[arch])
            self.assertEqual(self.read(self.dll(base, arch)), self.STOCK[arch])  # untouched
        self.assertEqual(os.stat(os.path.join(path, 'proton')).st_ino,
                         os.stat(os.path.join(base, 'proton')).st_ino)
        self.assertNotEqual(os.stat(self.dll(path, 'i386')).st_ino,
                            os.stat(self.dll(base, 'i386')).st_ino)
        self.assertEqual(os.readlink(os.path.join(path, 'files', 'bin', 'msidb')), 'wine')
        self.assertEqual(os.readlink(os.path.join(path, 'files', 'lib64')), 'lib')
        self.assertTrue(os.access(os.path.join(path, 'proton'), os.X_OK))
        left = [n for n in os.listdir(clients.runners_dir()) if n.startswith('.spark-proton.')
                and not n.endswith('.lock')]
        self.assertEqual(left, [])
        with mock.patch('urllib.request.urlopen', self.serve):     # ready: nothing fetched
            self.assertEqual(proton.ensure(), path)
        self.assertEqual(len(self.fetched), 1)

    def test_other_umu_proton_is_not_used(self):
        self.local_umu(version='1795031687 UMU-Proton-9.9-2')
        with mock.patch('urllib.request.urlopen', self.serve):
            with self.assertRaises(clients.ClientError) as ctx:
                proton.ensure()
        self.assertEqual(ctx.exception.kind, 'missing')
        self.assertEqual(self.fetched, [])

    def test_changed_umu_dll_is_not_used(self):
        base = self.local_umu()
        os.chmod(self.dll(base, 'x86_64'), 0o644)
        with open(self.dll(base, 'x86_64'), 'ab') as f:
            f.write(b'!')
        self.assertIsNone(proton.local_base())

    def test_umu_folders_path_is_honoured(self):
        os.environ['UMU_FOLDERS_PATH'] = os.path.join(self.tmp, 'umu-folders')
        base = self.write_umu(os.path.join(self.tmp, 'umu-folders', 'Steam', 'compatibilitytools.d'),
                              name='UMU-Proton-9.9-1')
        self.assertEqual(proton.local_base(), base)

    def test_no_local_umu_proton_downloads_nothing_at_launch(self):
        def boom(*a, **k):
            raise AssertionError('no download expected')
        with mock.patch('urllib.request.urlopen', boom):
            self.assertIsNone(proton.for_launch())
        self.assertTrue(any('Spark Proton not used' in line for line in self.handler.lines))

    def test_release_archive_is_downloaded_for_the_installer(self):
        seen = []
        with mock.patch('urllib.request.urlopen', self.serve):
            path = proton.ensure(lambda done, total: seen.append((done, total)),
                                 download_base=True)
        self.assertEqual(self.fetched, ['https://example.invalid/fix.tar.xz',
                                        'https://example.invalid/umu.tar.gz'])
        self.assertEqual(seen[-1], (len(self.base_data), len(self.base_data)))
        self.assertEqual(self.read(self.dll(path, 'x86_64')), self.FIXED['x86_64'])
        self.assertEqual(os.readlink(os.path.join(path, 'files', 'bin', 'msidb')), 'wine')

    def test_wrong_release_archive_is_refused(self):
        self.base_data = self.base_data[:-1] + bytes([self.base_data[-1] ^ 1])
        with mock.patch('urllib.request.urlopen', self.serve):
            with self.assertRaises(clients.ClientError) as ctx:
                proton.ensure(download_base=True)
        self.assertEqual(ctx.exception.kind, 'mismatch')
        self.assertEqual([n for n in os.listdir(clients.runners_dir())
                          if not n.endswith('.lock')], [])

    def test_wrong_fix_archive_is_refused_and_nothing_left(self):
        self.local_umu()
        self.fix_data = self.fix_data + b'x'
        with mock.patch('urllib.request.urlopen', self.serve):
            with self.assertRaises(clients.ClientError) as ctx:
                proton.ensure()
        self.assertEqual(ctx.exception.kind, 'mismatch')
        self.assertIsNone(proton.find())
        self.assertEqual([n for n in os.listdir(clients.runners_dir())
                          if not n.endswith('.lock')], [])

    def test_fix_archive_with_wrong_dll_is_refused(self):
        self.local_umu()
        good = self.fix_data
        self.fix_data = self.fix_archive(fixed={'x86_64': self.FIXED['x86_64'],
                                                'i386': self.STOCK['i386']})
        fix = proton.Fix(proton.FIX.name, proton.FIX.url, hashlib.sha256(self.fix_data).hexdigest(),
                         len(self.fix_data), proton.FIX.dlls)
        with mock.patch.object(proton, 'FIX', fix), \
                mock.patch('urllib.request.urlopen', self.serve):
            with self.assertRaises(clients.ClientError) as ctx:
                proton.ensure()
        self.assertEqual(ctx.exception.kind, 'mismatch')
        self.assertNotEqual(good, self.fix_data)

    def test_archive_escaping_its_folder_is_refused(self):
        self.local_umu()
        evil = tarfile.TarInfo('../../escaped')
        evil.size = 3
        self.fix_data = self.fix_archive(extra=[evil])
        fix = proton.Fix(proton.FIX.name, proton.FIX.url, hashlib.sha256(self.fix_data).hexdigest(),
                         len(self.fix_data), proton.FIX.dlls)
        with mock.patch.object(proton, 'FIX', fix), \
                mock.patch('urllib.request.urlopen', self.serve):
            with self.assertRaises(clients.ClientError) as ctx:
                proton.ensure()
        self.assertEqual(ctx.exception.kind, 'mismatch')
        self.assertFalse(os.path.exists(os.path.join(clients.runners_dir(), '..', 'escaped')))

    def test_broken_tree_is_made_again_and_old_ones_removed(self):
        self.local_umu()
        old = os.path.join(clients.runners_dir(), 'spark-proton-9.9-0-1')
        os.makedirs(old)
        with mock.patch('urllib.request.urlopen', self.serve):
            path = proton.ensure()
        self.assertFalse(os.path.exists(old))
        os.chmod(self.dll(path, 'i386'), 0o644)
        with open(self.dll(path, 'i386'), 'ab') as f:
            f.write(b'!')
        self.assertIsNone(proton.find())
        with mock.patch('urllib.request.urlopen', self.serve):
            self.assertEqual(proton.ensure(), path)
        self.assertEqual(self.read(self.dll(path, 'i386')), self.FIXED['i386'])

    def test_override(self):
        os.environ['SPARK_GAMES_PROTON'] = self.tmp
        self.assertEqual(proton.find(), self.tmp)
        os.environ['SPARK_GAMES_PROTON'] = 'off'
        self.local_umu()
        self.assertIsNone(proton.for_launch())

    def battlenet(self):
        prefix = launchers.prefix_dir('battlenet')
        exe = os.path.join(prefix, *launchers.LAUNCHERS['battlenet']['exes'][0].split('/'))
        os.makedirs(os.path.dirname(exe), exist_ok=True)
        open(exe, 'w').close()
        return [g for g in launchers.scan(self.home, []) if g.source == 'battlenet'][0]

    def test_battlenet_starts_on_spark_proton(self):
        self.local_umu()
        game = self.battlenet()
        with mock.patch('urllib.request.urlopen', self.serve):
            plan = launch.plan(game, {}, fake_which('umu-run'))
        self.assertEqual(plan.env['PROTONPATH'], proton.find())
        self.assertEqual(plan.env['GAMEID'], 'umu-battlenet')
        plan = launch.plan(game, {'ge_proton': True}, fake_which('umu-run'))
        self.assertEqual(plan.env['PROTONPATH'], 'GE-Proton')

    def test_battlenet_falls_back_to_plain_umu_proton(self):
        game = self.battlenet()
        plan = launch.plan(game, {}, fake_which('umu-run'))
        self.assertNotIn('PROTONPATH', plan.env)
        self.assertEqual(plan.argv, ['/usr/bin/umu-run', game.launch['exe']])

    def test_other_launchers_stay_on_umu_proton(self):
        self.local_umu()
        exe = os.path.join(launchers.prefix_dir('ea'),
                           *launchers.LAUNCHERS['ea']['exes'][0].split('/'))
        os.makedirs(os.path.dirname(exe), exist_ok=True)
        open(exe, 'w').close()
        game = [g for g in launchers.scan(self.home, []) if g.source == 'ea'][0]
        with mock.patch('urllib.request.urlopen', self.serve):
            plan = launch.plan(game, {}, fake_which('umu-run'))
        self.assertNotIn('PROTONPATH', plan.env)
        self.assertEqual(self.fetched, [])

    def test_real_pins_look_right(self):
        patch_free = importlib.reload(proton)
        try:
            self.assertRegex(patch_free.BASE.sha512, r'^[0-9a-f]{128}$')
            self.assertRegex(patch_free.FIX.sha256, r'^[0-9a-f]{64}$')
            for arch in patch_free.ARCHES:
                self.assertRegex(patch_free.FIX.dlls[arch], r'^[0-9a-f]{64}$')
                self.assertRegex(patch_free.BASE.dlls[arch][0], r'^[0-9a-f]{64}$')
            self.assertTrue(patch_free.FIX.url.startswith('https://github.com/Wolklaw/sparkos/'))
            self.assertIn(patch_free.FIX.name, patch_free.FIX.url)
            self.assertTrue(patch_free.tree().endswith('spark-proton-11.0-2e-1'))
            with open(os.path.join(APP_DIR, '..', '..', 'THIRD-PARTY.md'), encoding='utf-8') as f:
                text = f.read()
            for pin in (patch_free.BASE.sha512, patch_free.BASE.url,
                        patch_free.FIX.sha256, patch_free.FIX.url):
                self.assertIn(pin, text)
        finally:
            importlib.reload(proton)

    def test_build_script_makes_the_pinned_archive(self):
        """build.sh's name and UMU-Proton version are the ones proton.py pins."""
        script = os.path.join(APP_DIR, 'spark-proton', 'build.sh')
        name = subprocess.run(['bash', script, '--name'], capture_output=True, text=True,
                              check=True).stdout.strip()
        patch_free = importlib.reload(proton)
        try:
            self.assertEqual(name, patch_free.FIX.name)
            with open(script, encoding='utf-8') as f:
                self.assertIn(f'UMU_VERSION={patch_free.BASE.name.split("-", 2)[2]}\n',
                              f.read())
        finally:
            importlib.reload(proton)


class PinTests(unittest.TestCase):
    def test_real_pins_look_right(self):
        saved = {'legendary': '0.21.1', 'gogdl': '1.4.0', 'nile': '1.2.0'}
        for name, version in saved.items():
            runner = clients.RUNNERS[name]
            self.assertEqual(runner.version, version)
            self.assertRegex(runner.sha256, r'^[0-9a-f]{64}$')
            self.assertTrue(runner.url.startswith('https://github.com/'))
            self.assertGreater(runner.size, 100000)

    def test_third_party_lists_every_pin(self):
        with open(os.path.join(APP_DIR, '..', '..', 'THIRD-PARTY.md'), encoding='utf-8') as f:
            text = f.read()
        for runner in clients.RUNNERS.values():
            self.assertIn(runner.sha256, text)
            self.assertIn(runner.url, text)


class ClientReportTests(StoreCase):
    def test_report_lists_each_client_with_its_version(self):
        report = {name: (path, version) for name, path, version in clients.report()}
        self.assertEqual(set(report), {'legendary', 'gogdl', 'nile'})
        self.assertEqual(report['legendary'][1], '0.21.1')
        self.assertEqual(report['gogdl'][1], '1.4.0')

    def test_self_test_prints_the_clients(self):
        import subprocess
        env = dict(os.environ, DISPLAY=os.environ.get('DISPLAY', ''))
        done = subprocess.run([sys.executable, os.path.join(APP_DIR, 'spark_games.py'),
                               '--self-test'], capture_output=True, text=True, env=env, timeout=120)
        self.assertIn('store clients', done.stdout)
        self.assertIn('legendary: ok (0.21.1', done.stdout)


class RegistryTests(StoreCase):
    def test_concurrent_writers_lose_nothing(self):
        threads = [threading.Thread(target=registry.add_game,
                                    args=(f'epic:{i}', {'store': 'epic', 'app': str(i)}))
                   for i in range(25)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(registry.load()['games']), 25)


class LauncherTests(StoreCase):
    class Response(io.BytesIO):
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def download(self, slug, data, url=None, **kw):
        class Opener:
            def open(_s, request, timeout=0):
                return self.Response(data)

        with mock.patch('urllib.request.build_opener', lambda *a: Opener()):
            return launchers.download_installer(slug, os.path.join(self.tmp, 'dl'), url=url, **kw)

    RSI_FEED = (b"version: 2.19.3\nfiles:\n  - url: RSI Launcher-Setup-2.19.3.exe\n    sha512: c2hh\n"
                b"    size: 411505512\npath: RSI Launcher-Setup-2.19.3.exe\nsha512: c2hh\n"
                b"releaseDate: '2026-12-17T16:22:17.435Z'\n")

    def test_rsi_feed_names_the_installer(self):
        self.assertEqual(launchers.latest_installer('rsi', fetch=lambda url: self.RSI_FEED),
                         ('https://install.robertsspaceindustries.com/rel/2/'
                          'RSI%20Launcher-Setup-2.19.3.exe', 411505512, 'c2hh'))
        with self.assertRaises(launchers.InstallerError):
            launchers.latest_installer('rsi', fetch=lambda url: b"version: 2\n")

    def test_rsi_download_checked_against_its_sha512(self):
        data = b'MZ' + b'\0' * (launchers.MIN_SIZE + 10)
        good = base64.b64encode(hashlib.sha512(data).digest()).decode()
        self.assertTrue(os.path.isfile(self.download('rsi', data, sha512=good, size=len(data))))
        with self.assertRaises(launchers.InstallerError) as ctx:
            self.download('rsi', data, sha512=base64.b64encode(b'x' * 64).decode(), size=len(data))
        self.assertEqual(ctx.exception.kind, 'header')   # mapped to err_installer_bad
        with self.assertRaises(launchers.InstallerError) as ctx:
            self.download('rsi', data, sha512=good, size=len(data) + 1)
        self.assertEqual(ctx.exception.kind, 'size')
        self.assertFalse([n for n in os.listdir(os.path.join(self.tmp, 'dl'))
                          if n.startswith('rsi') and n.endswith('.part')])

    def test_rsi_runs_with_star_citizen_fixes(self):
        env = launchers.umu_env('rsi', '/p')
        self.assertEqual(env['GAMEID'], 'umu-starcitizen')
        self.assertEqual(launchers.umu_env('ea', '/p')['GAMEID'], 'umu-ea')
        self.assertGreaterEqual(launchers.LAUNCHERS['rsi']['max_size'], 411505512)

    def test_rsi_install_job_reads_the_feed_and_runs_silently(self):
        script = os.path.join(self.tmp, 'bin', 'umu-run')
        exe_rel = launchers.LAUNCHERS['rsi']['exes'][0]
        with open(script, 'w') as f:
            f.write(f'#!/bin/sh\nmkdir -p "$WINEPREFIX/$(dirname "{exe_rel}")"\n'
                    f'echo "$@" > "$WINEPREFIX/args"\n: > "$WINEPREFIX/{exe_rel}"\n')
        os.chmod(script, 0o755)
        asked = {}

        def fake_download(slug, dest, progress=None, cancel=None, url=None, **kw):
            asked.update(kw, url=url)
            os.makedirs(dest, exist_ok=True)
            path = os.path.join(dest, 'i.exe')
            open(path, 'w').write('MZ')
            return path

        feed = ('https://install.robertsspaceindustries.com/rel/2/x.exe', 1234567, 'c2hh')
        with mock.patch.object(launchers, 'real_which', lambda n: script), \
                mock.patch.object(launchers, 'latest_installer', lambda slug: feed), \
                mock.patch.object(launchers, 'download_installer', fake_download):
            job_id, code = self.run_job(kind='launcher', store='rsi', key='rsi:launcher',
                                        title='RSI Launcher', path=launchers.prefix_dir('rsi'))
        self.assertEqual((code, jobs.read_job(job_id)['state']), (0, 'done'))
        self.assertEqual(asked, {'url': feed[0], 'size': feed[1], 'sha512': feed[2]})
        args = open(os.path.join(launchers.prefix_dir('rsi'), 'args')).read().split()
        self.assertEqual(args[-1], '/S')

    def test_rsi_feed_failure_says_the_installer_is_bad(self):
        def broken(slug):
            raise launchers.InstallerError('header', 'no path')
        with mock.patch.object(launchers, 'real_which', lambda n: '/bin/true'), \
                mock.patch.object(launchers, 'latest_installer', broken):
            job_id, code = self.run_job(kind='launcher', store='rsi', key='rsi:launcher',
                                        title='RSI Launcher', path=launchers.prefix_dir('rsi'))
        self.assertEqual(jobs.read_job(job_id)['message'], 'err_installer_bad')

    def test_installer_checks(self):
        good = b'MZ' + b'\0' * (launchers.MIN_SIZE + 10)
        path = self.download('battlenet', good)
        self.assertTrue(os.path.isfile(path))
        self.assertIn(hashlib.sha256(good).hexdigest(), '\n'.join(self.handler.lines))
        with self.assertRaises(launchers.InstallerError) as ctx:
            self.download('ea', b'<html>' + b'\0' * launchers.MIN_SIZE)
        self.assertEqual(ctx.exception.kind, 'header')
        with self.assertRaises(launchers.InstallerError) as ctx:
            self.download('ea', b'MZ tiny')
        self.assertEqual(ctx.exception.kind, 'size')
        self.assertFalse([n for n in os.listdir(os.path.join(self.tmp, 'dl')) if n.startswith('ea')])
        with self.assertRaises(launchers.InstallerError) as ctx:
            self.download('ea', good, url='http://origin-a.akamaihd.net/x.exe')
        self.assertEqual(ctx.exception.kind, 'host')
        with self.assertRaises(launchers.InstallerError):
            self.download('ea', good, url='https://evil.example.com/x.exe')

    def test_redirects_stay_on_the_allowlist(self):
        handler = launchers._Redirects('battlenet')
        with self.assertRaises(launchers.InstallerError):
            handler.redirect_request(mock.Mock(), None, 302, 'x', {}, 'https://evil.example/x')
        with self.assertRaises(launchers.InstallerError):
            handler.redirect_request(mock.Mock(), None, 302, 'x', {},
                                     'http://downloader.battle.net/x')

    def test_every_launcher_has_pinned_details(self):
        for slug, info in launchers.LAUNCHERS.items():
            self.assertTrue(info['url'].startswith('https://'))
            self.assertTrue(launchers.host_allowed(slug, info['url']), slug)
            self.assertTrue(info['exes'])

    def test_jagex_is_the_native_appimage(self):
        info = launchers.LAUNCHERS['jagex']
        self.assertEqual(info['url'], 'https://rs-launcher-updates.runescape.com/production/linux/x64/'
                                      'latest/jagex-launcher-beta-linux-x86_64.AppImage')
        self.assertTrue(launchers.native('jagex'))
        self.assertTrue(launchers.host_allowed('jagex', info['url']))
        self.assertFalse(launchers.host_allowed('jagex', 'https://runescape.com.evil.example/x'))
        with self.assertRaises(launchers.InstallerError) as ctx:      # a Windows program is refused
            self.download('jagex', b'MZ' + b'\0' * launchers.MIN_SIZE)
        self.assertEqual(ctx.exception.kind, 'header')
        self.assertTrue(os.path.isfile(self.download('jagex', b'\x7fELF' + b'\0' * launchers.MIN_SIZE)))

    def test_jagex_install_tile_and_launch(self):
        def fake_download(slug, dest, progress=None, cancel=None, url=None, **kw):
            os.makedirs(dest, exist_ok=True)
            path = os.path.join(dest, 'jagex-installer.AppImage')
            with open(path, 'wb') as f:
                f.write(b'\x7fELF' + b'\0' * 64)
            return path

        with mock.patch.object(launchers, 'real_which', lambda n: None), \
                mock.patch.object(launchers, 'download_installer', fake_download):
            job_id, code = self.run_job(kind='launcher', store='jagex', key='jagex:launcher',
                                        title='Jagex Launcher', path=launchers.prefix_dir('jagex'))
        self.assertEqual((code, jobs.read_job(job_id)['state']), (0, 'done'))   # no umu needed
        exe = os.path.join(launchers.prefix_dir('jagex'), 'jagex-launcher.AppImage')
        self.assertTrue(os.access(exe, os.X_OK))
        tiles = [g for g in launchers.scan(self.home, []) if g.source == 'jagex']
        self.assertEqual([(g.key, g.title, g.launch['exe']) for g in tiles],
                         [('jagex:launcher', 'Jagex Launcher', exe)])
        self.assertEqual(launch.plan(tiles[0], which=fake_which()).argv, [exe])   # no umu-run

    def fake_wine_jagex(self):
        old = os.path.join(data_dir(), 'prefixes', 'jagex', 'drive_c', 'Program Files (x86)',
                           'Jagex Launcher', 'JagexLauncher.exe')
        os.makedirs(os.path.dirname(old))
        open(old, 'w').close()
        registry.add_launcher('jagex', {'prefix': os.path.dirname(old), 'exe': old, 'via': 'spark'})
        return old

    def test_old_wine_jagex_record_is_not_run_natively(self):
        old = self.fake_wine_jagex()
        self.assertIsNone(launchers.known('jagex', self.home))
        self.assertEqual([g for g in launchers.scan(self.home, []) if g.source == 'jagex'], [])
        self.assertTrue(os.path.isfile(old))          # left alone, not deleted

    def test_jagex_appimage_already_in_applications_gets_a_tile(self):
        mine = os.path.join(self.home, 'Applications', 'jagex-launcher-beta-linux-x86_64.AppImage')
        os.makedirs(os.path.dirname(mine), exist_ok=True)
        with open(mine, 'wb') as f:
            f.write(b'\x7fELF')
        os.chmod(mine, 0o755)
        rec = launchers.known('jagex', self.home)
        self.assertEqual((rec['exe'], rec['via']), (mine, 'user'))
        launchers.remove('jagex')
        self.assertTrue(os.path.isfile(mine))          # the user's own copy is never deleted

    def test_native_launchers_confirm_with_their_own_words(self):
        for slug in ('jagex', 'minecraft'):
            for what in ('add', 'remove'):
                key = launchers.confirm_key(slug, what)
                for table in (strings.EN, strings.FR):
                    text = table[key].format(name='X')
                    self.assertEqual('minecraft' in text.lower(), slug == 'minecraft', (slug, key))
        self.assertEqual(launchers.confirm_key('ea', 'add'), 'launcher_add_confirm')

    def test_lutris_wine_jagex_is_not_offered_for_the_native_launcher(self):
        prefix = os.path.join(self.home, 'Games', 'jagex')
        exe = os.path.join(prefix, 'drive_c', 'JagexLauncher.exe')
        os.makedirs(os.path.dirname(exe))
        open(exe, 'w').close()
        with mock.patch.object(launchers.lutris, 'roots', lambda base: [(self.home, '', False)]), \
                mock.patch.object(launchers, '_rows', lambda db: [{'slug': 'jagex-launcher',
                                                                   'configpath': 'jagex'}]), \
                mock.patch.object(launchers, 'read_game_yml', lambda p: {'prefix': prefix, 'exe': exe}):
            self.assertEqual(launchers.lutris_launchers(self.home), [])

    def test_silent_installer_says_so_and_no_window_is_promised(self):
        class Helper:
            cancelled, proc = False, None

            def __init__(self):
                self.messages = []

            def save(self, *a, **kw):
                self.messages.append(kw.get('message'))

            def finish(self, state, message='', detail=''):
                return state

        def fake_download(slug, dest, progress=None, cancel=None, url=None, **kw):
            os.makedirs(dest, exist_ok=True)
            path = os.path.join(dest, 'i.exe')
            open(path, 'w').write('MZ')
            return path
        helper = Helper()
        with mock.patch.object(launchers, 'real_which', lambda n: '/bin/true'), \
                mock.patch.object(launchers, 'latest_installer', lambda slug: ('https://x', 1, 'c2hh')), \
                mock.patch.object(launchers, 'download_installer', fake_download):
            launchers.perform(helper, {'store': 'rsi'})
        self.assertIn('installer_silent', helper.messages)
        self.assertNotIn('installer_open', helper.messages)
        from sparkgames.storeviews import job_line
        self.assertEqual(job_line({'state': 'running', 'message': 'installer_silent'}),
                         strings.tr('job_installer_silent'))
        for table in (strings.EN, strings.FR):
            ask = table[launchers.confirm_key('rsi', 'add')]
            self.assertNotIn('opens its own window', ask)         # what the Wine installers say
            self.assertNotIn('ouvre sa propre fenêtre', ask)

    def test_ea_tile_follows_an_update_to_a_new_version_folder(self):
        base = os.path.join(launchers.prefix_dir('ea'), 'drive_c', 'Program Files', 'Electronic Arts',
                            'EA Desktop')
        old = os.path.join(base, '13.9.0.1', 'EA Desktop', 'EADesktop.exe')
        os.makedirs(os.path.dirname(old))
        open(old, 'w').close()
        self.assertEqual(launchers.known('ea')['exe'], old)
        new = os.path.join(base, '13.10.0.1', 'EA Desktop', 'EADesktop.exe')
        os.makedirs(os.path.dirname(new))
        open(new, 'w').close()                      # the update left the old folder behind
        self.assertEqual(launchers.known('ea')['exe'], new)

    def test_old_wine_jagex_tile_from_the_cache_is_not_started(self):
        old = self.fake_wine_jagex()
        game = Game(key='jagex:launcher', title='Jagex Launcher', source='jagex',
                    install_dir=os.path.dirname(old), store_id='jagex',
                    launch={'spark': True, 'store': 'jagex', 'launcher': True, 'exe': old,
                            'prefix': os.path.dirname(old), 'via': 'spark'})
        with self.assertRaises(launch.LaunchError) as ctx:
            launch.plan(game, which=fake_which('umu-run'))
        self.assertEqual(ctx.exception.code, 'missing_file')

    def launcher_job(self, state, message=''):
        job_id = jobs.new_id()
        write_json(jobs.state_path(job_id), {'id': job_id, 'kind': 'launcher', 'store': 'jagex',
                                             'key': 'jagex:launcher', 'title': 'Jagex Launcher',
                                             'state': state, 'message': message, 'pid': os.getpid(),
                                             'started': time.time()})
        return job_id

    def set_job_state(self, job_id, state, message=''):
        data = jobs.read_job(job_id)
        write_json(jobs.state_path(job_id), dict(data, state=state, message=message))

    def test_add_launcher_waits_for_its_job(self):
        spawned = []

        def fake_spawn(spec):
            spawned.append(spec)
            job_id = self.launcher_job('queued')
            return job_id
        with mock.patch.object(jobs, 'spawn', side_effect=fake_spawn):
            result = jobs.add_launcher('jagex', sleep=lambda s: [self.set_job_state(j['id'], 'done')
                                                                 for j in jobs.all_jobs()])
        self.assertEqual(result, (0, ''))
        self.assertEqual([(s['kind'], s['key'], s['store']) for s in spawned],
                         [('launcher', 'jagex:launcher', 'jagex')])

    def test_add_launcher_reuses_a_running_job(self):
        job_id = self.launcher_job('running')
        with mock.patch.object(jobs, 'spawn', side_effect=AssertionError('second job')):
            result = jobs.add_launcher('jagex', sleep=lambda s: self.set_job_state(job_id, 'done'))
        self.assertEqual(result, (0, ''))

    def test_add_launcher_cancelled_or_failed_is_not_added(self):
        job_id = self.launcher_job('running')
        with mock.patch.object(jobs, 'spawn', side_effect=AssertionError('second job')):
            self.assertEqual(jobs.add_launcher(
                'jagex', sleep=lambda s: self.set_job_state(job_id, 'cancelled')), (1, 'cancelled'))
        job_id = self.launcher_job('running')
        with mock.patch.object(jobs, 'spawn', side_effect=AssertionError('second job')):
            self.assertEqual(jobs.add_launcher(
                'jagex', sleep=lambda s: self.set_job_state(job_id, 'failed', 'err_installer_bad')),
                (1, 'err_installer_bad'))
        self.assertEqual(jobs.add_launcher('nope')[0], 2)

    def test_has_launcher_flag(self):
        from sparkgames import app as app_mod
        with mock.patch.dict(os.environ, {'SPARK_GAMES_HOME': self.home}):
            self.assertEqual(app_mod.main(['--has-launcher', 'jagex']), 1)
            mine = os.path.join(self.home, 'Applications', 'jagex-launcher-beta-linux-x86_64.AppImage')
            os.makedirs(os.path.dirname(mine), exist_ok=True)
            with open(mine, 'wb') as f:
                f.write(b'\x7fELF')
            os.chmod(mine, 0o755)
            self.assertEqual(app_mod.main(['--has-launcher', 'jagex']), 0)
            self.assertEqual(app_mod.main(['--has-launcher', 'nope']), 2)

    def test_ea_app_found_in_its_version_folder(self):
        base = os.path.join(launchers.prefix_dir('ea'), 'drive_c', 'Program Files', 'Electronic Arts',
                            'EA Desktop')
        for v in ('13.9.0.1', '13.847.2.6362'):
            exe = os.path.join(base, v, 'EA Desktop', 'EADesktop.exe')
            os.makedirs(os.path.dirname(exe), exist_ok=True)
            open(exe, 'w').close()
        self.assertEqual(launchers.detect_exe('ea', launchers.prefix_dir('ea')),
                         os.path.join(base, '13.847.2.6362', 'EA Desktop', 'EADesktop.exe'))

    def test_ea_app_old_layout_still_found(self):
        exe = os.path.join(launchers.prefix_dir('ea'), 'drive_c', 'Program Files', 'Electronic Arts',
                           'EA Desktop', 'EA Desktop', 'EADesktop.exe')
        os.makedirs(os.path.dirname(exe))
        open(exe, 'w').close()
        self.assertEqual(launchers.detect_exe('ea', launchers.prefix_dir('ea')), exe)

    def test_stale_record_is_found_again(self):
        registry.add_launcher('ea', {'prefix': launchers.prefix_dir('ea'), 'exe': '/gone/EADesktop.exe',
                                     'via': 'spark'})
        self.test_ea_app_found_in_its_version_folder()
        self.assertTrue(launchers.known('ea')['exe'].endswith('13.847.2.6362/EA Desktop/EADesktop.exe'))

    def test_own_frames_set_once_and_user_choice_kept(self):
        prefix = os.path.join(self.tmp, 'pfx')
        os.makedirs(prefix)
        reg = os.path.join(prefix, 'user.reg')
        launchers.own_frames(prefix)                     # no registry yet: nothing to do
        self.assertFalse(os.path.exists(reg))
        with open(reg, 'w') as f:
            f.write('WINE REGISTRY Version 2\n')
        launchers.own_frames(prefix)
        launchers.own_frames(prefix)
        with open(reg) as f:
            text = f.read()
        self.assertEqual(text.count('[Software\\\\Wine\\\\X11 Driver]'), 1)
        self.assertIn('"Decorated"="N"', text)
        with open(reg, 'w') as f:
            f.write('[Software\\\\Wine\\\\X11 Driver] 1\n"Decorated"="Y"\n')
        launchers.own_frames(prefix)
        with open(reg) as f:
            self.assertNotIn('"N"', f.read())

    def fake_install(self, slug):
        exe = os.path.join(launchers.prefix_dir(slug), *launchers.LAUNCHERS[slug]['exes'][0].split('/'))
        os.makedirs(os.path.dirname(exe), exist_ok=True)
        open(exe, 'w').close()
        return exe

    def test_install_job_runs_umu_and_registers_the_launcher(self):
        script = os.path.join(self.tmp, 'bin', 'umu-run')
        exe_rel = launchers.LAUNCHERS['battlenet']['exes'][0]
        with open(script, 'w') as f:
            f.write(f'#!/bin/sh\nmkdir -p "$WINEPREFIX/$(dirname "{exe_rel}")"\n'
                    f'echo "$GAMEID" > "$WINEPREFIX/gameid"\n: > "$WINEPREFIX/{exe_rel}"\n')
        os.chmod(script, 0o755)

        def fake_download(slug, dest, progress=None, cancel=None, url=None):
            os.makedirs(dest, exist_ok=True)
            path = os.path.join(dest, 'i.exe')
            open(path, 'w').write('MZ')
            return path

        with mock.patch.object(launchers, 'real_which', lambda n: script), \
                mock.patch.object(launchers, 'download_installer', fake_download):
            job_id, code = self.run_job(kind='launcher', store='battlenet', key='battlenet:launcher',
                                        title='Battle.net', path=launchers.prefix_dir('battlenet'))
        self.assertEqual(code, 0)
        self.assertEqual(jobs.read_job(job_id)['state'], 'done')
        rec = registry.load()['launchers']['battlenet']
        self.assertEqual(rec['via'], 'spark')
        self.assertEqual(open(os.path.join(rec['prefix'], 'gameid')).read().strip(), 'umu-battlenet')
        self.assertTrue(rec['prefix'].endswith(os.path.join('prefixes', 'battlenet')))

    def test_install_job_without_umu_says_so(self):
        with mock.patch.object(launchers, 'real_which', lambda n: None):
            job_id, code = self.run_job(kind='launcher', store='ea', key='ea:launcher',
                                        title='EA app', path=launchers.prefix_dir('ea'))
        self.assertEqual(jobs.read_job(job_id)['message'], 'err_no_umu')

    def test_tile_plan_and_remove(self):
        exe = self.fake_install('ubisoft')
        games = launchers.scan(self.home, [])
        self.assertEqual([(g.key, g.source) for g in games], [('ubisoft:launcher', 'ubisoft')])
        plan = launch.plan(games[0], {'ge_proton': True}, fake_which('umu-run'))
        self.assertEqual(plan.argv, ['/usr/bin/umu-run', exe])
        self.assertEqual(plan.env['GAMEID'], 'umu-ubisoft')
        self.assertEqual(plan.env['PROTONPATH'], 'GE-Proton')
        self.assertEqual(plan.env['PROTON_USE_XALIA'], '0')    # xalia has no rules for it
        self.assertEqual(games[0].launcher, 'spark')
        launchers.remove('ubisoft')
        self.assertFalse(os.path.exists(launchers.prefix_dir('ubisoft')))
        self.assertEqual(launchers.scan(self.home, []), [])

    def test_ea_app_keeps_xalia(self):
        self.fake_install('ea')
        games = launchers.scan(self.home, [])
        plan = launch.plan(games[0], {}, fake_which('umu-run'))
        self.assertNotIn('PROTON_USE_XALIA', plan.env)       # gamepad navigation works there

    def make_tarball(self, members):
        """A .tar.gz with members [(name, data or None for a folder, mode)]."""
        path = os.path.join(self.tmp, 'Minecraft.tar.gz')
        with tarfile.open(path, 'w:gz') as tar:
            for name, data, mode in members:
                info = tarfile.TarInfo(name)
                info.mode = mode
                if data is None:
                    info.type = tarfile.DIRTYPE
                    tar.addfile(info)
                else:
                    info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))
        return path

    def test_minecraft_download_wants_a_gzip(self):
        gz = b'\x1f\x8b' + b'\0' * (launchers.MIN_SIZE + 10)
        self.assertTrue(self.download('minecraft', gz).endswith('minecraft-installer.tar.gz'))
        with self.assertRaises(launchers.InstallerError) as ctx:
            self.download('minecraft', b'MZ' + b'\0' * launchers.MIN_SIZE)
        self.assertEqual(ctx.exception.kind, 'header')
        with self.assertRaises(launchers.InstallerError):
            self.download('minecraft', gz, url='https://evil.example.com/Minecraft.tar.gz')

    def test_minecraft_launcher_install_tile_and_remove(self):
        tarball = self.make_tarball([('minecraft-launcher/', None, 0o755),
                                     ('minecraft-launcher/minecraft-launcher', b'\x7fELF', 0o755)])

        def fake_download(slug, dest, progress=None, cancel=None, url=None):
            os.makedirs(dest, exist_ok=True)
            return shutil.copy(tarball, dest)

        with mock.patch.object(launchers, 'real_which', lambda n: None), \
                mock.patch.object(launchers, 'download_installer', fake_download):
            job_id, code = self.run_job(kind='launcher', store='minecraft',
                                        key='minecraft:launcher', title='Minecraft Launcher',
                                        path=launchers.prefix_dir('minecraft'))
        self.assertEqual((code, jobs.read_job(job_id)['state']), (0, 'done'))   # no umu needed
        binary = launchers.known('minecraft')['exe']
        self.assertTrue(binary.startswith(data_dir()))
        self.assertTrue(os.access(binary, os.X_OK))
        self.assertEqual(launchers.scan(self.home, []), [])       # no Wine tile for it
        shutil.rmtree(os.path.join(self.home, '.minecraft'))        # before its first run
        games = minecraft.official(self.home, [])
        self.assertEqual([g.key for g in games], ['minecraft:java'])
        self.assertEqual(launch.plan(games[0], which=fake_which()).argv, [binary])
        os.makedirs(os.path.join(self.home, '.minecraft'))
        worlds = os.path.join(self.home, '.minecraft', 'saves')
        os.makedirs(worlds)
        launchers.remove('minecraft')
        self.assertFalse(os.path.exists(launchers.prefix_dir('minecraft')))
        self.assertTrue(os.path.isdir(worlds))
        self.assertEqual(minecraft.official(self.home, []), [])

    def test_minecraft_unpack_stays_in_its_folder(self):
        dest = os.path.join(self.tmp, 'out')
        for bad in (('../escape', b'x', 0o644), ('/etc/x', b'x', 0o644)):
            with self.assertRaises(launchers.InstallerError):
                launchers.unpack(self.make_tarball([bad]), dest)
        link = os.path.join(self.tmp, 'link.tar.gz')
        with tarfile.open(link, 'w:gz') as tar:
            info = tarfile.TarInfo('minecraft-launcher/minecraft-launcher')
            info.type, info.linkname = tarfile.SYMTYPE, '/usr/bin/sh'
            tar.addfile(info)
        with self.assertRaises(launchers.InstallerError):
            launchers.unpack(link, dest)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'escape')))

    def test_lutris_launcher_is_used_once_and_kept(self):
        before = [g for g in library.scan_all(self.home).games if g.source == 'lutris']
        self.assertIn('Battle.net', [g.title for g in before])
        found = launchers.lutris_launchers(self.home)
        self.assertEqual([f['slug'] for f in found], ['battlenet'])
        self.assertTrue(found[0]['prefix'].endswith('Games/battlenet'))
        shot = self.tree(os.path.join(self.home, 'Games', 'battlenet'))
        launchers.use_lutris(found[0])
        self.assertEqual(launchers.lutris_launchers(self.home), [])
        result = library.scan_all(self.home)
        titles = [g.source for g in result.games if g.title == 'Battle.net' and g.source in ('lutris', 'battlenet')]
        self.assertEqual(titles, ['battlenet'])                         # one tile, not two
        tile = [g for g in result.games if g.key == 'battlenet:launcher'][0]
        self.assertEqual(tile.launch['via'], 'lutris')
        launchers.remove('battlenet')
        self.assertEqual(self.tree(os.path.join(self.home, 'Games', 'battlenet')), shot)

    def test_lutris_yml_reader(self):
        path = os.path.join(self.home, '.config', 'lutris', 'games', 'battlenet-1.yml')
        values = launchers.read_game_yml(path)
        self.assertTrue(values['prefix'].endswith('Games/battlenet'))
        self.assertTrue(values['exe'].endswith('Battle.net Launcher.exe'))
        self.assertEqual(launchers.read_game_yml('/nonexistent'), {})


class StoreUITests(StoreCase):
    def setUp(self):
        super().setUp()
        if not os.environ.get('DISPLAY'):
            self.skipTest('no display')
        from sparkgames import app as appmod
        os.environ['SPARK_GAMES_REDUCED_MOTION'] = '1'
        self.appmod = appmod
        self.app = None

    def tearDown(self):
        if self.app is not None:
            try:
                self.app.root.destroy()
            except Exception:      # noqa: BLE001
                pass
        super().tearDown()

    def pump(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            self.app.root.update()
            time.sleep(0.01)

    def until(self, cond, timeout=15):
        end = time.time() + timeout
        while not cond() and time.time() < end:
            self.pump(0.05)
        self.assertTrue(cond())

    def start(self):
        self.app = self.appmod.App(self.home)
        self.app.settings['anticheat'] = False
        self.app.settings['heroic_takeover_asked'] = True
        self.app.root.geometry('1100x760')
        self.until(lambda: not self.app.scanning)
        self.pump(0.3)
        return self.app

    def test_sign_in_by_paste_then_owned_games_show_greyed(self):
        from sparkgames import storeviews
        app = self.start()
        lib = app.library
        self.assertTrue(all(g.installed for g in lib.shown))
        app.show_stores()
        view = app.view
        with mock.patch.object(storeviews.signin_window, 'available', lambda: False), \
                mock.patch.object(storeviews, 'open_uri', lambda u: None):
            view.sign_in('epic')
            self.until(lambda: view.paste_area.winfo_children())
        self.assertIn('authorizationCode', ' '.join(
            w.cget('text') for w in view.paste_area.winfo_children() if w.winfo_class() == 'Label'))
        view.finish('epic', json.dumps({'authorizationCode': 'a' * 32}), {})
        self.until(lambda: stores.signed_in('epic'))
        self.until(lambda: not view.paste_area.winfo_children())
        self.until(lambda: not app.scanning and os.path.exists(stores.owned_path('epic')))
        app.go_back()
        self.until(lambda: any(not g.installed for g in app.library.games))
        lib = app.library
        self.assertEqual(lib.scope, 'installed')
        self.assertTrue(all(g.installed for g in lib.shown))
        lib.set_scope('all')
        fox = [g for g in lib.shown if g.key == 'epic:Fox']
        self.assertEqual(len(fox), 1)
        self.assertFalse(fox[0].installed)
        keys = [g.key for g in lib.shown]
        self.assertEqual(len(keys), len(set(keys)))
        lib.set_scope('installed')
        self.assertNotIn('epic:Fox', [g.key for g in lib.shown])
        app.show_game(fox[0])
        self.pump(0.3)
        self.assertEqual(app.view.__class__.__name__, 'GamePage')

    def test_added_launcher_page_opens(self):
        # An added launcher has no games folder; its page used to fail with KeyError
        from sparkgames import launchers
        exe = os.path.join(launchers.prefix_dir('battlenet'),
                           launchers.LAUNCHERS['battlenet']['exes'][0])
        os.makedirs(os.path.dirname(exe), exist_ok=True)
        open(exe, 'w').close()
        app = self.start()
        tile = [g for g in app.library.games if g.key == 'battlenet:launcher']
        self.assertEqual(len(tile), 1)
        app.show_game(tile[0])
        self.pump(0.3)
        self.assertEqual(app.view.__class__.__name__, 'GamePage')
        self.assertTrue(app.view.store_panel.is_launcher)

    def test_users_own_jagex_appimage_page_has_no_store_buttons(self):
        mine = os.path.join(self.home, 'Applications', 'jagex-launcher-beta-linux-x86_64.AppImage')
        os.makedirs(os.path.dirname(mine), exist_ok=True)
        with open(mine, 'wb') as f:
            f.write(b'\x7fELF')
        os.chmod(mine, 0o755)
        app = self.start()
        tile = [g for g in app.library.games if g.key == 'jagex:launcher']
        self.assertEqual(len(tile), 1)
        app.show_game(tile[0])
        self.pump(0.3)
        panel = app.view.store_panel
        self.assertEqual(panel.buttons.winfo_children(), [])     # not Verify / Uninstall / Remove


class StringTests(unittest.TestCase):
    def test_every_new_key_is_in_french_too(self):
        self.assertEqual(set(strings.EN), set(strings.FR))

    def test_keys_used_by_the_store_code_exist(self):
        import re
        for name in ('stores.py', 'storeviews.py', 'jobs.py', 'launchers.py', 'app.py', 'views.py'):
            with open(os.path.join(APP_DIR, 'sparkgames', name), encoding='utf-8') as f:
                text = f.read()
            for key in re.findall(r"tr\('([a-z_0-9]*[a-z0-9])'", text) + \
                    re.findall(r"'(err_[a-z_]+)'", text) + re.findall(r"'(signin_[a-z_]+)'", text):
                if not key.endswith('_'):                # 'err_client_' + kind
                    self.assertIn(key, strings.EN, f'{name}: {key}')


if __name__ == '__main__':
    unittest.main()
