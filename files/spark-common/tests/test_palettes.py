"""Tests for the shared SparkOS colour palettes and pick()."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import a11y
import palettes


class PaletteTest(unittest.TestCase):
    def test_same_keys(self):
        for p in (palettes.DARK, palettes.LIGHT, palettes.DARK_HC, palettes.LIGHT_HC):
            self.assertEqual(tuple(p), palettes.KEYS)

    def test_dark_is_todays(self):
        self.assertEqual(palettes.DARK['BG'], '#04090b')
        self.assertEqual(palettes.DARK['PANEL'], '#0a1517')
        self.assertEqual(palettes.DARK['TEXT'], '#d4f1ec')
        self.assertEqual(palettes.DARK['ACCENT'], '#3de8c8')
        self.assertEqual(palettes.DARK['CH_A'], '#ff2e88')
        self.assertEqual(palettes.DARK['CH_B'], '#22d8ff')

    def test_contrast_all_four(self):
        cases = (
            ('DARK', palettes.DARK, 4.5),
            ('LIGHT', palettes.LIGHT, 4.5),
            ('DARK_HC', palettes.DARK_HC, 7.0),
            ('LIGHT_HC', palettes.LIGHT_HC, 7.0),
        )
        for name, p, tmin in cases:
            with self.subTest(palette=name):
                bad = [(pair, round(ratio, 2), req)
                       for pair, ratio, req in a11y.audit(p, tmin) if ratio < req]
                self.assertEqual(bad, [], f'{name} failed contrast: {bad}')

    def test_pick(self):
        self.assertEqual(palettes.pick('light', False, True)['BG'], palettes.LIGHT['BG'])
        self.assertEqual(palettes.pick('light', False, True)['CH_A'], palettes.LIGHT['CH_A'])
        self.assertEqual(palettes.pick('dark', False, False)['CH_A'], 'transparent')
        self.assertEqual(palettes.pick('dark', False, False)['CH_B'], 'transparent')
        self.assertEqual(palettes.pick('light', False, False)['CH_A'], 'transparent')
        self.assertEqual(palettes.pick('light', False, False)['CH_B'], 'transparent')
        # High contrast never shows channel slip, even when glitch is on.
        self.assertEqual(palettes.pick('light', True, True)['CH_A'], 'transparent')
        self.assertEqual(palettes.pick('light', True, True)['CH_B'], 'transparent')
        self.assertEqual(palettes.pick('dark', True, True)['CH_A'], 'transparent')
        self.assertEqual(palettes.pick('dark', True, True)['CH_B'], 'transparent')
        self.assertEqual(palettes.pick('light', True, True)['BG'], palettes.LIGHT_HC['BG'])
        self.assertEqual(palettes.pick('dark', True, True)['BG'], palettes.DARK_HC['BG'])
        self.assertEqual(palettes.pick('nonsense', False, True),
                         palettes.pick('dark', False, True))

    def test_pick_returns_a_copy(self):
        for theme in ('dark', 'light'):
            for hc in (False, True):
                p = palettes.pick(theme, hc, True)
                orig_bg = p['BG']
                p['BG'] = 'mutated'
                self.assertEqual(palettes.pick(theme, hc, True)['BG'], orig_bg)
        self.assertEqual(palettes.DARK['BG'], '#04090b')

    def test_a11y_reexports(self):
        self.assertIs(a11y.NORMAL, palettes.DARK)
        self.assertIs(a11y.HIGH, palettes.DARK_HC)
        self.assertEqual(a11y.SURFACES, palettes.SURFACES)
        self.assertEqual(a11y.TEXT_ON_SURFACE, palettes.TEXT_ON_SURFACE)
        self.assertEqual(a11y.BORDERS, palettes.BORDERS)
        self.assertEqual(a11y.FIXED_PAIRS, palettes.FIXED_PAIRS)


if __name__ == '__main__':
    unittest.main()
