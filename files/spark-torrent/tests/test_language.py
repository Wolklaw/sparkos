"""The French interface: every sentence translated with the same blanks, and text that fits.
CI runs the whole suite twice, with SPARK_LANG=en and fr."""

import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
for var in ('XDG_STATE_HOME', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_RUNTIME_DIR'):
    os.environ[var] = tempfile.mkdtemp(prefix=f'spark-torrent-{var.lower()}-')
os.environ['SPARK_TORRENT_REDUCED_MOTION'] = '1'

from langcheck import clipped, fields, table_problems  # noqa: E402
from sparktorrent import core, text  # noqa: E402

try:
    import libtorrent as lt
except ImportError:
    lt = None


class Tables(unittest.TestCase):
    def test_french_is_complete(self):
        self.assertEqual(table_problems(text.EN, text.FR), [])

    def test_every_sentence_fills_in(self):
        for key, value in text.EN.items():
            for table in (text.EN, text.FR):
                filled = table[key].format(**{name: 'X' for name in fields(value)})
                self.assertNotIn('{', filled, key)

    def test_every_state_reason_and_choice_has_words(self):
        for state in ('downloading', 'seeding', 'done', 'paused', 'checking', 'metadata',
                      'error'):
            self.assertIn('state.' + state, text.EN)
        for reason in ('no_hash', 'missing', 'too_big', 'web', 'unknown'):
            self.assertIn('bad.' + reason, text.EN)
        for ratio in core.RATIOS:
            self.assertIn('ratio.' + ratio, text.EN)


def have_display() -> bool:
    return bool(os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'))


@unittest.skipUnless(have_display(), "needs a display")
@unittest.skipIf(lt is None, "libtorrent is not installed")
class Fits(unittest.TestCase):
    def test_no_clipped_text(self):
        from sparktorrent.app import App
        from sparktorrent.engine import Engine
        tmp = tempfile.mkdtemp(prefix='spark-torrent-fits-')
        self.addCleanup(shutil.rmtree, tmp, True)
        engine = Engine(os.path.join(tmp, 'data'), dict(core.DEFAULTS), test=True)
        app = App(engine=engine, opener=lambda argv: True,
                  confirm_add=lambda a, p, f: (os.path.join(tmp, 'dl'), None),
                  ask=lambda *a, **k: False, tell=lambda *a, **k: None,
                  error=lambda *a, **k: None)
        self.addCleanup(app.close)
        app.root.geometry('1100x600')

        def pump(seconds):
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                app.root.update()
                time.sleep(0.01)
        pump(0.5)
        self.assertEqual(clipped(app.root), [], "empty list")
        app.add_items(['magnet:?xt=urn:btih:' + 'cd' * 20 + '&dn=Some+File'])
        pump(1.2)
        self.assertEqual(clipped(app.root), [], "list")
        app.show(app.settings_screen)
        pump(0.5)
        self.assertEqual(clipped(app.root), [], "settings")


if __name__ == '__main__':
    unittest.main()
