"""The sign-in bot: the blow timeline and the drawing need no display; reduced motion is checked
with the widget only when GTK and a display are there."""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))

from sparksession import bot  # noqa: E402


class PoseTests(unittest.TestCase):
    def test_hammer_starts_raised_and_lands(self):
        self.assertEqual(bot.pose(0)['arm'], bot.RAISED)
        landed = bot.pose(bot.DROP + 0.2)
        self.assertEqual(landed['arm'], 0.0)

    def test_sparks_and_slip_only_after_the_landing(self):
        self.assertEqual(bot.pose(bot.DROP - 0.01)['spark'], 0.0)
        self.assertFalse(bot.pose(bot.DROP - 0.01)['slip'])
        self.assertTrue(bot.pose(bot.DROP + 0.01)['slip'])
        self.assertGreater(bot.pose(bot.DROP + 0.01)['spark'], 0.8)
        self.assertFalse(bot.pose(bot.DROP + 0.5)['slip'])
        self.assertEqual(bot.pose(bot.DROP + 0.5)['spark'], 0.0)

    def test_ambient_blow_lifts_the_hammer_again(self):
        self.assertAlmostEqual(bot.pose(bot.BLOW_LENGTH)['arm'], bot.RAISED, places=3)

    def test_final_blow_keeps_the_hammer_down(self):
        self.assertEqual(bot.pose(bot.FINAL_LENGTH, final=True)['arm'], 0.0)
        self.assertLess(bot.FINAL_LENGTH, 1.0)

    def test_still_is_the_moment_of_the_blow(self):
        s = bot.still()
        self.assertEqual(s['arm'], 0.0)
        self.assertGreater(s['spark'], 0)


class DrawTests(unittest.TestCase):
    def test_draws_every_pose_without_error(self):
        try:
            import cairo
        except ImportError:
            self.skipTest('no pycairo')
        for p in (bot.rest(), bot.still(), bot.pose(0.3), bot.pose(0.3, final=True)):
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 128, 128)
            bot.draw(cairo.Context(surf), 128, 128, p)
            self.assertTrue(any(surf.get_data()))


@unittest.skipUnless(os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'), 'needs a display')
class ReducedMotionTests(unittest.TestCase):
    def test_still_widget_never_moves_and_final_returns_at_once(self):
        import gi
        gi.require_version('Gtk', '4.0')
        from gi.repository import Gtk
        Gtk.init_check()
        w = bot.build_widget(False)
        calls = []
        w.every(1)
        w.blow()
        w.final(lambda: calls.append(1))
        self.assertEqual(calls, [1])
        self.assertEqual(w.pose, bot.still())
        self.assertIsNone(w._timer)


if __name__ == '__main__':
    unittest.main()
