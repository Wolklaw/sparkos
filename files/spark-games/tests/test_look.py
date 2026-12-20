"""Spark Games follows the theme and glitch switches live: the library (covers and list, a
selected game), a game page (with an anti-cheat warning), add, settings and stores screens, and
the big screen (rows, a game page and the search keyboard) are checked for colours from another
palette (or the channel slip with glitch off) after each switch. Cover pictures are content and
are not checked.
Run: python3 -m unittest discover -s tests -v   (needs a display; Xvfb in CI)"""

import os
import sys
import unittest

import test_extras as base

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'spark-common'))
try:
    import looktest  # noqa: E402
except ImportError:      # the app was copied without files/spark-common (the image job)
    looktest = None

SWITCHES = (('light', True), ('light', False), ('dark', False), ('dark', True))


@unittest.skipIf(looktest is None, 'looktest.py (files/spark-common) is not next to the app')
@unittest.skipUnless(base.DISPLAY, 'needs a display')
class LookTest(base.WindowTests):
    def check(self, name):
        app = self.app
        for theme, glitch in SWITCHES:
            looktest.switch(app.root, theme, glitch)
            base.pump(app.root, 0.25)
            self.assertEqual(looktest.stale_colours(app.root, theme, glitch), [],
                             (name, theme, glitch))
            looktest.shoot(app.root, f'games-{name}-{theme}-{"glitch" if glitch else "calm"}.png')

    def test_the_watcher_is_running(self):
        from sparkgames import shared_widgets
        app = self.start()
        self.assertIs(shared_widgets.T._watch_root, app.root)

    def test_the_library_and_the_screens(self):
        app = self.start()
        lib = app.library
        base.pump(app.root, 0.6)                 # covers are cut in the background
        lib.selected = 1
        lib.render()
        base.pump(app.root, 0.2)
        self.check('grid')
        lib.set_mode('list')
        base.pump(app.root, 0.2)
        self.check('list')
        lib.set_mode('grid')
        app.show_game(lib.shown[0])
        base.pump(app.root, 0.3)
        self.check('game')
        app.go_back()
        app.show_add()
        base.pump(app.root, 0.2)
        self.check('add')
        app.go_back()
        app.show_settings()
        base.pump(app.root, 0.2)
        self.check('settings')
        app.go_back()
        app.show_stores()
        base.pump(app.root, 0.2)
        self.check('stores')
        app.go_back()

    def test_a_game_with_an_anticheat_warning(self):
        app = self.start()
        game = app.library.shown[0]
        game.anticheat = 'Denied'
        app.show_game(game)
        base.pump(app.root, 0.3)
        self.check('game-anticheat')

    def test_the_big_screen(self):
        app = self.start()
        app.enter_big()
        app.root.geometry('1920x1080')
        base.pump(app.root, 0.5)
        big = app.big
        self.check('big-rows')
        big.pad('right')
        big.toast('Something went wrong', 'pink')
        base.pump(app.root, 0.2)
        self.check('big-toast')
        big.pad('start')
        base.pump(app.root, 0.2)
        self.assertEqual(big.layer, 'page')
        self.check('big-page')
        big.pad('b')
        big.pad('y')
        self.assertEqual(big.layer, 'search')
        base.pump(app.root, 0.2)
        self.check('big-search')
        big.pad('y')
        big.pad('b')
        big.pad('b')


for _name in dir(base.WindowTests):          # the window tests run in test_extras.py
    if _name.startswith('test_') and _name not in LookTest.__dict__:
        setattr(LookTest, _name, None)

if __name__ == '__main__':
    unittest.main()
