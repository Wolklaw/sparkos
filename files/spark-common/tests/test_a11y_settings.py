"""Tests for a11y settings loading, system defaults, and live reload resilience."""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import a11y
import palettes

try:
    import gi
    gi.require_version('Gtk', '4.0')
    gi.require_version('Gdk', '4.0')
    from gi.repository import Gio, GLib
    HAVE_GI = True
except (ImportError, ValueError):
    HAVE_GI = False


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.xdg = os.path.join(self.tmp.name, 'config')
        self.sys_path = os.path.join(self.tmp.name, 'etc', 'spark', 'appearance.json')
        self.env = {
            'XDG_CONFIG_HOME': self.xdg,
            'SPARK_APPEARANCE_SYSTEM': self.sys_path,
        }

    def _write(self, path, content):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            if isinstance(content, str):
                f.write(content)
            else:
                json.dump(content, f)

    def _write_user(self, content):
        self._write(a11y.appearance_path(self.env), content)

    def _write_system(self, content):
        self._write(self.sys_path, content)

    def test_system_path_constant(self):
        self.assertEqual(a11y.SYSTEM_PATH, '/etc/spark/appearance.json')

    def test_old_file_reads_dark_glitch(self):
        self._write_user({'text_scale': 1.25})
        s = a11y.load(self.env)
        self.assertEqual((s.theme, s.glitch, s.scale), ('dark', True, 1.25))

    def test_new_keys(self):
        self._write_user({'theme': 'light', 'glitch': False})
        s = a11y.load(self.env)
        self.assertEqual((s.theme, s.glitch), ('light', False))

    def test_bad_values_fall_back(self):
        self._write_user({'theme': 'blue', 'glitch': 'no'})
        s = a11y.load(self.env)
        self.assertEqual((s.theme, s.glitch), ('dark', True))

        self._write_user({'theme': 123, 'glitch': 0, 'high_contrast': 'yes', 'animations': 0})
        s = a11y.load(self.env)
        self.assertEqual(s, a11y.Settings())

    def test_system_default_under_user(self):
        self._write_system({'theme': 'light', 'glitch': False, 'text_scale': 1.25})
        self._write_user({'glitch': True})
        s = a11y.load(self.env)
        self.assertEqual((s.theme, s.glitch, s.scale), ('light', True, 1.25))

        # Invalid user values fall back to the system default, not hard-coded dark/glitch.
        self._write_user({'theme': 'blue', 'glitch': 'no'})
        s = a11y.load(self.env)
        self.assertEqual((s.theme, s.glitch, s.scale), ('light', False, 1.25))

    def test_no_user_file_uses_system(self):
        self._write_system({'theme': 'light'})
        s = a11y.load(self.env)
        self.assertEqual((s.theme, s.glitch), ('light', True))

    def test_invalid_json_is_default(self):
        self._write_system({'theme': 'light', 'glitch': False})
        self._write_user('{"theme": "li')
        self.assertEqual(a11y.load(self.env), a11y.load_system(self.sys_path))
        self.assertEqual(a11y.load(self.env), a11y.load_system(environ=self.env))

        # Empty file also falls back cleanly.
        self._write_user('')
        self.assertEqual(a11y.load(self.env), a11y.load_system(self.sys_path))

        # Invalid system JSON falls back to built-in defaults.
        self._write_system('{broken')
        self.assertEqual(a11y.load_system(self.sys_path), a11y.Settings())
        self.assertEqual(a11y.load(self.env), a11y.Settings())

    def test_parse_with_base(self):
        base = a11y.Settings(scale=1.5, high_contrast=True, animations=False,
                             theme='light', glitch=False)
        self.assertEqual(a11y.parse({}, base), base)
        self.assertEqual(a11y.parse('not a dict', base), base)
        self.assertEqual(
            a11y.parse({'theme': 'dark', 'high_contrast': False}, base),
            a11y.Settings(scale=1.5, high_contrast=False, animations=False,
                          theme='dark', glitch=False),
        )

    def test_load_strict_is_public(self):
        user = os.path.join(self.xdg, 'spark', 'appearance.json')
        self._write(user, {'theme': 'light'})
        self.assertEqual(a11y.load_strict(self.env).theme, 'light')
        self._write(user, '{"theme": "li')
        self.assertIsNone(a11y.load_strict(self.env))

    def test_palette_uses_pick(self):
        self.assertEqual(a11y.palette(a11y.Settings(theme='light'))['BG'],
                         palettes.LIGHT['BG'])
        self.assertEqual(a11y.palette(a11y.Settings(theme='light', glitch=False))['CH_A'],
                         'transparent')
        hc_light = a11y.palette(a11y.Settings(theme='light', high_contrast=True, glitch=True))
        self.assertEqual(hc_light['BG'], palettes.LIGHT_HC['BG'])
        self.assertEqual(hc_light['CH_B'], 'transparent')


