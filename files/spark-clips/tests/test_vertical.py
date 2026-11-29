"""The vertical export (TikTok, Shorts, Reels): the framing maths with no GStreamer, then a
real 1080x1920 file made from a small test clip with a software encoder, the way CI runs it.
No display, no GPU."""

import os
import shutil
import tempfile
import unittest

import testenv  # noqa: F401 - temporary folders first
from sparkclips import clipfile, pipeline, vertical


class Framing(unittest.TestCase):
    def test_crop_box_is_a_centred_9_by_16_slice(self):
        left, right, top, bottom = vertical.crop_box(1920, 1080)
        self.assertEqual((top, bottom), (0, 0))
        width = 1920 - left - right
        self.assertAlmostEqual(width / 1080, 9 / 16, delta=0.01)
        self.assertLessEqual(abs(left - right), 2)
        self.assertEqual(width % 2, 0)

    def test_crop_position_moves_the_slice_and_stays_inside(self):
        l0, r0, _, _ = vertical.crop_box(2560, 1440, 0.0)
        l1, r1, _, _ = vertical.crop_box(2560, 1440, 1.0)
        self.assertEqual(l0, 0)
        self.assertEqual(r1, 0)
        self.assertEqual(2560 - l0 - r0, 2560 - l1 - r1)
        for odd in (-3.0, 7.0):
            left, right, _, _ = vertical.crop_box(2560, 1440, odd)
            self.assertGreaterEqual(left, 0)
            self.assertGreaterEqual(right, 0)

    def test_a_picture_already_taller_than_9_by_16_is_cut_top_and_bottom(self):
        left, right, top, bottom = vertical.crop_box(1080, 2400)
        self.assertEqual((left, right), (0, 0))
        self.assertAlmostEqual(1080 / (2400 - top - bottom), 9 / 16, delta=0.01)

    def test_fit_height_keeps_the_shape(self):
        self.assertEqual(vertical.fit_height(1920, 1080), 608)
        self.assertEqual(vertical.fit_height(2560, 1440), 608)
        self.assertEqual(vertical.fit_height(3440, 1440) % 2, 0)

    def test_free_name_never_overwrites(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        first = vertical.free_name(folder, 'Game 2026-11-29')
        self.assertEqual(os.path.basename(first), 'Game 2026-11-29 vertical.mp4')
        open(first, 'wb').close()
        second = vertical.free_name(folder, 'Game 2026-11-29')
        self.assertEqual(os.path.basename(second), 'Game 2026-11-29 vertical 2.mp4')

    def test_descriptions_end_in_the_muxer_and_fit_blurs(self):
        enc = vertical.encoder_tokens('x264enc', 60)
        crop = vertical.video_description('crop', 1920, 1080, 0.5, enc)
        fit = vertical.video_description('fit', 1920, 1080, 0.5, enc)
        self.assertIn('format=I420', crop)
        self.assertIn('format=NV12',
                      vertical.video_description('crop', 1920, 1080, 0.5,
                                                 vertical.encoder_tokens('vah264enc', 60)))
        for text in (crop, fit):
            self.assertIn('width=1080,height=1920', text)
            self.assertTrue(text.rstrip().endswith('mux.video_0'))
        self.assertIn('videocrop', crop)
        self.assertNotIn('gaussianblur', crop)
        self.assertIn('gaussianblur', fit)
        with self.assertRaises(vertical.VerticalError):
            vertical.video_description('stretch', 1920, 1080, 0.5, enc)

    def test_preview_is_9_by_16(self):
        from PIL import Image
        frame = Image.new('RGB', (640, 360), (200, 40, 90))
        for mode in vertical.MODES:
            shot = vertical.preview(frame, mode, 0.5, width=180)
            self.assertEqual(shot.size, (180, 320))


SOFTWARE = next((e for e in ('x264enc', 'openh264enc')
                 if clipfile.init() is None and pipeline.element_exists(e)), None)


@unittest.skipUnless(SOFTWARE, "needs GStreamer with x264enc or openh264enc")
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp(prefix='spark-clips-vertical-')
        cls.src = os.path.join(cls.folder, 'wide.mp4')
        enc = 'x264enc key-int-max=30' if SOFTWARE == 'x264enc' else 'openh264enc gop-size=30'
        os.system(f'gst-launch-1.0 -q -e videotestsrc num-buffers=150 pattern=ball ! '
                  f'video/x-raw,width=640,height=360,framerate=30/1 ! videoconvert ! {enc} ! '
                  f'h264parse ! mp4mux name=m ! filesink location="{cls.src}" '
                  f'audiotestsrc num-buffers=230 ! audioconvert ! {vertical.audio_tokens()} ! m. '
                  f'>/dev/null 2>&1')
        if not os.path.isfile(cls.src) or os.path.getsize(cls.src) < 1000:
            raise unittest.SkipTest("could not make a test clip")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, True)

    def check(self, mode):
        dst = os.path.join(self.folder, f'{mode}.mp4')
        seen = []
        vertical.make_vertical(self.src, dst, 1.0, 3.0, mode=mode, encoder=SOFTWARE,
                               progress=seen.append, timeout=120)
        info = clipfile.probe(dst)
        self.assertEqual(info['size'], (vertical.OUT_W, vertical.OUT_H))
        self.assertTrue(info['video'])
        self.assertGreaterEqual(info['audio'], 1)
        self.assertAlmostEqual(info['duration'], 2.0, delta=0.4)
        self.assertTrue(seen and seen[-1] >= 0.9, seen[-5:])
        self.assertFalse(os.path.exists(dst + '.part'))

    def test_crop(self):
        self.check('crop')

    def test_fit(self):
        self.check('fit')

    def test_a_bad_range_fails_and_leaves_nothing(self):
        dst = os.path.join(self.folder, 'bad.mp4')
        with self.assertRaises(vertical.VerticalError):
            vertical.make_vertical(self.src, dst, 3.0, 2.0, encoder=SOFTWARE)
        self.assertFalse(os.path.exists(dst))
        self.assertFalse(os.path.exists(dst + '.part'))


if __name__ == '__main__':
    unittest.main()
