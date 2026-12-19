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
import palettes  # noqa: E402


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
