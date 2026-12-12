"""The session windows' colours and text size, with no display needed."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from sparksession import a11y, style  # noqa: E402


class Colours(unittest.TestCase):
    def test_normal_text_4_5_and_borders_3(self):
        bad = [r for r in a11y.audit(a11y.NORMAL, 4.5) if r[1] < r[2]]
        self.assertEqual(bad, [])

    def test_high_contrast_text_7(self):
        bad = [r for r in a11y.audit(a11y.HIGH, 7.0) if r[1] < r[2]]
        self.assertEqual(bad, [])

    def test_high_contrast_has_no_channel_slip(self):
        css = style.build(a11y.Settings(1.0, True, True))
        self.assertNotIn(a11y.NORMAL['CH_A'], css)
        self.assertNotIn(a11y.NORMAL['CH_B'], css)


class Size(unittest.TestCase):
    def test_text_size_scales_every_pt_value(self):
        small = [float(x) for x in re.findall(r'([\d.]+)pt', style.build(a11y.Settings()))]
        big = [float(x) for x in re.findall(r'([\d.]+)pt', style.build(a11y.Settings(2.0, False, True)))]
        self.assertTrue(small)
        self.assertEqual([round(x * 2, 1) for x in small], big)


if __name__ == '__main__':
    unittest.main()