@unittest.skipUnless(HAVE_GI, 'needs PyGObject + GTK 4')
class LiveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.xdg = os.path.join(self.tmp.name, 'config')
        self.sys_dir = os.path.join(self.tmp.name, 'etc', 'spark')
        os.makedirs(self.sys_dir, exist_ok=True)
        self.sys_path = os.path.join(self.sys_dir, 'appearance.json')
        self.env = {
            'XDG_CONFIG_HOME': self.xdg,
            'SPARK_APPEARANCE_SYSTEM': self.sys_path,
        }

    def _write(self, path, content):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            if isinstance(content, str):
                f.write(content)
            else:
                json.dump(content, f)

    def _pump_until(self, predicate, timeout_ms=2000):
        ctx = GLib.MainContext.default()
        for _ in range(timeout_ms // 10):
            while ctx.pending():
                ctx.iteration(False)
            if predicate():
                return True
            GLib.usleep(10000)
        return predicate()

    def test_live_keeps_last_good_on_invalid_json(self):
        user_path = a11y.appearance_path(self.env)
        self._write(user_path, {'theme': 'light', 'glitch': False})
        changes = []
        css_calls = []

        def build_css(settings):
            css_calls.append(settings)
            return f'label {{ color: {a11y.palette(settings)["TEXT"]}; }}'

        live = a11y.Live(build_css, on_change=lambda new, old: changes.append((new, old)),
                         environ=self.env)
        self.assertEqual((live.settings.theme, live.settings.glitch), ('light', False))
        initial_css_count = len(css_calls)

        # Simulate half-written JSON and empty file: must keep last good settings and not restyle.
        gfile = Gio.File.new_for_path(user_path)
        for bad in ('{"theme": "da', ''):
            self._write(user_path, bad)
            live._changed(live._monitor, gfile, None, Gio.FileMonitorEvent.CHANGED)
            self.assertEqual((live.settings.theme, live.settings.glitch), ('light', False))
            self.assertEqual(changes, [])
            self.assertEqual(len(css_calls), initial_css_count)

        # Subsequent valid write updates and triggers on_change.
        self._write(user_path, {'theme': 'dark', 'glitch': True})
        live._changed(live._monitor, gfile, None, Gio.FileMonitorEvent.CHANGED)
        self.assertEqual((live.settings.theme, live.settings.glitch), ('dark', True))
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0][0].theme, 'dark')
        self.assertEqual(changes[0][1].theme, 'light')

    def test_read_only_live_never_creates_the_config_dir(self):
        # The sign-in screen (greeter) reads from /nonexistent and must not create it, even as root.
        missing = os.path.join(self.tmp.name, 'missing')
        env = {'XDG_CONFIG_HOME': missing, 'SPARK_APPEARANCE_SYSTEM': self.sys_path}
        a11y.Live(lambda s: 'label { }', environ=env, create_dirs=False)
        self.assertFalse(os.path.exists(missing))

    def test_live_watches_system_file(self):
        changes = []
        live = a11y.Live(
            lambda s: f'label {{ color: {a11y.palette(s)["TEXT"]}; }}',
            on_change=lambda new, old: changes.append((new, old)),
            environ=self.env,
        )
        self.assertEqual(live.settings.theme, 'dark')
        self.assertIsNotNone(live._sys_monitor)

        self._write(self.sys_path, {'theme': 'light', 'glitch': False})
        fired = self._pump_until(lambda: len(changes) > 0)
        self.assertTrue(fired, 'system directory monitor did not fire')
        self.assertEqual((live.settings.theme, live.settings.glitch), ('light', False))


if __name__ == '__main__':
    unittest.main()
