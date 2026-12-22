"""spark-appearance-helper: the one root command that sets the sign-in default theme and glitch
switch in /etc/spark/appearance.json. Run here unprivileged with --path, which the helper accepts
only when it is not root, so the tests never touch /etc."""

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HELPER = os.path.normpath(os.path.join(HERE, '..', 'usr', 'libexec', 'spark-appearance-helper'))


class ApplianceHelper(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.chmod(self.tmp, 0o777)       # the helper may run as nobody (see helper())
        self.path = os.path.join(self.tmp, 'appearance.json')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def helper(self, *args):
        # The helper refuses --path as root, and the CI container runs as root: drop to nobody.
        drop = (lambda: os.setgid(65534) or os.setuid(65534)) if os.geteuid() == 0 else None
        return subprocess.run([sys.executable, '-I', HELPER, 'set-default', '--path', self.path,
                               *args], capture_output=True, text=True, timeout=30,
                              preexec_fn=drop)

    def load(self):
        with open(self.path) as f:
            return json.load(f)

    def test_writes_both_and_keeps_other_keys(self):
        with open(self.path, 'w') as f:
            json.dump({'text_scale': 1.5, 'theme': 'dark'}, f)
        r = self.helper('--theme', 'light', '--glitch', 'off')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.load(), {'text_scale': 1.5, 'theme': 'light', 'glitch': False})

    def test_creates_file_readable_by_everyone(self):
        r = self.helper('--theme', 'dark', '--glitch', 'on')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.load(), {'theme': 'dark', 'glitch': True})
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o644)
        self.assertEqual(os.listdir(self.tmp), ['appearance.json'])

    def test_high_contrast_switch(self):
        r = self.helper('--theme', 'light', '--glitch', 'off', '--high-contrast', 'on')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIs(self.load()['high_contrast'], True)

    def test_bad_values_exit_2_and_leave_the_file(self):
        with open(self.path, 'w') as f:
            f.write('{"theme": "dark", "glitch": true}')
        for args in (('--theme', 'blue', '--glitch', 'on'), ('--theme', 'light', '--glitch', 'maybe'),
                     ('--theme', 'light', '--glitch', 'on', '--high-contrast', 'yes'),
                     ('--theme', 'light')):
            r = self.helper(*args)
            self.assertEqual(r.returncode, 2, args)
        with open(self.path) as f:
            self.assertEqual(f.read(), '{"theme": "dark", "glitch": true}')

    def test_a_symlink_is_not_followed(self):
        # a link at the settings path is not a settings file: nothing is read through it or replaced
        target = os.path.join(self.tmp, 'target.json')
        with open(target, 'w') as f:
            json.dump({'text_scale': 1.5}, f)
        os.symlink(target, self.path)
        r = self.helper('--theme', 'light', '--glitch', 'off')
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertTrue(os.path.islink(self.path))
        with open(target) as f:
            self.assertEqual(json.load(f), {'text_scale': 1.5})

    def test_runs_isolated(self):
        # -I: no user site or PYTHON* variables and no script directory on the path, as root
        with open(HELPER) as f:
            self.assertEqual(f.readline().strip(), '#!/usr/bin/python3 -I')

    def test_helper_is_executable(self):
        # pkexec runs the helper by its path; the git mode must be 755 (the other libexec helpers are).
        self.assertTrue(os.access(HELPER, os.X_OK), 'spark-appearance-helper must be executable')


if __name__ == '__main__':
    unittest.main()
