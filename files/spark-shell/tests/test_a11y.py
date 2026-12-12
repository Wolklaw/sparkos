"""The accessibility settings and the colours, with no display needed.

    env -u DISPLAY -u WAYLAND_DISPLAY python3 -m unittest discover -s files/spark-shell/tests -p 'test_a11y.py'

Contrast (WCAG 2.1): body text 4.5:1 and control borders 3:1 in the normal palette, 7:1 for text in
high contrast. A colour change that drops a pair below its line fails here, naming the pair."""
import json
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from sparkshell import a11y, accessmenu, theme  # noqa: E402

try:                                    # needs the Gtk4SessionLock typelib, absent in the CI container
    from sparkshell import lockscreen
except ValueError:
    lockscreen = None


class Contrast(unittest.TestCase):
    def check(self, colors, text_min):
        bad = [(n, round(r, 2), m) for n, r, m in a11y.audit(colors, text_min) if r < m]
        self.assertEqual(bad, [], 'pairs below their minimum (name, ratio, minimum)')

    def test_normal_palette(self):
        self.check(a11y.NORMAL, 4.5)

    def test_high_contrast_palette(self):
        self.check(a11y.HIGH, 7.0)

    def test_the_maths(self):
        self.assertAlmostEqual(a11y.contrast('#000000', '#ffffff'), 21.0, places=1)
        self.assertAlmostEqual(a11y.contrast('#777777', '#777777'), 1.0)

    def test_high_contrast_has_no_channel_slip(self):
        self.assertEqual((a11y.HIGH['CH_A'], a11y.HIGH['CH_B']), ('transparent', 'transparent'))
        css = theme.build(a11y.Settings(1.0, True, True))
        self.assertNotIn(a11y.NORMAL['CH_A'], css)
        self.assertNotIn(a11y.NORMAL['CH_B'], css)


class Reading(unittest.TestCase):
    def test_defaults_and_junk(self):
        self.assertEqual(a11y.parse({}), a11y.Settings(1.0, False, True))
        self.assertEqual(a11y.parse('nope'), a11y.Settings())
        self.assertEqual(a11y.parse({'text_scale': 'big', 'high_contrast': 'yes',
                                     'animations': 0}), a11y.Settings(1.0, False, True))

    def test_values_and_limits(self):
        self.assertEqual(a11y.parse({'text_scale': 1.5, 'high_contrast': True,
                                     'animations': False}), a11y.Settings(1.5, True, False))
        self.assertEqual(a11y.clamp_scale(9), 2.0)
        self.assertEqual(a11y.clamp_scale(0.1), 0.75)
        self.assertEqual(a11y.clamp_scale(float('nan')), 1.0)

    def test_load_from_a_file(self):
        with tempfile.TemporaryDirectory() as d:
            env = {'XDG_CONFIG_HOME': d}
            self.assertEqual(a11y.load(env), a11y.Settings())
            os.makedirs(os.path.join(d, 'spark'))
            with open(a11y.appearance_path(env), 'w') as f:
                json.dump({'text_scale': 1.25, 'animations': False}, f)
            self.assertEqual(a11y.load(env), a11y.Settings(1.25, False, False))
            with open(a11y.appearance_path(env), 'w') as f:
                f.write('{broken')
            self.assertEqual(a11y.load(env), a11y.Settings())


class Scaling(unittest.TestCase):
    def test_pt_sizes_scale(self):
        self.assertEqual(a11y.scale_css('a{font-size:9pt} b{font-size:10.5pt}', 2.0),
                         'a{font-size:18pt} b{font-size:21pt}')
        self.assertEqual(a11y.scale_css('a{font-size:9pt}', 1.0), 'a{font-size:9pt}')

    def test_every_stylesheet_follows_the_scale(self):
        for build in [theme.build] + ([lockscreen.build_css] if lockscreen else []):
            normal = build(a11y.Settings())
            big = build(a11y.Settings(2.0, False, True))
            sizes = [float(x) for x in re.findall(r'([\d.]+)pt', normal)]
            bigger = [float(x) for x in re.findall(r'([\d.]+)pt', big)]
            self.assertTrue(sizes)
            self.assertEqual([round(s * 2, 1) for s in sizes], bigger)

    def test_panel_height_only_grows(self):
        self.assertEqual(a11y.scale_px(40, 0.75), 40)
        self.assertEqual(a11y.scale_px(40, 2.0), 80)


class Spoken(unittest.TestCase):
    def test_markup_is_not_read_out(self):
        self.assertEqual(a11y.plain('<b>Hi</b> &amp; <a href="x">you</a>'), 'Hi & you')
        self.assertEqual(a11y.spoken('Done', 'All <i>files</i> copied', 'Files'),
                         'Files: Done. All files copied')
        self.assertEqual(a11y.spoken('Only a summary'), 'Only a summary')


class Menu(unittest.TestCase):
    def test_steps_stop_at_the_ends(self):
        s = accessmenu.TEXT_STEPS
        self.assertEqual(accessmenu.step(s, 1.0, 1), 1.25)
        self.assertEqual(accessmenu.step(s, 1.25, -1), 1.0)
        self.assertEqual(accessmenu.step(s, 2.0, 1), 2.0)
        self.assertEqual(accessmenu.step(s, 1.0, -1), 1.0)
        self.assertEqual(accessmenu.step(s, 1.1, 1), 1.25)

    def test_commands_are_spark_access(self):
        self.assertEqual(accessmenu.ARGV['text-size'](1.25),
                         ['spark', 'access', 'text-size', '125'])
        self.assertEqual(accessmenu.ARGV['high-contrast'](True),
                         ['spark', 'access', 'high-contrast', 'on'])
        self.assertEqual(accessmenu.ARGV['reduced-motion'](False),
                         ['spark', 'access', 'motion', 'full'])
        self.assertEqual(accessmenu.ARGV['cursor-size'](48),
                         ['spark', 'access', 'cursor-size', '48'])

    def test_the_menu_never_writes_config(self):
        with open(accessmenu.__file__) as f:
            source = f.read()
        self.assertNotIn('json.dump', source)
        self.assertNotIn("'w')", source)


if __name__ == '__main__':
    unittest.main()
