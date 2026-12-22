#!/usr/bin/env python3
"""Checks a running Spark session (headless Spark compositor + spark-shell) from the outside,
over D-Bus.

Run it by tests/headless.sh, which starts the session first. It: waits for the shell, checks the
panels and wallpapers (one per output), registers a fake StatusNotifierItem and checks the tray
took it, sends notifications (plain, replacing, critical), opens a real window and checks the
task list data, opens the launcher, and has the shell render its windows to PNGs. Last, it
switches to Light with glitch off (the user file, then one second), screenshots the panel, a
notification, the launcher and the lock screen again, and checks the panel's background pixel is
the Light palette's BG (a surface that kept the old theme fails).

    session_check.py --outputs 3 --screenshot out-dir
Exit status 0 when every check passed."""

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

import gi

gi.require_version('GdkPixbuf', '2.0')
from gi.repository import Gio, GdkPixbuf, GLib  # noqa: E402

SHELL = 'dev.wolklaw.SparkShell'
HERE = os.path.dirname(os.path.abspath(__file__))
SHELL_PY = os.path.join(HERE, '..', 'spark_shell.py')
results = []


def check(name, ok, detail=''):
    results.append(ok)
    print('%s  %s%s' % ('PASS' if ok else 'FAIL', name, ('  (%s)' % detail) if detail and not ok
                        else ''), flush=True)
    return ok


def pump(seconds):
    end = time.time() + seconds
    ctx = GLib.MainContext.default()
    while time.time() < end:
        ctx.iteration(False)
        time.sleep(0.01)


def wait_for(predicate, timeout=30.0):
    end = time.time() + timeout
    ctx = GLib.MainContext.default()
    while time.time() < end:
        ctx.iteration(False)
        try:
            value = predicate()
        except GLib.Error:
            value = None
        if value:
            return value
        time.sleep(0.05)
    return None


# -- fake StatusNotifierItem ---------------------------------------------------------------
ITEM_XML = """<node><interface name="org.kde.StatusNotifierItem">
<property name="Category" type="s" access="read"/><property name="Id" type="s" access="read"/>
<property name="Title" type="s" access="read"/><property name="Status" type="s" access="read"/>
<property name="IconName" type="s" access="read"/><property name="Menu" type="o" access="read"/>
<property name="ItemIsMenu" type="b" access="read"/>
<method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
</interface></node>"""
MENU_XML = """<node><interface name="com.canonical.dbusmenu">
<property name="Version" type="u" access="read"/><property name="Status" type="s" access="read"/>
<method name="GetLayout"><arg type="i" direction="in"/><arg type="i" direction="in"/>
<arg type="as" direction="in"/><arg type="u" direction="out"/>
<arg type="(ia{sv}av)" direction="out"/></method>
<method name="Event"><arg type="i" direction="in"/><arg type="s" direction="in"/>
<arg type="v" direction="in"/><arg type="u" direction="in"/></method>
<method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
</interface></node>"""


def s(text):
    return GLib.Variant('s', text)


class FakeItem:
    def __init__(self, conn, name, item_id):
        self.conn = conn
        self.name = name
        self.id = item_id
        self.calls = []
        item_info = Gio.DBusNodeInfo.new_for_xml(ITEM_XML).interfaces[0]
        menu_info = Gio.DBusNodeInfo.new_for_xml(MENU_XML).interfaces[0]
        conn.register_object('/StatusNotifierItem', item_info, self._item_call, self._item_get,
                             None)
        conn.register_object('/MenuBar', menu_info, self._menu_call, self._menu_get, None)

    def _item_get(self, conn, sender, path, iface, prop):
        values = {'Category': ('s', 'ApplicationStatus'), 'Id': ('s', self.id),
                  'Title': ('s', 'Fake tray item'), 'Status': ('s', 'Active'),
                  'IconName': ('s', 'dialog-information'), 'Menu': ('o', '/MenuBar'),
                  'ItemIsMenu': ('b', False)}
        sig, value = values[prop]
        return GLib.Variant(sig, value)

    def _menu_get(self, conn, sender, path, iface, prop):
        return GLib.Variant('u', 3) if prop == 'Version' else GLib.Variant('s', 'normal')

    def _item_call(self, conn, sender, path, iface, method, params, invocation):
        self.calls.append(method)
        invocation.return_value(None)

    def _menu_call(self, conn, sender, path, iface, method, params, invocation):
        if method == 'GetLayout':
            def entry(ident, props, kids=()):
                return GLib.Variant('(ia{sv}av)', (ident, props, list(kids)))
            sub = entry(3, {'label': s('Sub entry')})
            layout = (0, {'children-display': s('submenu')}, [
                entry(1, {'label': s('_First')}),
                entry(2, {'type': s('separator')}),
                entry(4, {'label': s('More'), 'children-display': s('submenu')}, [sub]),
            ])
            invocation.return_value(GLib.Variant('(u(ia{sv}av))', (1, layout)))
        elif method == 'AboutToShow':
            invocation.return_value(GLib.Variant('(b)', (False,)))
        else:
            self.calls.append('menu-' + method)
            invocation.return_value(None)


