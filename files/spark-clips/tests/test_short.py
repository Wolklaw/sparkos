"""Make a short: the plan checks, names, sound levels over time and pictures with no
GStreamer pipeline, then a real 1080x1920 short (title card, two moments, music, end card)
made with a software encoder, the way CI runs it. No display, no GPU."""

import os
import shutil
import tempfile
import unittest

import testenv  # noqa: F401 - temporary folders first
from sparkclips import clipfile, pipeline, short, shortwin, vertical


class Plans(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp(prefix='spark-clips-short-plan-')
        cls.clip = os.path.join(cls.folder, 'clip.mp4')
        cls.song = os.path.join(cls.folder, 'song.ogg')
        for path in (cls.clip, cls.song):
            with open(path, 'wb') as f:
                f.write(b'x')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, True)

    def plan(self, **over):
        plan = {'moments': [{'file': self.clip, 'from': 1, 'to': 4}], 'title': '', 'end': ''}
        plan.update(over)
        return plan

    def test_a_clean_plan_has_defaults_and_ranges(self):
        clean = short.check_plan(self.plan(title='  Big   win  ', music=self.song,
                                           game_level=9, music_level='x'),
                                 {self.clip: 10.0})
        m = clean['moments'][0]
        self.assertEqual((m['from'], m['to'], m['mode'], m['position']), (1.0, 4.0, 'crop', 0.5))
        self.assertEqual(clean['title'], 'Big win')
        self.assertEqual(clean['game_level'], 2.0)
        self.assertEqual(clean['music_level'], 0.8)
        self.assertEqual(clean['music'], self.song)

    def test_times_stay_inside_the_clip(self):
        clean = short.check_plan(self.plan(moments=[{'file': self.clip, 'from': -5, 'to': 99}]),
                                 {self.clip: 6.0})
        self.assertEqual((clean['moments'][0]['from'], clean['moments'][0]['to']), (0.0, 6.0))

    def test_long_text_is_cut(self):
        clean = short.check_plan(self.plan(end='y' * 500), {self.clip: 6.0})
        self.assertEqual(len(clean['end']), short.MAX_TEXT)

    def test_bad_plans_say_what_is_wrong(self):
        lengths = {self.clip: 6.0}
        cases = [({'moments': []}, 'one moment'),
                 (self.plan(moments=[{'file': self.clip}] * (short.MAX_MOMENTS + 1)), 'at most'),
                 (self.plan(moments=[{'file': '/nope.mp4'}]), 'no such file'),
                 (self.plan(moments=[{'file': self.clip, 'from': 2, 'to': 2.2}]), 'shorter'),
                 (self.plan(moments=[{'file': self.clip, 'mode': 'zoom'}]), 'framing'),
                 (self.plan(music='/nope.ogg'), 'music')]
        for plan, words in cases:
            with self.assertRaises(short.ShortError) as caught:
                short.check_plan(plan, lengths)
            self.assertIn(words, str(caught.exception))

    def test_free_name_never_overwrites(self):
        first = short.free_name(self.folder, 'Run')
        self.assertTrue(first.endswith('Run short.mp4'))
        open(first, 'w').close()
        self.assertTrue(short.free_name(self.folder, 'Run').endswith('Run short 2.mp4'))
        os.remove(first)

    def test_the_window_plan_adds_up(self):
        moments = [{'file': self.clip, 'name': 'clip', 'length': 10.0, 'from': 1.0, 'to': 4.0,
                    'mode': 'fit', 'position': 0.5, 'caption': 'go', 'mic': False, 'tracks': 1}]
        plan = shortwin.plan_of(moments, {'title': 'T', 'subtitle': '', 'end': ''}, '', 0.7, 0.8)
        self.assertNotIn('name', plan['moments'][0])
        self.assertAlmostEqual(shortwin.total_seconds(plan), short.TITLE_SECONDS + 3.0)
        clean = short.check_plan(plan, {self.clip: 10.0})
        self.assertEqual([k for k, _ in short.segments(clean)], ['title', 'moment'])


class Levels(unittest.TestCase):
    def test_game_sound_fades_in_and_out(self):
        points = short.game_envelope(3.0, 0.7)
        self.assertEqual(points[0], (0.0, 0.0))
        self.assertEqual(points[-1], (3.0, 0.0))
        self.assertEqual(max(v for _t, v in points), 0.7)

    def test_music_ducks_under_moments_and_goes_forward(self):
        parts = [('title', 2.2), ('moment', 4.0), ('end', 2.6)]
        points = short.music_envelope(parts, 0.8, 0.45)
        times = [t for t, _v in points]
        self.assertEqual(times, sorted(set(times)))
        self.assertEqual(points[0], (0.0, 0.0))
        self.assertAlmostEqual(points[-1][0], 8.8)
        self.assertEqual(points[-1][1], 0.0)
        during = [v for t, v in points if 2.6 < t < 6.0]
        self.assertTrue(during and all(abs(v - 0.36) < 1e-9 for v in during), points)
        self.assertIn(0.8, [v for _t, v in points])


