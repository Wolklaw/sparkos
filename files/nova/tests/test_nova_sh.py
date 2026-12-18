"""files/scripts/nova.sh, the image build step for SuperNova: download the pinned release, check its SHA-256,
unpack it read-only into Spark Store's optional sources, and put its spark-app.json and icon where Spark Store reads
them. Run against a temporary root (NOVA_ROOT) with a local tarball (NOVA_TARBALL); no network, no root, no dnf.

    python3 -m unittest discover -s files/nova/tests"""
import hashlib
import io
import json
import os
import shutil
import stat
import subprocess
import tarfile
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.normpath(os.path.join(HERE, '..', '..', 'scripts', 'nova.sh'))
MANIFEST = {'id': 'dev.wolklaw.Nova', 'slug': 'nova', 'command': 'nova', 'name': 'SuperNova',
            'version': '1.33.0', 'desktop': 'dev.wolklaw.Nova.desktop', 'icon': 'ui/nova.png',
            'updates': 'self'}


def tarball(path, version='1.33.0', extra=(), manifest=None):
    """A release tarball laid out like linux/release.py makes it."""
    top = f'nova-{version}'
    files = {f'{top}/spark-app.json': (json.dumps(manifest or MANIFEST, indent=2).encode(), 0o644),
             f'{top}/install.sh': (b'#!/bin/sh\nexec bash "$(dirname "$0")/linux/install.sh" "$@"\n', 0o755),
             f'{top}/linux/install.sh': (b'#!/bin/bash\necho "deps $*"\n', 0o755),
             f'{top}/app.py': (b'print("hi")\n', 0o644),
             f'{top}/ui/nova.png': (b'\x89PNG fake', 0o644)}
    with tarfile.open(path, 'w:gz') as tar:
        for name, (data, mode) in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), mode
            tar.addfile(info, io.BytesIO(data))
        for info, data in extra:
            tar.addfile(info, io.BytesIO(data) if data is not None else None)
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


class NovaStep(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='nova-sh-')
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.root = os.path.join(self.dir, 'root')
        os.makedirs(self.root)
        self.tar = os.path.join(self.dir, 'nova-linux-1.33.0.tar.gz')

    def run_step(self, sha, version='1.33.0'):
        pin = os.path.join(self.dir, 'release.json')
        with open(pin, 'w') as f:
            json.dump({'version': version, 'sha256': sha,
                       'url': f'https://github.com/Wolklaw/nova-releases/releases/download/v{version}/'
                              f'nova-linux-{version}.tar.gz'}, f)
        env = dict(os.environ, NOVA_ROOT=self.root, NOVA_PIN=pin, NOVA_TARBALL=self.tar)
        return subprocess.run(['bash', SCRIPT], env=env, capture_output=True, text=True, timeout=60)

    def source(self, *rel):
        return os.path.join(self.root, 'usr', 'share', 'spark-store', 'sources', 'nova', *rel)

    def test_unpacks_the_verified_release(self):
        out = self.run_step(tarball(self.tar))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('deps --deps-only', out.stdout)            # the image gets Nova's system libraries
        with open(self.source('spark-app.json')) as f:
            self.assertEqual(json.load(f)['updates'], 'self')
        self.assertTrue(os.access(self.source('install.sh'), os.X_OK))
        mode = stat.S_IMODE(os.stat(self.source('app.py')).st_mode)
        self.assertEqual(mode, 0o644)
        store = os.path.join(self.root, 'usr', 'lib', 'spark-store', 'spark-apps', 'nova')
        with open(os.path.join(store, 'spark-app.json')) as f:
            self.assertEqual(json.load(f)['name'], 'SuperNova')
        with open(os.path.join(store, 'icon.png'), 'rb') as f:
            self.assertEqual(f.read(), b'\x89PNG fake')
        self.assertFalse(os.path.exists(os.path.join(self.root, 'usr', 'bin', 'nova')))
        self.assertFalse(os.path.exists(os.path.join(self.root, 'usr', 'share', 'applications')))

    def test_wrong_checksum_stops_the_build(self):
        tarball(self.tar)
        out = self.run_step('0' * 64)
        self.assertNotEqual(out.returncode, 0)
        self.assertIn('checksum', out.stderr)
        self.assertFalse(os.path.exists(self.source()))

    def test_unsafe_member_stops_the_build(self):
        evil = tarfile.TarInfo('nova-1.33.0/../../evil')
        evil.size = 1
        out = self.run_step(tarball(self.tar, extra=[(evil, b'x')]))
        self.assertNotEqual(out.returncode, 0)
        self.assertIn('unsafe', out.stderr)
        self.assertFalse(os.path.exists(self.source()))
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'evil')))

    def test_a_link_stops_the_build(self):
        link = tarfile.TarInfo('nova-1.33.0/passwd')
        link.type, link.linkname = tarfile.SYMTYPE, '/etc/passwd'
        out = self.run_step(tarball(self.tar, extra=[(link, None)]))
        self.assertNotEqual(out.returncode, 0)
        self.assertIn('unsafe', out.stderr)

    def test_version_must_match_the_pin(self):
        out = self.run_step(tarball(self.tar, manifest={**MANIFEST, 'version': '1.0.0'}))
        self.assertNotEqual(out.returncode, 0)
        self.assertIn('version', out.stderr)

    def test_must_update_itself(self):
        out = self.run_step(tarball(self.tar, manifest={k: v for k, v in MANIFEST.items() if k != 'updates'}))
        self.assertNotEqual(out.returncode, 0)
        self.assertIn('updates', out.stderr)

    def test_rebuild_replaces_the_old_source(self):
        self.assertEqual(self.run_step(tarball(self.tar)).returncode, 0)
        open(self.source('stale.py'), 'w').close()
        os.chmod(self.source(), 0o755)
        self.assertEqual(self.run_step(tarball(self.tar)).returncode, 0)
        self.assertFalse(os.path.exists(self.source('stale.py')))


if __name__ == '__main__':
    unittest.main()


class ImageWiring(unittest.TestCase):
    """The image ships a pin nova.sh can use, and the build runs nova.sh after spark-store.sh."""
    REPO = os.path.normpath(os.path.join(HERE, '..', '..', '..'))

    def test_the_pin_names_a_published_release(self):
        with open(os.path.join(self.REPO, 'files', 'nova', 'release.json'), encoding='utf-8') as f:
            pin = json.load(f)
        self.assertRegex(pin['version'], r'^\d+\.\d+\.\d+$')
        self.assertEqual(pin['url'], 'https://github.com/Wolklaw/nova-releases/releases/download/'
                         f'v{pin["version"]}/nova-linux-{pin["version"]}.tar.gz')
        self.assertRegex(pin['sha256'], r'^[0-9a-f]{64}$')

    def test_the_build_runs_nova_after_spark_store(self):
        with open(os.path.join(self.REPO, 'Containerfile'), encoding='utf-8') as f:
            steps = [line.strip().rstrip('\\').strip() for line in f]
        self.assertIn('nova.sh', steps)
        self.assertLess(steps.index('spark-store.sh'), steps.index('nova.sh'))
