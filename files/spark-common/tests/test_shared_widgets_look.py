"""Tests for shared_widgets.Palette, style(), widget restyling, and looktest."""

import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import palettes
import shared_widgets as sw
import looktest

HAVE_DISPLAY = bool(os.environ.get('DISPLAY'))


class PaletteUnitTest(unittest.TestCase):
    """Pure-Python tests for Palette and looktest helpers (run with no display)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.xdg = os.path.join(self.tmp.name, 'config')
        self.sys_path = os.path.join(self.tmp.name, 'etc', 'spark', 'appearance.json')
        self.env = {
            'XDG_CONFIG_HOME': self.xdg,
            'SPARK_APPEARANCE_SYSTEM': self.sys_path,
        }
        self.addCleanup(lambda: sw.T.set_for_test('dark', False, True))
        sw.T.set_for_test('dark', False, True)

    def _write(self, path, content):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            if isinstance(content, str):
                f.write(content)
            else:
                json.dump(content, f)

    def test_T_dict_interface(self):
        self.assertEqual(sw.T['bg'], '#04090b')
        self.assertEqual(sw.T['accent'], '#3de8c8')
        self.assertEqual(sw.T.get('panel'), '#0a1517')
        self.assertEqual(sw.T.get('missing', 'fallback'), 'fallback')
        self.assertIn('bg', sw.T)
        self.assertEqual(tuple(sw.T.keys()), tuple(k.lower() for k in palettes.KEYS))

    def test_set_for_test_and_callbacks(self):
        seen = []
        cb = lambda: seen.append((sw.T.theme, sw.T.high_contrast, sw.T.glitch, sw.T['bg']))
        sw.T.on_change(cb)
        self.addCleanup(lambda: sw.T.off_change(cb))

        sw.T.set_for_test('light', False, True)
        self.assertEqual(sw.T.theme, 'light')
        self.assertTrue(sw.T.glitch)
        self.assertEqual(sw.T['bg'], palettes.LIGHT['BG'])

        # High contrast forces glitch to False even when glitch=True is requested.
        sw.T.set_for_test('light', True, True)
        self.assertTrue(sw.T.high_contrast)
        self.assertFalse(sw.T.glitch)
        self.assertEqual(sw.T['bg'], palettes.LIGHT_HC['BG'])
        # Tk code always gets real, Tk-valid channel colours; T.glitch says whether to draw them.
        self.assertEqual(sw.T['ch_a'], palettes.DARK['CH_A'])

        sw.T.set_for_test('dark', False, False)
        self.assertFalse(sw.T.glitch)
        self.assertEqual(sw.T['ch_b'], palettes.DARK['CH_B'])
        self.assertEqual(sw.T['ch_a'], '#ff2e88')
        self.assertEqual(sw.T['ch_b'], '#22d8ff')

        self.assertEqual(len(seen), 3)

    def test_load_user_over_system_and_invalid_json(self):
        self._write(self.sys_path, {'theme': 'light', 'glitch': False})
        self.assertEqual(sw._load(self.env), ('light', False, False))

        user_path = os.path.join(self.xdg, 'spark', 'appearance.json')
        self._write(user_path, {'glitch': True})
        self.assertEqual(sw._load(self.env), ('light', False, True))

        # Invalid JSON in user file falls back to system in _load, and returns None in _load_strict.
        self._write(user_path, '{"theme": "da')
        self.assertEqual(sw._load(self.env), ('light', False, False))
        self.assertIsNone(sw._load_strict(self.env))

        # Deleting user file is valid (not an error) in _load_strict.
        os.unlink(user_path)
        self.assertEqual(sw._load_strict(self.env), ('light', False, False))

    def test_looktest_stale_set(self):
        light_stale = looktest._stale_set('light', True, False)
        self.assertIn(palettes.DARK['BG'].lower(), light_stale)
        self.assertNotIn(palettes.LIGHT['BG'].lower(), light_stale)
        self.assertNotIn(palettes.LIGHT['CH_A'].lower(), light_stale)

        # Glitch off flags CH_A and CH_B as stale.
        calm_stale = looktest._stale_set('dark', False, False)
        self.assertIn(palettes.DARK['CH_A'].lower(), calm_stale)
        self.assertIn(palettes.DARK['CH_B'].lower(), calm_stale)
        self.assertNotIn(palettes.DARK['BG'].lower(), calm_stale)

        # High contrast also flags CH_A and CH_B even when glitch=True.
        hc_stale = looktest._stale_set('light', True, True)
        self.assertIn(palettes.LIGHT['CH_A'].lower(), hc_stale)
        self.assertIn(palettes.LIGHT['CH_B'].lower(), hc_stale)


class _DummyMark(sw.MarkBase):
    def shape(self, offset, colour, k, width):
        ox, oy = offset
        self.create_rectangle((6 + ox) * k, (6 + oy) * k, (26 + ox) * k, (26 + oy) * k,
                              outline=colour, width=width)


@unittest.skipUnless(HAVE_DISPLAY, 'needs a display')
class LiveTkTest(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        import tkinter.font as tkfont

        self.tk = tk
        self.tkfont = tkfont
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self._old_xdg = os.environ.get('XDG_CONFIG_HOME')
        self._old_sys = os.environ.get('SPARK_APPEARANCE_SYSTEM')
        os.environ['XDG_CONFIG_HOME'] = os.path.join(self.tmp.name, 'config')
        os.environ['SPARK_APPEARANCE_SYSTEM'] = os.path.join(self.tmp.name, 'nonexistent')
        self.addCleanup(self._restore_env)

        sw.T.set_for_test('dark', False, True)
        self.root = tk.Tk()
        self.root.geometry('600x400')
        sw.style(self.root, bg='bg')
        self.addCleanup(self._cleanup_root)

    def _restore_env(self):
        if self._old_xdg is None:
            os.environ.pop('XDG_CONFIG_HOME', None)
        else:
            os.environ['XDG_CONFIG_HOME'] = self._old_xdg
        if self._old_sys is None:
            os.environ.pop('SPARK_APPEARANCE_SYSTEM', None)
        else:
            os.environ['SPARK_APPEARANCE_SYSTEM'] = self._old_sys
        sw.T.set_for_test('dark', False, True)

    def _cleanup_root(self):
        try:
            self.root.destroy()
        except Exception:
            pass

    def _user_path(self):
        return os.path.join(os.environ['XDG_CONFIG_HOME'], 'spark', 'appearance.json')

    def _write_user(self, data):
        path = self._user_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f)

    def _write_raw(self, raw):
        path = self._user_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(raw)

    def _pump(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.root.update()
            time.sleep(0.02)

    def _build_one_of_each(self):
        font = self.tkfont.Font(root=self.root, family='TkFixedFont', size=9)
        sw.WolkButton(self.root, 'Primary', lambda: None, font, variant='primary').pack()
        sw.WolkButton(self.root, 'Ghost', lambda: None, font, variant='ghost').pack()
        sw.WolkButton(self.root, 'Danger', lambda: None, font, variant='danger').pack()
        sw.Segmented(self.root, [('A', 'a'), ('B', 'b')], 'a', lambda _v: None, font).pack()
        sw.Strip(self.root).pack(fill='x')
        panel = sw.GlitchPanel(self.root, bg=sw.T['panel'])
        panel.pack(fill='x')
        panel.set_slip(True)
        sw.Toggle(panel.inner, 'Mic', True, lambda _v: None, font).pack()
        sw.IconButton(panel.inner, 'play', lambda: None, 24).pack()
        sw.Seek(panel.inner, 16, lambda _v: None).pack(fill='x')
        sw.GlitchText(self.root, 'TITLE', font, bg=sw.T['bg']).pack()
        _DummyMark(self.root, 32, bg=sw.T['bg']).pack()
        self.root.update()

    def test_T_reads_like_a_dict(self):
        self.assertEqual(sw.T['bg'], '#04090b')

    def test_every_shared_widget_restyles(self):
        self._build_one_of_each()
        looktest.switch(self.root, 'dark', True)
        self.assertEqual(looktest.stale_colours(self.root, 'dark', True), [])
        looktest.switch(self.root, 'light', True)
        self.assertEqual(looktest.stale_colours(self.root, 'light', True), [])
        looktest.switch(self.root, 'light', False)
        self.assertEqual(looktest.stale_colours(self.root, 'light', False), [])
        looktest.switch(self.root, 'dark', True, high_contrast=True)
        self.assertEqual(looktest.stale_colours(self.root, 'dark', True, high_contrast=True), [])

    def test_high_contrast_draws_no_slip_and_colours_are_tk_valid(self):
        self._build_one_of_each()
        looktest.switch(self.root, 'dark', True, high_contrast=True)
        self.root.winfo_rgb(sw.T['ch_a'])
        self.root.winfo_rgb(sw.T['ch_b'])
        self.assertFalse(sw.T.glitch)
        sw.mix(sw.T['ch_b'], sw.T['bg'], 0.5)

    def test_bad_callback_does_not_stop_the_watcher(self):
        seen = []

        def bad():
            raise RuntimeError('boom')

        sw.T.on_change(bad)
        sw.T.on_change(lambda: seen.append(sw.T.theme))
        self.addCleanup(lambda: sw.T.off_change(bad))
        sw.T.watch(self.root)
        self._write_user({'theme': 'light'})
        import io
        import contextlib
        with contextlib.redirect_stderr(io.StringIO()):
            self._pump(0.6)
            self.assertEqual(sw.T.theme, 'light')
            self.assertIn('light', seen)
            self._write_user({'theme': 'dark', 'glitch': False})
            self._pump(0.6)
        self.assertEqual(sw.T.theme, 'dark')

    def test_panel_key_survives_high_contrast_round_trip(self):
        looktest.switch(self.root, 'dark', True, high_contrast=True)
        panel = sw.GlitchPanel(self.root, bg='panel')
        panel.pack()
        looktest.switch(self.root, 'dark', True)
        self.assertEqual(panel.inner.cget('bg'), palettes.DARK['PANEL'])
        looktest.switch(self.root, 'light', True, high_contrast=True)
        looktest.switch(self.root, 'light', True)
        self.assertEqual(panel.inner.cget('bg'), palettes.LIGHT['PANEL'])

    def test_glitch_off_draws_no_slip(self):
        font = self.tkfont.Font(root=self.root, family='TkFixedFont', size=10)
        g = sw.GlitchText(self.root, 'TITLE', font, bg=sw.T['bg'])
        g.pack()
        g.burst(strong=True)
        looktest.switch(self.root, 'dark', False)
        g.burst(strong=True)
        self.assertEqual(looktest.stale_colours(self.root, 'dark', False), [])

    def test_style_follows_and_forgets_destroyed(self):
        lbl = self.tk.Label(self.root)
        sw.style(lbl, bg='panel', fg='text')
        looktest.switch(self.root, 'light', True)
        self.assertEqual(lbl.cget('bg'), palettes.LIGHT['PANEL'])
        lbl.destroy()
        looktest.switch(self.root, 'dark', True)  # no TclError

    def test_style_returns_the_widget(self):
        lbl = self.tk.Label(self.root)
        self.assertIs(sw.style(lbl, bg='panel'), lbl)
        self.assertIs(sw.style(lbl, fg='text'), lbl)

    def test_follow_runs_on_switch_and_stops_when_destroyed(self):
        canvas = self.tk.Canvas(self.root)
        seen = []
        sw.follow(canvas, lambda: seen.append(sw.T['accent']))
        self.assertEqual(len(seen), 1)
        looktest.switch(self.root, 'light', True)
        self.assertEqual(seen[-1], palettes.LIGHT['ACCENT'])
        canvas.destroy()
        n = len(seen)
        looktest.switch(self.root, 'dark', True)
        self.assertEqual(len(seen), n)

    def test_bg_key_follows_the_parent(self):
        parent = sw.style(self.tk.Frame(self.root), bg='panel')
        child = sw.style(self.tk.Label(parent), bg=sw.bg_key(parent))
        looktest.switch(self.root, 'light', True)
        self.assertEqual(child.cget('bg'), palettes.LIGHT['PANEL'])
        self.assertEqual(sw.bg_key(self.tk.Frame(self.root, bg='#123456'), 'tile'), 'tile')

    def test_watch_picks_up_the_file(self):
        sw.T.watch(self.root)
        self._write_user({'theme': 'light'})
        self._pump(0.6)
        self.assertEqual(sw.T.theme, 'light')

    def test_half_written_file_keeps_palette(self):
        sw.T.watch(self.root)
        self._write_raw('{"theme": "li')
        self._pump(0.6)
        self.assertEqual(sw.T.theme, 'dark')

    def test_rapid_toggling_ends_on_last(self):
        sw.T.watch(self.root)
        for t in ('light', 'dark', 'light', 'dark', 'light'):
            self._write_user({'theme': t})
            time.sleep(0.04)
        self._pump(0.8)
        self.assertEqual(sw.T.theme, 'light')

    def test_toplevel_restyles(self):
        top = self.tk.Toplevel(self.root)
        sw.style(top, bg='bg')
        looktest.switch(self.root, 'light', True)
        self.assertEqual(looktest.stale_colours(self.root, 'light', True), [])


if __name__ == '__main__':
    unittest.main()
