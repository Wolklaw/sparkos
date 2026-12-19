"""Tests for files/sparkos-theme/make-gtk-theme.py and SparkOSLight.colors."""
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
THEME_DIR = os.path.abspath(os.path.join(HERE, '..'))
REPO_ROOT = os.path.abspath(os.path.join(THEME_DIR, '..', '..'))
MAKER = os.path.join(THEME_DIR, 'make-gtk-theme.py')

sys.path.insert(0, os.path.join(REPO_ROOT, 'files', 'spark-common'))
import a11y  # noqa: E402
import palettes  # noqa: E402


def _gtk_available():
    for major in (3, 4):
        code = "import gi; gi.require_version('Gtk', '%d.0'); from gi.repository import Gtk" % major
        r = subprocess.run([sys.executable, '-I', '-c', code], capture_output=True)
        if r.returncode != 0:
            return False
    return True


GTK_OK = _gtk_available()


def read_text(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def run_maker(out_dir, *flags):
    subprocess.run([sys.executable, MAKER, out_dir, *flags], check=True)
    return {
        3: read_text(os.path.join(out_dir, 'gtk-3.0', 'gtk.css')),
        4: read_text(os.path.join(out_dir, 'gtk-4.0', 'gtk.css')),
        'index': read_text(os.path.join(out_dir, 'index.theme')),
    }


@unittest.skipUnless(GTK_OK, "GTK 3 and GTK 4 are not importable here")
class MakeGtkTheme(unittest.TestCase):
    def test_default_dark(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, 'SparkOS')
            res = run_maker(out)
            for major in (3, 4):
                css = res[major].lower()
                self.assertIn(palettes.DARK['BG'].lower(), css)
                self.assertIn(palettes.DARK['TEXT'].lower(), css)
                self.assertIn('#ff2e88', css)
                self.assertIn('#22d8ff', css)
            self.assertIn('GtkTheme=SparkOS', res['index'])

    def test_calm_dark_has_no_slip(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, 'SparkOS-Calm')
            res = run_maker(out, '--calm')
            for major in (3, 4):
                css = res[major].lower()
                self.assertIn(palettes.DARK['BG'].lower(), css)
                self.assertIn(palettes.DARK['TEXT'].lower(), css)
                self.assertNotIn('#ff2e88', css)
                self.assertNotIn('#22d8ff', css)
            self.assertIn('GtkTheme=SparkOS-Calm', res['index'])

    def test_light(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, 'SparkOS-Light')
            res = run_maker(out, '--light')
            for major in (3, 4):
                css = res[major].lower()
                self.assertIn(palettes.LIGHT['BG'].lower(), css)
                self.assertIn(palettes.LIGHT['TEXT'].lower(), css)
                self.assertIn(palettes.LIGHT['ACCENT'].lower(), css)
                self.assertIn('#ff2e88', css)
                self.assertIn('#22d8ff', css)
            self.assertIn('GtkTheme=SparkOS-Light', res['index'])

    def test_light_calm_has_no_slip(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, 'SparkOS-Light-Calm')
            res = run_maker(out, '--light', '--calm')
            for major in (3, 4):
                css = res[major].lower()
                self.assertIn(palettes.LIGHT['BG'].lower(), css)
                self.assertIn(palettes.LIGHT['TEXT'].lower(), css)
                self.assertNotIn('#ff2e88', css)
                self.assertNotIn('#22d8ff', css)
            self.assertIn('GtkTheme=SparkOS-Light-Calm', res['index'])


class ColorSchemes(unittest.TestCase):
    def test_sparkos_light_colors_matches_sections(self):
        schemes = os.path.join(REPO_ROOT, 'files', 'system', 'usr', 'share', 'color-schemes')
        dark_path = os.path.join(schemes, 'SparkOS.colors')
        light_path = os.path.join(schemes, 'SparkOSLight.colors')
        self.assertTrue(os.path.isfile(light_path), 'SparkOSLight.colors missing')
        sections = lambda p: re.findall(r'^\[.+\]$', read_text(p), re.M)
        self.assertEqual(sections(dark_path), sections(light_path))
        text = read_text(light_path)
        self.assertIn('ColorScheme=SparkOSLight', text)
        bg = ','.join(str(int(palettes.LIGHT['BG'][i:i + 2], 16)) for i in (1, 3, 5))
        fg = ','.join(str(int(palettes.LIGHT['TEXT'][i:i + 2], 16)) for i in (1, 3, 5))
        self.assertIn(f'BackgroundNormal={bg}', text)
        self.assertIn(f'ForegroundNormal={fg}', text)


if __name__ == '__main__':
    unittest.main()


class LightContrast(unittest.TestCase):
    """The colours the maker writes for the light theme meet the spec's contrast floors."""

    def test_green_and_palette_pairs(self):
        sys.path.insert(0, THEME_DIR)
        import importlib.util
        spec = importlib.util.spec_from_file_location('make_gtk_theme', MAKER)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        tbl = mod.make_tables(True)
        pal = tbl['pal']
        colours = {k: pal[k] for k in a11y.TEXT_ON_SURFACE}
        colours['GREEN'] = [c for _, c in tbl['text_hues'] if c.startswith('#') and c not in pal.values()][0]
        for name, fg in colours.items():
            for surface in a11y.SURFACES:
                self.assertGreaterEqual(a11y.contrast(fg, pal[surface]), 4.5, '%s on %s' % (name, surface))
        for surface in a11y.SURFACES:
            self.assertGreaterEqual(a11y.contrast(pal['LINE2'], pal[surface]), 3.0, 'LINE2 on ' + surface)
        self.assertGreaterEqual(a11y.contrast(pal['ON_ACCENT'], pal['ACCENT']), 4.5)

    def test_hover_veil_is_dark_on_light(self):
        spec = __import__('importlib.util').util.spec_from_file_location('make_gtk_theme2', MAKER)
        mod = __import__('importlib.util').util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        c, a = mod.map_colour((255, 255, 255), 0.2, 'bg', mod.make_tables(True))
        self.assertEqual(c, mod.rgb(palettes.LIGHT['TEXT']))
        self.assertEqual(a, 0.2)


class CalmBot(unittest.TestCase):
    def test_calm_bot_has_no_channel_slip(self):
        svg = read_text(os.path.join(THEME_DIR, 'sparkos-bot-calm.svg')).lower()
        for needle in ('#ff2e88', '#22d8ff', 'filter'):
            self.assertNotIn(needle, svg)
        self.assertIn('#9be8b8', svg)  # still the bot
