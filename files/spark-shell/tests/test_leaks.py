#!/usr/bin/env python3
"""Widgets the shell throws away are freed. A signal handler on a widget (or on a controller the
widget owns) that holds that widget, or a widget around it, is a reference cycle Python never
collects: the taskbar makes new buttons on every window change and a menu is built on every
open, so each one kept the shell growing (600 MB after a day). Needs a Wayland display:
tests/headless.sh runs it against its headless compositor; elsewhere it skips."""

import gc
import os
import sys
import types
import unittest
import weakref

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

HAVE_DISPLAY = bool(os.environ.get('WAYLAND_DISPLAY'))
if HAVE_DISPLAY:
    import gi
    gi.require_version('Gtk', '4.0')
    from gi.repository import Gtk  # noqa: E402
    Gtk.init()
    from sparkshell import dnd, panel, trayui  # noqa: E402


def freed(make, n=20):
    """How many of `n` widgets from make(parent) are still alive once taken out of the parent."""
    parent = Gtk.Box()
    refs = []
    for _ in range(n):
        w = make(parent)
        refs.append(weakref.ref(w))
    del w
    while (child := parent.get_first_child()) is not None:
        parent.remove(child)
    del child
    gc.collect()
    gc.collect()
    return sum(r() is not None for r in refs)


@unittest.skipUnless(HAVE_DISPLAY, 'needs a Wayland display (tests/headless.sh)')
class Freed(unittest.TestCase):
    def test_control(self):
        """The check itself: a handler that holds its own button does keep it."""
        def make(parent):
            b = Gtk.Button()
            g = Gtk.GestureClick()
            g.connect('released', lambda *_: b)
            b.add_controller(g)
            parent.append(b)
            return b
        self.assertEqual(freed(make), 20)

    def test_task_button(self):
        fake = types.SimpleNamespace(_primary=None, _menu=None, _drop=None,
                                     _drag_begin=None, _drag_end=None,
                                     get_display=lambda: None)
        wins = [{'id': 1, 'title': 'w', 'active': True, 'attention': False}]

        def make(parent):
            b = panel.TaskList._button(fake, None, 'k.desktop', wins)
            parent.append(b)
            return b
        self.assertEqual(freed(make), 0)

    def test_drop_target(self):
        def make(parent):
            b = Gtk.Button()
            dnd.attach_source(b, 'task', 'x')
            dnd.attach_target(b, 'task', lambda *_: True)
            parent.append(b)
            return b
        self.assertEqual(freed(make), 0)

    def test_menu_item(self):
        """The popover of a taskbar/clock menu and its rows."""
        def make(parent):
            anchor = Gtk.Button()
            parent.append(anchor)
            box = Gtk.Box()
            pop = panel._popover(anchor, box)
            box.append(panel._item('a', lambda: None, pop))
            pop.unparent()
            return pop
        self.assertEqual(freed(make), 0)

    def test_tray_menu(self):
        leaf = types.SimpleNamespace(visible=True, separator=False, has_submenu=False,
                                     children=[], label='leaf', enabled=True, toggle=None,
                                     icon_name='', id=2)
        sub = types.SimpleNamespace(visible=True, separator=False, has_submenu=True,
                                    children=[leaf], label='sub', enabled=True, toggle=None,
                                    icon_name='', id=1)
        root = types.SimpleNamespace(children=[sub, leaf])

        def make(parent):
            stack = trayui.build_menu(types.SimpleNamespace(event=lambda i: None), root)
            parent.append(stack)
            return stack
        self.assertEqual(freed(make), 0)


if __name__ == '__main__':
    unittest.main()
