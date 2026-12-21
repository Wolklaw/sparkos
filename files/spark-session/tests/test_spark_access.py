"""`spark access` (files/system/usr/bin/spark) against a temporary config folder, a fake systemctl
and a fake orca. GSettings is the in-memory backend, so nothing reaches a real session."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, '..', '..', '..'))
SPARK = os.path.join(REPO, 'files', 'system', 'usr', 'bin', 'spark')
SETTINGS = os.path.join(REPO, 'files', 'spark-settings')

FAKE_SYSTEMCTL = r'''#!/bin/bash
# Records every call. The unit is "active" while $FAKE_ACTIVE exists.
echo "$*" >> "$FAKE_LOG"
[ "$1" = --user ] && shift
case "$1" in
  show-environment) [ -n "${FAKE_GRAPHICAL:-}" ] && echo WAYLAND_DISPLAY=wayland-1; exit 0 ;;
  start) touch "$FAKE_ACTIVE" ;;
  stop) rm -f "$FAKE_ACTIVE" ;;
  is-active) [ "$2" = --quiet ] && shift; [ -e "$FAKE_ACTIVE" ] && { echo active; exit 0; }; echo inactive; exit 3 ;;
esac
'''


class SparkAccess(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        bin_dir = os.path.join(self.tmp, 'bin')
        os.makedirs(bin_dir)
        for name, text in (('systemctl', FAKE_SYSTEMCTL), ('orca', '#!/bin/sh\n'),
                           ('spd-say', '#!/bin/sh\n')):
            path = os.path.join(bin_dir, name)
            with open(path, 'w') as f:
                f.write(text)
            os.chmod(path, 0o755)
        self.log = os.path.join(self.tmp, 'calls.log')
        self.env = dict(os.environ, PATH=bin_dir + ':' + os.environ['PATH'],
                        XDG_CONFIG_HOME=os.path.join(self.tmp, 'config'),
                        XDG_RUNTIME_DIR=self.tmp, SPARK_SETTINGS_LIB=SETTINGS,
                        GSETTINGS_BACKEND='memory', FAKE_LOG=self.log,
                        FAKE_ACTIVE=os.path.join(self.tmp, 'active'), FAKE_GRAPHICAL='1')
        for var in ('WAYLAND_DISPLAY', 'DISPLAY', 'DBUS_SESSION_BUS_ADDRESS'):
            self.env.pop(var, None)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def spark(self, *args, ok=True):
        r = subprocess.run([SPARK, *args], env=self.env, capture_output=True, text=True, timeout=30)
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def status(self):
        out = self.spark('access').stdout
        return dict(line.split('=', 1) for line in out.splitlines() if '=' in line)

    def load(self, name):
        path = os.path.join(self.env['XDG_CONFIG_HOME'], 'spark', name + '.json')
        with open(path) as f:
            return json.load(f)

    def calls(self):
        try:
            with open(self.log) as f:
                return f.read().splitlines()
        except OSError:
            return []

    def test_defaults(self):
        self.assertEqual(self.status(), {
            'screen_reader': 'off', 'theme': 'dark', 'glitch': 'on', 'text_size': '100',
            'high_contrast': 'off', 'motion': 'full',
            'cursor_size': '24', 'key_repeat_delay': '600', 'key_repeat_rate': '25'})

    def test_theme_and_glitch(self):
        self.spark('access', 'theme', 'light')
        self.assertEqual(self.load('appearance')['theme'], 'light')
        self.spark('access', 'glitch', 'off')
        self.assertIs(self.load('appearance')['glitch'], False)
        s = self.status()
        self.assertEqual((s['theme'], s['glitch']), ('light', 'off'))
        self.spark('access', 'theme', 'dark')
        self.spark('access', 'glitch', 'on')
        ap = self.load('appearance')
        self.assertEqual((ap['theme'], ap['glitch']), ('dark', True))

    def write_system(self, data):
        path = os.path.join(self.tmp, 'system-appearance.json')
        with open(path, 'w') as f:
            json.dump(data, f)
        self.env['SPARK_APPEARANCE_SYSTEM'] = path

    def test_status_reports_the_system_default_when_no_user_choice(self):
        self.write_system({'theme': 'light', 'glitch': False})
        s = self.status()
        self.assertEqual((s['theme'], s['glitch']), ('light', 'off'))

    def test_status_user_choice_wins_over_the_system_default(self):
        self.write_system({'theme': 'light', 'glitch': False})
        self.spark('access', 'theme', 'dark')
        self.spark('access', 'glitch', 'on')
        s = self.status()
        self.assertEqual((s['theme'], s['glitch']), ('dark', 'on'))

    def test_status_user_file_key_by_key_over_the_system_default(self):
        self.write_system({'theme': 'light', 'glitch': False})
        self.spark('access', 'theme', 'dark')      # glitch still comes from the system file
        s = self.status()
        self.assertEqual((s['theme'], s['glitch']), ('dark', 'off'))

    def test_theme_and_glitch_reject_other_values(self):
        r = self.spark('access', 'theme', 'blue', ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('theme takes dark or light', r.stdout + r.stderr)
        r = self.spark('access', 'glitch', 'maybe', ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.env['XDG_CONFIG_HOME'], 'spark', 'appearance.json')))

    def test_appearance_settings(self):
        self.spark('access', 'text-size', '150')
        self.spark('access', 'high-contrast', 'on')
        self.spark('access', 'motion', 'reduced')
        ap = self.load('appearance')
        self.assertEqual(ap['text_scale'], 1.5)
        self.assertIs(ap['high_contrast'], True)
        self.assertIs(ap['animations'], False)
        s = self.status()
        self.assertEqual((s['text_size'], s['high_contrast'], s['motion']), ('150', 'on', 'reduced'))
        self.spark('access', 'high-contrast', 'off')
        self.spark('access', 'motion', 'full')
        ap = self.load('appearance')
        self.assertIs(ap['high_contrast'], False)
        self.assertIs(ap['animations'], True)

    def test_keeps_other_appearance_keys(self):
        path = os.path.join(self.env['XDG_CONFIG_HOME'], 'spark', 'appearance.json')
        os.makedirs(os.path.dirname(path))
        with open(path, 'w') as f:
            json.dump({'cursor': 'SparkOS-cursors', 'workspaces': 3}, f)
        self.spark('access', 'text-size', '125')
        ap = self.load('appearance')
        self.assertEqual((ap['cursor'], ap['workspaces'], ap['text_scale']), ('SparkOS-cursors', 3, 1.25))

    def test_cursor_and_key_repeat_reach_compositor_conf(self):
        path = os.path.join(self.env['XDG_CONFIG_HOME'], 'spark', 'appearance.json')
        os.makedirs(os.path.dirname(path))
        with open(path, 'w') as f:
            json.dump({'cursor': 'SparkOS-cursors'}, f)
        self.spark('access', 'cursor-size', '48')
        self.spark('access', 'key-repeat', '800', '15')
        conf = os.path.join(self.env['XDG_CONFIG_HOME'], 'spark', 'compositor', 'compositor.conf')
        with open(conf) as f:
            text = f.read()
        self.assertIn('cursor theme=SparkOS-cursors size=48', text)
        self.assertIn('repeat_rate=15 repeat_delay=800', text)
        self.assertEqual(self.load('input')['keyboard']['delay'], 800)

    def test_bad_values(self):
        for args in (('text-size', '130'), ('text-size',), ('high-contrast', 'maybe'),
                     ('motion', 'slow'), ('cursor-size', '20'), ('key-repeat', '100', '15'),
                     ('key-repeat', '800', '99'), ('key-repeat', 'x', 'y'), ('nonsense',)):
            r = self.spark('access', *args, ok=False)
            self.assertNotEqual(r.returncode, 0, args)
        self.assertFalse(os.path.exists(os.path.join(self.env['XDG_CONFIG_HOME'], 'spark', 'appearance.json')))

    def test_dry_run_writes_nothing(self):
        for args in (('text-size', '200'), ('high-contrast', 'on'), ('cursor-size', '64'),
                     ('key-repeat', '800', '15'), ('screen-reader', 'on')):
            self.spark('--dry-run', 'access', *args)
        self.assertFalse(os.path.exists(os.path.join(self.env['XDG_CONFIG_HOME'], 'spark')))
        self.assertNotIn('--user start spark-screen-reader.service', self.calls())

    def test_screen_reader(self):
        self.spark('access', 'screen-reader', 'on')
        self.assertIs(self.load('accessibility')['screen_reader'], True)
        self.assertIn('--user start spark-screen-reader.service', self.calls())
        self.assertEqual(self.status()['screen_reader'], 'on')
        self.spark('access', 'screen-reader', 'toggle')
        self.assertIs(self.load('accessibility')['screen_reader'], False)
        self.assertIn('--user stop spark-screen-reader.service', self.calls())
        self.spark('access', 'screen-reader', 'toggle')
        self.assertIs(self.load('accessibility')['screen_reader'], True)

    def test_screen_reader_without_a_session_only_saves(self):
        self.env.pop('FAKE_GRAPHICAL')
        r = self.spark('access', 'screen-reader', 'on')
        self.assertIn('next sign-in', r.stdout)
        self.assertNotIn('--user start spark-screen-reader.service', self.calls())

    def test_start_if_on(self):
        self.spark('access', 'screen-reader', 'start-if-on')
        self.assertNotIn('--user start spark-screen-reader.service', self.calls())
        os.makedirs(os.path.join(self.env['XDG_CONFIG_HOME'], 'spark'))
        with open(os.path.join(self.env['XDG_CONFIG_HOME'], 'spark', 'accessibility.json'), 'w') as f:
            json.dump({'screen_reader': True}, f)
        self.spark('access', 'screen-reader', 'start-if-on')
        self.assertIn('--user start spark-screen-reader.service', self.calls())

    def test_help(self):
        out = self.spark('help', 'access').stdout
        self.assertIn('screen-reader', out)
        self.assertIn('Accessibility', self.spark('help').stdout)


class Files(unittest.TestCase):
    def test_autostart_and_unit(self):
        system = os.path.join(REPO, 'files', 'system')
        with open(os.path.join(system, 'etc/xdg/autostart/spark-screen-reader.desktop')) as f:
            desktop = f.read()
        self.assertIn('Exec=spark access screen-reader start-if-on', desktop)
        self.assertIn('OnlyShowIn=Spark;', desktop)
        with open(os.path.join(system, 'usr/lib/systemd/user/spark-screen-reader.service')) as f:
            self.assertIn('ExecStart=/usr/bin/orca', f.read())


if __name__ == '__main__':
    unittest.main()