def shell_state(conn):
    reply = conn.call_sync(SHELL, '/Shell', SHELL, 'State', None, None,
                           Gio.DBusCallFlags.NONE, 5000, None)
    return json.loads(reply.unpack()[0])


def screenshot(conn, directory):
    """The shell renders each of its windows to a PNG."""
    try:
        reply = conn.call_sync(SHELL, '/Shell', SHELL, 'Screenshot',
                               GLib.Variant('(s)', (directory,)), None,
                               Gio.DBusCallFlags.NONE, 30000, None)
    except GLib.Error as e:
        return False, str(e)
    files = json.loads(reply.unpack()[0])
    return bool(files), ', '.join(os.path.basename(f) for f in files)


def load_palettes():
    """The palette source (files/spark-common/palettes.py), else the copy vendored into the shell."""
    for path in (os.path.join(HERE, '..', '..', 'spark-common', 'palettes.py'),
                 os.path.join(HERE, '..', 'sparkshell', 'palettes.py')):
        if os.path.isfile(path):
            spec = importlib.util.spec_from_file_location('spark_palettes', path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise FileNotFoundError('palettes.py not found next to the shell or in spark-common')


_PNG_CACHE = {}


def read_png(path):
    """(width, height, bytes per pixel, rows) of an 8-bit RGB or RGBA PNG, read with zlib alone.
    The CI image's gdk-pixbuf loader (glycin) exits early inside the container (50: 51108988749),
    so the test does not depend on it."""
    if path in _PNG_CACHE:
        return _PNG_CACHE[path]
    import struct
    import zlib
    with open(path, 'rb') as f:
        raw = f.read()
    if raw[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('not a PNG: ' + path)
    pos, idat, width = 8, b'', 0
    while pos < len(raw):
        n, kind = struct.unpack('>I4s', raw[pos:pos + 8])
        body = raw[pos + 8:pos + 8 + n]
        if kind == b'IHDR':
            width, height, depth, ctype, _c, _f, interlace = struct.unpack('>IIBBBBB', body)
            if depth != 8 or ctype not in (2, 6) or interlace:
                raise ValueError('unsupported PNG: ' + path)
            bpp = 3 if ctype == 2 else 4
        elif kind == b'IDAT':
            idat += body
        pos += 12 + n
    data = zlib.decompress(idat)
    stride, rows, prev = width * bpp, [], bytearray(width * bpp)
    for y in range(height):
        ft = data[y * (stride + 1)]
        line = bytearray(data[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if ft == 1:
                line[i] = (line[i] + a) & 255
            elif ft == 2:
                line[i] = (line[i] + b) & 255
            elif ft == 3:
                line[i] = (line[i] + ((a + b) >> 1)) & 255
            elif ft == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 255
        rows.append(line)
        prev = line
    _PNG_CACHE[path] = (width, height, bpp, rows)
    return _PNG_CACHE[path]


def rgba_at(path, x, y):
    """(r, g, b, a) of one pixel of a PNG."""
    _w, _h, bpp, rows = read_png(path)
    px = rows[y][x * bpp:(x + 1) * bpp]
    return (px[0], px[1], px[2], px[3] if bpp == 4 else 255)


def hex_rgba(colour):
    h = colour.lstrip('#')
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (255,)


def set_look(theme, glitch):
    """Write the user's look file the way the Settings app does (through a temp file, so the shell
    never reads half of it)."""
    base = os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser('~/.config')
    path = os.path.join(base, 'spark', 'appearance.json')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump({'theme': theme, 'glitch': glitch}, f)
    os.replace(tmp, path)


def look_check(conn, args, env, out):
    """Light and Calm, switched live; the same surfaces screenshotted again."""
    light = load_palettes().LIGHT
    set_look('light', False)
    pump(1.0)
    # a notification on screen, the panel and the wallpaper in the same picture
    conn.call_sync('org.freedesktop.Notifications', '/org/freedesktop/Notifications',
                   'org.freedesktop.Notifications', 'Notify',
                   GLib.Variant('(susssasa{sv}i)', ('spark-check', 0, 'dialog-information',
                                                    'Light and Calm', 'Switched live.', [], {},
                                                    -1)),
                   None, Gio.DBusCallFlags.NONE, 3000, None)
    pump(0.5)
    ok, detail = screenshot(conn, out)
    check('light: screenshots of panel, wallpaper and a notification', ok, detail)

    panels = sorted(f for f in os.listdir(out) if f.startswith('panel-') and f.endswith('.png'))
    check('light: a panel screenshot exists', bool(panels), str(os.listdir(out)))
    want = hex_rgba(light['BG'])
    for name in panels:
        path = os.path.join(out, name)
        width = read_png(path)[0]
        seen = [rgba_at(path, x, 1) for x in (0, width // 4, width // 2, 3 * width // 4, width - 1)]
        check('light: %s background is the Light BG %s (no dark left)' % (name, light['BG']),
              all(p == want for p in seen), str(seen[0]) + ' want ' + str(want))

    conn.call_sync(SHELL, '/Shell', SHELL, 'ToggleLauncher', None, None,
                   Gio.DBusCallFlags.NONE, 3000, None)
    opened = wait_for(lambda: shell_state(conn)['launcher_open'], 10)
    check('light: launcher opens', bool(opened))
    pump(1.0)
    ok, detail = screenshot(conn, out)
    check('light: screenshot with the launcher open', ok, detail)
    conn.call_sync(SHELL, '/Shell', SHELL, 'ToggleLauncher', None, None,
                   Gio.DBusCallFlags.NONE, 3000, None)
    pump(0.5)

    # the lock screen is its own process (spark-shell --lock), so the shell can't render it:
    # grim takes the output, as the compositor's own test does
    lock = subprocess.Popen([sys.executable, SHELL_PY, '--lock'], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        pump(3.0)
        path = os.path.join(out, 'lock.png')
        grim = subprocess.run(['grim', '-o', 'HEADLESS-1', path], env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=30)
        check('light: lock screen screenshot', grim.returncode == 0 and os.path.isfile(path),
              grim.stderr.decode(errors='replace').strip() or 'grim failed')
        if grim.returncode == 0 and os.path.isfile(path):
            check('light: lock screen background is the Light BG',
                  rgba_at(path, 1, 1) == want, str(rgba_at(path, 1, 1)) + ' want ' + str(want))
        check('light: lock screen process still running', lock.poll() is None)
    finally:
        lock.terminate()
        try:
            lock.wait(5)
        except subprocess.TimeoutExpired:
            lock.kill()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--outputs', type=int, default=1)
    parser.add_argument('--screenshot', default='', help='directory for the PNGs')
    parser.add_argument('--wayland-display', default='wayland-spark')
    args = parser.parse_args()
    conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)

    up = wait_for(lambda: conn.call_sync(
        'org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus', 'NameHasOwner',
        GLib.Variant('(s)', (SHELL,)), None, Gio.DBusCallFlags.NONE, 2000,
        None).unpack()[0], 60)
    if not check('shell is on the bus', bool(up)):
        return 1

    def has_name(name):
        return conn.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus',
                              'org.freedesktop.DBus', 'NameHasOwner', GLib.Variant('(s)', (name,)),
                              None, Gio.DBusCallFlags.NONE, 2000, None).unpack()[0]
    for name in ('org.freedesktop.Notifications', 'org.kde.StatusNotifierWatcher'):
        check('owns ' + name, bool(wait_for(lambda n=name: has_name(n), 20)))

    state = wait_for(lambda: (lambda st: st if len(st['panels']) >= args.outputs else None)(
        shell_state(conn)), 30) or shell_state(conn)
    check('layer-shell is available', state['layer_shell'])
    check('one panel per output (%d)' % args.outputs, len(state['panels']) == args.outputs,
          str(state['panels']))
    check('one wallpaper per output', state['wallpapers'] == args.outputs, str(state['wallpapers']))
    check('window tracker (spark-wl-windows) is running', bool(wait_for(
        lambda: shell_state(conn)['tracker_loaded'], 20)))

    # tray: a fake item, as Steam or Discord would register one
    item_name = 'org.kde.StatusNotifierItem-%d-1' % os.getpid()
    fake = FakeItem(conn, item_name, 'spark-fake-item')
    Gio.bus_own_name_on_connection(conn, item_name, Gio.BusNameOwnerFlags.NONE, None, None)
    pump(0.3)
    conn.call_sync('org.kde.StatusNotifierWatcher', '/StatusNotifierWatcher',
                   'org.kde.StatusNotifierWatcher', 'RegisterStatusNotifierItem',
                   GLib.Variant('(s)', (item_name,)), None, Gio.DBusCallFlags.NONE, 3000, None)
    check('tray shows the fake item', bool(wait_for(
        lambda: 'spark-fake-item' in shell_state(conn)['tray'], 15)),
        str(shell_state(conn)['tray']))

    # notifications
    def notify(replaces, summary, hints, actions=()):
        reply = conn.call_sync(
            'org.freedesktop.Notifications', '/org/freedesktop/Notifications',
            'org.freedesktop.Notifications', 'Notify',
            GLib.Variant('(susssasa{sv}i)', ('spark-check', replaces, 'dialog-information',
                                             summary, 'Body of <b>%s</b>' % summary,
                                             list(actions), hints, -1)),
            None, Gio.DBusCallFlags.NONE, 3000, None)
        return reply.unpack()[0]
    first = notify(0, 'First', {}, ['default', 'Open', 'reply', 'Reply'])
    check('Notify returns an id', first > 0)
    again = notify(first, 'First, replaced', {})
    check('replace-id keeps the id', again == first, '%s vs %s' % (again, first))
    crit = notify(0, 'Critical', {'urgency': GLib.Variant('y', 2)})
    check('a second notification gets a new id', crit != first)
    pump(0.5)
    st = shell_state(conn)
    check('two notifications on screen', st['notifications']['active'] == 2, str(st))
    check('history has both', st['notifications']['history'] == 2, str(st))
    caps = conn.call_sync('org.freedesktop.Notifications', '/org/freedesktop/Notifications',
                          'org.freedesktop.Notifications', 'GetCapabilities', None, None,
                          Gio.DBusCallFlags.NONE, 2000, None).unpack()[0]
    check('capabilities include actions and body', 'actions' in caps and 'body' in caps)

    # a real window: the task list data comes from the compositor (wlr-foreign-toplevel)
    env = dict(os.environ, WAYLAND_DISPLAY=args.wayland_display, GDK_BACKEND='wayland',
               GSK_RENDERER='cairo')
    window = subprocess.Popen(
        [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'test_window.py')],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        found = wait_for(lambda: [w for w in shell_state(conn)['windows']
                                  if w['title'] == 'Spark test window'], 20)
        check('task list sees a real window', bool(found), str(shell_state(conn)['windows']))
        if found:
            check('window carries its app id', found[0]['app'] == 'dev.wolklaw.SparkTestWindow',
                  str(found[0]))
        pump(1.0)
        conn.call_sync(SHELL, '/Shell', SHELL, 'Key', GLib.Variant('(s)', ('osd-test',)), None,
                       Gio.DBusCallFlags.NONE, 3000, None)
        pump(1.0)
        if args.screenshot:
            ok, detail = screenshot(conn, os.path.join(args.screenshot, 'desktop'))
            check('screenshots of panels, wallpaper, notifications and OSD', ok, detail)
        conn.call_sync(SHELL, '/Shell', SHELL, 'ToggleLauncher', None, None,
                       Gio.DBusCallFlags.NONE, 3000, None)
        check('launcher opens', bool(wait_for(lambda: shell_state(conn)['launcher_open'], 10)))
        pump(1.0)
        if args.screenshot:
            ok, detail = screenshot(conn, os.path.join(args.screenshot, 'launcher-open'))
            check('screenshot with the launcher open', ok, detail)
        conn.call_sync(SHELL, '/Shell', SHELL, 'ToggleLauncher', None, None,
                       Gio.DBusCallFlags.NONE, 3000, None)
    finally:
        window.terminate()
        try:
            window.wait(5)
        except subprocess.TimeoutExpired:
            window.kill()
    pump(0.5)
    check('window gone from the task list after it closes', not [
        w for w in shell_state(conn)['windows'] if w['title'] == 'Spark test window'])

    # Light and Calm, switched while the shell runs (the user file, then one second)
    own_dir = not args.screenshot
    out = os.path.join(args.screenshot or tempfile.mkdtemp(prefix='look-'), 'light-calm')
    os.makedirs(out, exist_ok=True)
    env = dict(os.environ, WAYLAND_DISPLAY=args.wayland_display, GDK_BACKEND='wayland',
               GSK_RENDERER='cairo')
    try:
        look_check(conn, args, env, out)
    finally:
        if own_dir:
            shutil.rmtree(os.path.dirname(out), ignore_errors=True)
    print('%d of %d checks passed' % (sum(results), len(results)))
    return 0 if all(results) else 1


if __name__ == '__main__':
    sys.exit(main())
