"""Tests for Spark Shell's theme/glitch-aware default wallpaper selection. No display needed.

    env -u DISPLAY -u WAYLAND_DISPLAY python3 -m unittest discover -s files/spark-shell/tests -p 'test_config.py'
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from sparkshell import a11y, config  # noqa: E402


class WallpaperDefaults(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        for folder in ('SparkOS', 'SparkOS-Calm', 'SparkOS-Light', 'SparkOS-Light-Calm'):
            imgs = os.path.join(self.root, folder, 'contents', 'images')
            os.makedirs(imgs)
            open(os.path.join(imgs, '3840x2160.png'), 'wb').close()
        self.env_patch = mock.patch.dict(os.environ, {'SPARK_SHELL_WALLPAPER_ROOT': self.root})
        self.env_patch.start()

    def tearDown(self):
        self.env_patch.stop()
        self.tmp.cleanup()

    def test_default_wallpaper_paths(self):
        self.assertTrue(config.default_wallpaper('dark', True).endswith(
            'SparkOS/contents/images/3840x2160.png'))
        self.assertTrue(config.default_wallpaper('dark', False).endswith(
            'SparkOS-Calm/contents/images/3840x2160.png'))
        self.assertTrue(config.default_wallpaper('light', True).endswith(
            'SparkOS-Light/contents/images/3840x2160.png'))
        self.assertTrue(config.default_wallpaper('light', False).endswith(
            'SparkOS-Light-Calm/contents/images/3840x2160.png'))

    def test_is_default(self):
        for theme in ('dark', 'light'):
            for glitch in (True, False):
                self.assertTrue(config.is_default(config.default_wallpaper(theme, glitch)))
                self.assertTrue(config.is_default(config.DEFAULTS[(theme, glitch)]))
        self.assertFalse(config.is_default(''))
        self.assertFalse(config.is_default('/tmp/my-photo.png'))

    def test_default_wallpaper_follows(self):
        got = config.wallpaper_file({'wallpaper': ''}, a11y.Settings(theme='light', glitch=False))
        self.assertTrue(got.endswith('SparkOS-Light-Calm/contents/images/3840x2160.png'))
        got2 = config.wallpaper_file(
            {'wallpaper': config.default_wallpaper('dark', True)},
            a11y.Settings(theme='light', glitch=True),
        )
        self.assertTrue(got2.endswith('SparkOS-Light/contents/images/3840x2160.png'))
        got3 = config.wallpaper_file(
            {'wallpaper': config.DEFAULTS[('dark', True)]},
            a11y.Settings(theme='dark', glitch=False),
        )
        self.assertTrue(got3.endswith('SparkOS-Calm/contents/images/3840x2160.png'))

    def test_own_wallpaper_stays(self):
        pic = os.path.join(self.root, 'mine.png')
        open(pic, 'wb').close()
        self.assertEqual(config.wallpaper_file({'wallpaper': pic}, a11y.Settings(theme='light')), pic)
        self.assertEqual(
            config.wallpaper_file({'wallpaper': pic}, a11y.Settings(theme='light', glitch=False)),
            pic,
        )

    def test_missing_user_wallpaper_falls_back(self):
        missing = os.path.join(self.root, 'gone.png')
        got = config.wallpaper_file({'wallpaper': missing}, a11y.Settings(theme='light', glitch=True))
        self.assertTrue(got.endswith('SparkOS-Light/contents/images/3840x2160.png'))


if __name__ == '__main__':
    unittest.main()
