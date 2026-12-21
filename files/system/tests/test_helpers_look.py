"""The system helpers follow the theme and glitch switches: spark-ask and spark-screen-pick (GTK 4
CSS built from a11y.palette), and spark-share (Tk colours from shared_widgets.Palette). Each
helper is loaded from its file. The shared modules come from files/spark-common here; on an
installed system they are in /usr/share/spark/common, which each helper puts on sys.path itself.

The glitch-off rule: no channel-slip colour (#ff2e88, #22d8ff, or their rgba forms) in any CSS."""

import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import tkinter as tk
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.normpath(os.path.join(HERE, '..', '..'))
COMMON = os.path.join(FILES, 'spark-common')
sys.path.insert(0, COMMON)

import a11y  # noqa: E402
import palettes  # noqa: E402

SLIP_HEX = ('#ff2e88', '#22d8ff', 'rgba(255,46,136', 'rgba(34,216,255')
HELPERS = (
    'system/usr/bin/spark-ask',
    'system/usr/libexec/spark-screen-pick',
    'system/usr/bin/spark-share',
)


def load(rel: str, name: str):
    path = os.path.join(FILES, rel)
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class HelpersParse(unittest.TestCase):

    def test_every_helper_is_valid_python(self):
        for rel in HELPERS:
            with self.subTest(helper=rel):
                with open(os.path.join(FILES, rel), encoding='utf-8') as f:
                    compile(f.read(), rel, 'exec')


class GtkHelperCss(unittest.TestCase):

    def test_spark_ask_light_css_uses_the_light_background(self):
        ask = load('system/usr/bin/spark-ask', 'spark_ask')
        css = ask.build(a11y.Settings(theme='light', glitch=False))
        self.assertIn(palettes.LIGHT['BG'], css)

    def test_spark_ask_glitch_off_has_no_slip_colour(self):
        ask = load('system/usr/bin/spark-ask', 'spark_ask')
        for theme in ('dark', 'light'):
            css = ask.build(a11y.Settings(theme=theme, glitch=False)).lower()
            for hex_value in SLIP_HEX:
                with self.subTest(theme=theme, colour=hex_value):
                    self.assertNotIn(hex_value, css)

    def test_spark_screen_pick_light_css_uses_the_light_background(self):
        pick = load('system/usr/libexec/spark-screen-pick', 'spark_screen_pick')
        css = pick.build(a11y.Settings(theme='light', glitch=False))
        self.assertIn(palettes.LIGHT['BG'], css)

    def test_spark_screen_pick_glitch_off_has_no_slip_colour(self):
        pick = load('system/usr/libexec/spark-screen-pick', 'spark_screen_pick')
        for theme in ('dark', 'light'):
            css = pick.build(a11y.Settings(theme=theme, glitch=False)).lower()
            for hex_value in SLIP_HEX:
                with self.subTest(theme=theme, colour=hex_value):
                    self.assertNotIn(hex_value, css)


class TkHelperColours(unittest.TestCase):

    def palette_for(self, theme: str, glitch: bool):
        import shared_widgets
        tmp = tempfile.mkdtemp()
        base = os.path.join(tmp, 'conf', 'spark')
        os.makedirs(base)
        with open(os.path.join(base, 'appearance.json'), 'w', encoding='utf-8') as f:
            json.dump({'theme': theme, 'glitch': glitch}, f)
        env = {'XDG_CONFIG_HOME': os.path.join(tmp, 'conf'),
               'SPARK_APPEARANCE_SYSTEM': os.path.join(tmp, 'none.json')}
        return shared_widgets.Palette(environ=env)

    def test_spark_share_light_colours_use_the_light_background(self):
        share = load('system/usr/bin/spark-share', 'spark_share')
        got = share.colours(self.palette_for('light', True))
        self.assertEqual(got['bg'], palettes.LIGHT['BG'])

    def test_spark_share_glitch_off_draws_no_slip_colour(self):
        share = load('system/usr/bin/spark-share', 'spark_share')
        got = share.colours(self.palette_for('dark', False))
        for value in got.values():
            self.assertNotIn(str(value).lower(), SLIP_HEX)


STRINGS = {'title': 'Share', 'heading': 'SHARE', 'sub': 'pick one', 'screens': 'Screens',
           'windows': 'Windows', 'untitled': 'untitled', 'cancel': 'Cancel', 'share': 'Share'}


class TkAskColours(unittest.TestCase):
    """spark-screen-pick's Tk fallback takes its colours from shared_widgets.T, not hex.
    It needs a display (run under xvfb-run); it skips without one."""

    def setUp(self):
        try:
            tk.Tk().destroy()
        except tk.TclError:
            self.skipTest('no display')
        import shared_widgets
        self.sw = shared_widgets
        self.addCleanup(shared_widgets.T.set_for_test, 'dark', False, True)

    def colours_for(self, theme: str, high_contrast: bool = False):
        self.sw.T.set_for_test(theme, high_contrast, True)
        pick = load('system/usr/libexec/spark-screen-pick', 'spark_screen_pick')
        seen = {}

        def fake_mainloop(root, n=0):
            seen['root'] = root.cget('bg')
            seen['widgets'] = [w.cget('bg') for w in root.winfo_children()]
            seen['listbox'] = next(w for w in root.winfo_children()
                                   if isinstance(w, tk.Listbox)).cget('bg')
            root.destroy()

        outs = [{'name': 'DP-1', 'size': '1920x1080', 'desc': 'panel'}]
        with mock.patch.object(tk.Tk, 'mainloop', fake_mainloop):
            pick.ask_tk(outs, [], STRINGS)
        return seen

    def test_light_window_uses_the_light_palette(self):
        seen = self.colours_for('light')
        self.assertEqual(seen['root'], palettes.LIGHT['BG'])
        self.assertEqual(seen['listbox'], palettes.LIGHT['PANEL'])

    def test_dark_window_uses_the_dark_palette(self):
        seen = self.colours_for('dark')
        self.assertEqual(seen['root'], palettes.DARK['BG'])
        self.assertEqual(seen['listbox'], palettes.DARK['PANEL'])

    def test_high_contrast_light_window_uses_the_high_contrast_palette(self):
        seen = self.colours_for('light', high_contrast=True)
        self.assertEqual(seen['root'], palettes.LIGHT_HC['BG'])


if __name__ == '__main__':
    unittest.main()
