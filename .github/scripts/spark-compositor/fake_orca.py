#!/usr/bin/env python3
"""A stand-in for Orca's side of org.freedesktop.a11y.KeyboardMonitor, for the compositor test.

usage: fake_orca.py OUTFILE watch | grabkey KEYSYM | grabmod KEYSYM | grabkeyboard

It appends "ready" to OUTFILE once the call went through, then one line per KeyEvent:
"press|release KEYSYM STATE KEYCODE" (keysym in hex).
"""
import sys
from gi.repository import Gio, GLib

NAME, PATH, IFACE = "org.freedesktop.a11y.Manager", "/org/freedesktop/a11y/Manager", "org.freedesktop.a11y.KeyboardMonitor"
out = open(sys.argv[1], "a", buffering=1)
mode = sys.argv[2]
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)


def on_key(conn, sender, path, iface, name, params, *rest):
    released, state, sym, _uni, code = params.unpack()
    out.write(f"{'release' if released else 'press'} {sym:#x} {state} {code}\n")


bus.signal_subscribe(NAME, IFACE, "KeyEvent", PATH, None, Gio.DBusSignalFlags.NONE, on_key)


def call(method, args=None):
    bus.call_sync(NAME, PATH, IFACE, method, args, None, Gio.DBusCallFlags.NONE, 5000, None)


if mode == "watch":
    call("WatchKeyboard")
elif mode == "grabkey":
    call("SetKeyGrabs", GLib.Variant("(aua(uu))", ([], [(int(sys.argv[3], 0), 0)])))
elif mode == "grabmod":
    call("SetKeyGrabs", GLib.Variant("(aua(uu))", ([int(sys.argv[3], 0)], [])))
elif mode == "grabkeyboard":
    call("GrabKeyboard")
else:
    sys.exit("unknown mode")
out.write("ready\n")
GLib.MainLoop().run()
