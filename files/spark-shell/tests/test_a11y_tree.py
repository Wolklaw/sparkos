#!/usr/bin/env python3
"""Walks the shell's widgets the way a screen reader would and fails on an unnamed button, an
unlabelled field, or the same text twice in one container (a duplicate glitch layer). Also checks
that the text size reaches the CSS and that the shared reader follows appearance.json. Needs a
display: Xvfb in CI, or the headless compositor (tests/headless.sh); elsewhere it skips."""

import json
import os
import sys
import tempfile
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

HAVE_DISPLAY = bool(os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'))
if HAVE_DISPLAY:
    import gi
    gi.require_version('Gtk', '4.0')
    from gi.repository import GLib, Gtk  # noqa: E402
    Gtk.init()
    from sparkshell import a11y, accessmenu, notifyui, osd, panel, theme  # noqa: E402
    from sparkshell.notifyd import Notification  # noqa: E402


def pump():
    context = GLib.MainContext.default()
    while context.pending():
        context.iteration(False)


def find(widget, kind, label):
    stack = [widget]
    while stack:
        node = stack.pop()
        if isinstance(node, kind) and node.get_label() == label:
            return node
        child = node.get_first_child()
        while child:
            stack.append(child)
            child = child.get_next_sibling()
    return None


@unittest.skipUnless(HAVE_DISPLAY, 'needs a display')
class Tree(unittest.TestCase):
    def test_the_walker_catches_what_it_should(self):
        box = Gtk.Box()
        box.append(Gtk.Button())                       # icon-only, no name
        box.append(Gtk.Entry())                        # no label
        box.append(Gtk.Label(label='GLITCH'))
        box.append(Gtk.Label(label='GLITCH'))          # the duplicate layer
        found = a11y.problems(box)
        self.assertEqual(len(found), 3, found)
        twins = Gtk.Box()
        twin = Gtk.Label(label='GLITCH')
        twins.append(Gtk.Label(label='GLITCH'))
        twins.append(twin)
        a11y.hide(twin)
        self.assertEqual(a11y.problems(twins), [])

    def test_access_menu(self):
        shell = types.SimpleNamespace(config={'panel_position': 'bottom'},
                                      panel_height=lambda: 40)
        menu = accessmenu.AccessMenu(shell)
        pump()
        self.assertEqual(a11y.problems(menu), [])
        menu.destroy()

    def test_osd_names_its_bar(self):
        window = osd.Osd()
        window.show_level('volume', 0.6)
        pump()
        self.assertEqual(a11y.accessible_name(window.bar), 'VOLUME 60 %')
        window.show_level('volume', 0.0, muted=True)
        self.assertIn('MUTED', a11y.accessible_name(window.bar))
        self.assertEqual(a11y.problems(window), [])
        window.destroy()

    def test_notification_card(self):
        server = types.SimpleNamespace(close=lambda i: None, invoke=lambda i, k: None)
        n = Notification(1, 'Files', '', 'Copy done', 'All <b>files</b> copied',
                         [('open', 'Open')], {}, 5000)
        card = notifyui.card(n, server, lambda i: None)
        pump()
        self.assertEqual(a11y.problems(card), [])
        close = find(card, Gtk.Button, 'x')
        self.assertEqual(a11y.accessible_name(close), 'Close notification')

    def test_task_button_and_clock(self):
        fake = types.SimpleNamespace(_primary=None, _menu=None, _drop=None, _drag_begin=None,
                                     _drag_end=None, get_display=lambda: None)
        wins = [{'id': 1, 'title': 'A window', 'active': True, 'attention': False}]
        button = panel.TaskList._button(fake, None, 'k.desktop', wins)
        self.assertTrue(a11y.accessible_name(button))
        self.assertEqual(a11y.problems(button), [])


@unittest.skipUnless(HAVE_DISPLAY, 'needs a display')
class Settings(unittest.TestCase):
    def test_text_size_changes_the_css(self):
        self.assertNotEqual(theme.build(a11y.Settings(1.0, False, True)),
                            theme.build(a11y.Settings(1.5, False, True)))

    def test_live_follows_the_file_and_turns_animations_off(self):
        with tempfile.TemporaryDirectory() as d:
            env = {'XDG_CONFIG_HOME': d}
            live = a11y.Live(theme.build, environ=env)
            self.assertTrue(live.animations)
            changed = []
            live._on_change = lambda new, old: changed.append(new)
            with open(a11y.appearance_path(env), 'w') as f:
                json.dump({'animations': False, 'text_scale': 1.5}, f)
            for _ in range(300):
                pump()
                if changed:
                    break
                GLib.usleep(10000)
            self.assertTrue(changed, 'the file monitor did not fire')
            self.assertFalse(live.animations)
            self.assertEqual(live.settings.scale, 1.5)
            self.assertFalse(Gtk.Settings.get_default().get_property('gtk-enable-animations'))


if __name__ == '__main__':
    unittest.main()
