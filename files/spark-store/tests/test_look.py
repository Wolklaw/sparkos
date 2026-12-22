"""Spark Store follows the theme and glitch switches live: each page is checked for colours
from another palette (or the channel slip with glitch off) after every switch.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
import test_spark_store as base  # noqa: E402  (sets the test environment)
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None

SWITCHES = (('light', True), ('light', False), ('dark', False), ('dark', True))


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
@unittest.skipUnless(base.have_display(), 'needs a display')
class LookTest(unittest.TestCase):
    # the same fake flatpak and window as the UI tests, without their test methods
    setUpClass = classmethod(base.UITests.setUpClass.__func__)
    tearDownClass = classmethod(base.UITests.tearDownClass.__func__)
    setUp = base.UITests.setUp
    tearDown = base.UITests.tearDown
    pump = base.UITests.pump

    def check_page(self, name):
        root = self.store.root
        for theme, glitch in SWITCHES:
            looktest.switch(root, theme, glitch)
            self.assertEqual(looktest.stale_colours(root, theme, glitch), [],
                             (name, theme, glitch))
            looktest.shoot(root, f'store-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_every_page_follows_both_switches(self):
        s = self.store
        self.check_page('home')
        s.go('category', 'games')
        self.check_page('category')
        s.search.set('draw')
        self.pump(lambda: s.page == 'search')
        self.check_page('search')
        s.search.set('', fire=False)
        s.go('home')
        s.open_app(s.catalog.apps['org.example.Paint'])
        page = s.pages['app']
        self.pump(lambda: 'org.example.Paint' in page.facts)
        page.ask_remove()
        self.check_page('app')
        s.open_app(s.spark_by_id['dev.wolklaw.SparkAlpha'])
        self.check_page('spark-app')
        s.go('installed')
        self.check_page('installed')
        s.go('updates')
        self.check_page('updates')
        s.install(s.pages['app'].subject_for(s.catalog.apps['org.example.Tunes']))
        self.pump(lambda: s.queue.current() is not None)
        s.go('queue')
        self.check_page('queue')

    def test_the_watcher_is_running(self):
        from sparkstore import shared_widgets
        self.assertIs(shared_widgets.T._watch_root, self.store.root)


if __name__ == '__main__':
    unittest.main()
