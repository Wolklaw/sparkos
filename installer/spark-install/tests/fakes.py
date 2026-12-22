"""Test doubles for the Spark Install backend.

FakeBus stands in for Gio.DBusConnection. Replies come from the spike's recorded fixtures or
from the test itself; task signals are emitted by the test with emit().
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG_ROOT = os.path.dirname(HERE)
if PKG_ROOT not in sys.path:
    sys.path.insert(0, PKG_ROOT)
# The shared modules (lang, a11y, palettes) live in files/spark-common/; build.sh vendors them for the ISO.
COMMON = os.path.join(os.path.dirname(os.path.dirname(PKG_ROOT)), 'files', 'spark-common')
if COMMON not in sys.path:
    sys.path.insert(0, COMMON)

from gi.repository import GLib  # noqa: E402

FIXTURES = os.path.join(HERE, "fixtures")
PROPS_IFACE = "org.freedesktop.DBus.Properties"
TASK_IFACE = "org.fedoraproject.Anaconda.Task"
VOID_METHODS = {"Start", "Finish", "ApplyPartitioning", "RemoveDevice", "ShrinkDevice",
                "SetPassphrase", "SetCompositorLayouts", "SetLocale", "Quit",
                "SetTimezoneWithPriority"}


def fixture(name):
    with open(os.path.join(FIXTURES, name + ".json"), encoding="utf-8") as f:
        return json.load(f)


def to_variant(value):
    """Build a GLib.Variant from plain Python values (GLib.Variant objects pass through)."""
    if isinstance(value, GLib.Variant):
        return value
    if isinstance(value, bool):
        return GLib.Variant("b", value)
    if isinstance(value, int):
        return GLib.Variant("x", value)
    if isinstance(value, str):
        return GLib.Variant("s", value)
    if isinstance(value, dict):
        return GLib.Variant("a{sv}", {k: to_variant(v) for k, v in value.items()})
    if isinstance(value, list):
        if all(isinstance(v, str) for v in value):
            return GLib.Variant("as", value)
        return GLib.Variant("av", [to_variant(v) for v in value])
    raise TypeError(f"no variant for {type(value)!r}")


def reply(value):
    """A method reply: a tuple holding one value, as Gio returns it."""
    return GLib.Variant("(v)", (to_variant(value),))


class FakeBus:
    def __init__(self):
        self.calls = []        # (bus, path, iface, method, params)
        self.answers = {}      # (path, method) -> GLib.Variant reply, or callable(params) -> reply
        self.errors = {}       # (path, method) or (path, property) -> message raised as GLib.Error
        self.props = {}        # (path, iface, prop) -> GLib.Variant (the property value)
        self.on_start = {}     # task path -> callable run after Start returns, on the main loop (emits signals)
        self.subs = {}         # id -> (bus, iface, path, callback)
        self.closed_callbacks = []
        self._next_id = 1

    def methods(self):
        return [c[3] for c in self.calls]

    def call_sync(self, bus_name, path, iface, method, params, reply_type, flags, timeout, cancellable):
        self.calls.append((bus_name, path, iface, method, params))
        if iface == PROPS_IFACE:
            return self._props(path, method, params)
        key = (path, method)
        if key in self.errors:
            raise GLib.Error(self.errors[key])
        if method == "Start" and path in self.on_start:
            # Real GDBus delivers task signals from the main loop, after the Start reply.
            GLib.idle_add(self._run_later, path)
        if key in self.answers:
            answer = self.answers[key]
            return answer(params) if callable(answer) else answer
        if method in VOID_METHODS:
            return GLib.Variant("()", ())
        raise AssertionError(f"no fake answer for {method} on {path}")

    def _run_later(self, path):
        self.on_start[path]()
        return False

    def _props(self, path, method, params):
        if method == "Get":
            iface, prop = params.unpack()
            if (path, prop) in self.errors:
                raise GLib.Error(self.errors[(path, prop)])
            key = (path, iface, prop)
            if key not in self.props:
                raise AssertionError(f"no fake property {prop} on {path}")
            return GLib.Variant("(v)", (self.props[key],))
        if method == "Set":
            iface, prop = params.get_child_value(0).get_string(), params.get_child_value(1).get_string()
            if (path, prop) in self.errors:
                raise GLib.Error(self.errors[(path, prop)])
            self.props[(path, iface, prop)] = params.get_child_value(2).get_variant()
            return GLib.Variant("()", ())
        raise AssertionError(f"unexpected Properties.{method}")

    def signal_subscribe(self, bus_name, iface, member, path, arg0, flags, callback):
        sub = self._next_id
        self._next_id += 1
        self.subs[sub] = (bus_name, iface, path, callback)
        return sub

    def signal_unsubscribe(self, sub):
        self.subs.pop(sub, None)

    def connect(self, name, callback):
        if name == "closed":
            self.closed_callbacks.append(callback)

    def emit(self, path, name, params=None):
        """Deliver a task signal from `path` to every subscriber."""
        if params is None:
            params = GLib.Variant("()", ())
        for bus, iface, sub_path, callback in list(self.subs.values()):
            if sub_path == path and iface == TASK_IFACE:
                callback(self, bus, path, iface, name, params)


def refused(name, args):
    """The backend's own argument check (server.CALLS) for a window call: the refusal sentence, or None."""
    import json
    from sparkinstall import server
    spec = server.CALLS.get(name)
    if spec is None:
        return "Unknown call."
    try:
        if len(args) != len(spec):
            raise ValueError
        for check, arg in zip(spec, json.loads(json.dumps(list(args)))):
            check(arg)
    except ValueError:
        return f"Bad argument for {name}."
    return None