class Pictures(unittest.TestCase):
    def test_caption_and_card_are_phone_sized(self):
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("needs Pillow")
        cap = short.caption_image('Clutch')
        self.assertEqual(cap.size, (short.W, short.H))
        self.assertEqual(cap.mode, 'RGBA')
        self.assertEqual(cap.getpixel((5, 5))[3], 0)          # clear outside the plate
        card = short.card_image('A title', 'a line')
        self.assertEqual(card.size, (short.W, short.H))

    def test_the_join_pads_silent_pieces_and_mixes_music(self):
        parts = [{'seconds': 2.0, 'audio': False}, {'seconds': 3.0, 'audio': True}]
        desc = short.join_description(parts, vertical.encoder_tokens('x264enc', short.FPS), True)
        self.assertIn('audiotestsrc wave=silence', desc)
        self.assertIn('queue name=ain1', desc)
        self.assertIn('volume name=mvol', desc)
        self.assertIn('mp4mux', desc)
        no_music = short.join_description(parts, vertical.encoder_tokens('x264enc', short.FPS),
                                          False)
        self.assertNotIn('mvol', no_music)


SOFTWARE = next((e for e in ('x264enc', 'openh264enc')
                 if clipfile.init() is None and pipeline.element_exists(e)), None)


@unittest.skipUnless(SOFTWARE, "needs GStreamer with x264enc or openh264enc")
class Make(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import PIL  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("needs Pillow")
        cls.folder = tempfile.mkdtemp(prefix='spark-clips-short-')
        cls.src = os.path.join(cls.folder, 'wide.mp4')
        cls.song = os.path.join(cls.folder, 'song.ogg')
        enc = 'x264enc key-int-max=30' if SOFTWARE == 'x264enc' else 'openh264enc gop-size=30'
        os.system(f'gst-launch-1.0 -q -e videotestsrc num-buffers=150 pattern=ball ! '
                  f'video/x-raw,width=640,height=360,framerate=30/1 ! videoconvert ! {enc} ! '
                  f'h264parse ! mp4mux name=m ! filesink location="{cls.src}" '
                  f'audiotestsrc num-buffers=230 ! audioconvert ! {vertical.audio_tokens()} ! m. '
                  f'>/dev/null 2>&1')
        os.system(f'gst-launch-1.0 -q -e audiotestsrc num-buffers=600 freq=330 ! audioconvert '
                  f'! vorbisenc ! oggmux ! filesink location="{cls.song}" >/dev/null 2>&1')
        if not os.path.isfile(cls.src) or os.path.getsize(cls.src) < 1000:
            raise unittest.SkipTest("could not make a test clip")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, True)

    def test_a_full_short(self):
        music = self.song if os.path.isfile(self.song) else ''
        plan = {'moments': [{'file': self.src, 'from': 0.5, 'to': 2.0, 'caption': 'One'},
                            {'file': self.src, 'from': 2.5, 'to': 4.5, 'mode': 'fit'}],
                'title': 'Test', 'subtitle': 'a line', 'end': 'Bye', 'music': music}
        dst = os.path.join(self.folder, 'out.mp4')
        seen = []
        short.make_short(plan, dst, progress=seen.append, encoder=SOFTWARE, timeout=300)
        info = clipfile.probe(dst)
        self.assertEqual(info['size'], (short.W, short.H))
        self.assertEqual(info['audio'], 1)
        want = short.TITLE_SECONDS + 1.5 + 2.0 + short.END_SECONDS
        self.assertAlmostEqual(info['duration'], want, delta=0.5)
        self.assertTrue(seen and seen[-1] >= 0.9, seen[-5:])
        self.assertFalse(os.path.exists(dst + '.part'))

    def test_a_bad_plan_leaves_nothing(self):
        dst = os.path.join(self.folder, 'bad.mp4')
        with self.assertRaises(short.ShortError):
            short.make_short({'moments': [{'file': self.src, 'from': 3, 'to': 3.1}]}, dst,
                             encoder=SOFTWARE)
        self.assertFalse(os.path.exists(dst))
        self.assertFalse(os.path.exists(dst + '.part'))


if __name__ == '__main__':
    unittest.main()
