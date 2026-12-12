"""The accessibility menu: screen reader, text size, high contrast, reduced motion, cursor size.

It reaches every setting without a Tk app. It never writes a config file: each change runs the
`spark access` command (briefs/spark-accessibility.md, item 9) and the shell hears about it
through appearance.json like any other window (a11y.Live). The commands are in ARGV below, the one
place to change if the command's words change."""

import json

import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from . import a11y, layer  # noqa: E402
from .strings import tr  # noqa: E402

TEXT_STEPS = (1.0, 1.25, 1.5, 1.75, 2.0)
CURSOR_STEPS = (24, 32, 36, 48, 64, 96)

# setting -> argv builder: `spark access <setting> <value>`; on/off for the switches.
ARGV = {
    'screen-reader': lambda on: ['spark', 'access', 'screen-reader', 'on' if on else 'off'],
    'high-contrast': lambda on: ['spark', 'access', 'high-contrast', 'on' if on else 'off'],
    'reduced-motion': lambda on: ['spark', 'access', 'motion', 'reduced' if on else 'full'],
    'text-size': lambda value: ['spark', 'access', 'text-size', '%d' % round(value * 100)],
    'cursor-size': lambda value: ['spark', 'access', 'cursor-size', '%d' % value],
}


def step(steps, current, direction):
    """The next value in `steps` above (1) or below (-1) `current`; the end stays put."""
    ordered = sorted(steps)
    if direction > 0:
        return next((s for s in ordered if s > current + 1e-6), ordered[-1])
    return next((s for s in reversed(ordered) if s < current - 1e-6), ordered[0])


def cursor_size(environ=None) -> int:
    try:
        with open(a11y.appearance_path(environ), encoding='utf-8') as f:
            return int(json.load(f).get('cursor_size') or 24)
    except (OSError, ValueError, TypeError, AttributeError):
        return 24


def screen_reader_on() -> bool:
    """Whether Orca is switched on (the desktop setting `spark access screen-reader` flips)."""
    try:
        source = Gio.SettingsSchemaSource.get_default()
        if source is None or not source.lookup('org.gnome.desktop.a11y.applications', True):
            return False
        return Gio.Settings.new('org.gnome.desktop.a11y.applications').get_boolean(
            'screen-reader-enabled')
    except Exception:                                   # noqa: BLE001
        return False


def run(argv, done):
    """Run the command without blocking; done(ok) runs on the main loop."""
    try:
        proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_SILENCE |
                                  Gio.SubprocessFlags.STDERR_SILENCE)
    except GLib.Error:
        GLib.idle_add(lambda: (done(False), False)[1])
        return

    def finished(p, res):
        try:
            p.wait_finish(res)
            done(p.get_exit_status() == 0)
        except GLib.Error:
            done(False)
    proc.wait_async(None, finished)


class AccessMenu(Gtk.Window):
    def __init__(self, shell):
        super().__init__()
        self.shell = shell
        self.set_decorated(False)
        self.add_css_class('spark-transparent')
        edge = 'top' if shell.config.get('panel_position') == 'top' else 'bottom'
        layer.setup(self, 'overlay', (edge, 'right'), 'spark-access', keyboard='exclusive',
                    margins={edge: shell.panel_height() + 4, 'right': 6})
        self.set_default_size(380, -1)
        self._busy = False

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.add_css_class('spark-launcher')
        card.set_size_request(360, -1)
        for side in ('top', 'bottom', 'start', 'end'):
            getattr(card, 'set_margin_' + side)(14)
        self.set_child(card)

        head = Gtk.Box(spacing=6)
        title = Gtk.Label(label=tr('access_title'), xalign=0, hexpand=True)
        title.add_css_class('spark-label')
        head.append(title)
        close = Gtk.Button(label='x')
        close.add_css_class('spark-flat')
        a11y.name(close, tr('access_close'))
        close.connect('clicked', lambda *_: self.hide_menu())
        head.append(close)
        card.append(head)

        self.reader = self._switch(card, tr('access_reader'), 'screen-reader')
        note = Gtk.Label(label=tr('access_reader_note'), xalign=0, wrap=True)
        note.add_css_class('spark-dim')
        card.append(note)
        self.size_label = self._stepper(
            card, tr('access_text'), tr('access_smaller'), tr('access_larger'), 'text-size',
            TEXT_STEPS, lambda: a11y.load().scale, lambda v: '%d%%' % round(v * 100))
        self.contrast = self._switch(card, tr('access_contrast'), 'high-contrast')
        self.motion = self._switch(card, tr('access_motion'), 'reduced-motion')
        self.cursor_label = self._stepper(
            card, tr('access_cursor'), tr('access_cursor_smaller'), tr('access_cursor_larger'),
            'cursor-size', CURSOR_STEPS, cursor_size, lambda v: '%d' % v)
        self.failed = Gtk.Label(label='', xalign=0, wrap=True, visible=False)
        self.failed.add_css_class('spark-text')
        card.append(self.failed)

        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect('key-pressed', self._key)
        card.add_controller(keys)
        self.refresh()

    def _key(self, _controller, keyval, _code, _state):
        if keyval == Gdk.KEY_Escape:
            self.hide_menu()
            return True
        return False

    # building -----------------------------------------------------------------------------
    def _switch(self, card, text, setting):
        row = Gtk.Box(spacing=10)
        label = Gtk.Label(label=text, xalign=0, hexpand=True)
        label.add_css_class('spark-text')
        row.append(label)
        switch = Gtk.Switch(valign=Gtk.Align.CENTER)
        a11y.name(switch, text)
        switch.connect('state-set', self._toggled, setting)
        row.append(switch)
        card.append(row)
        return switch

    def _stepper(self, card, text, less, more, setting, steps, current, fmt):
        row = Gtk.Box(spacing=6)
        label = Gtk.Label(label=text, xalign=0, hexpand=True)
        label.add_css_class('spark-text')
        row.append(label)
        down = Gtk.Button(label='-')
        a11y.name(down, less)
        down.add_css_class('spark-btn')
        value = Gtk.Label(label='')
        value.set_width_chars(5)
        value.add_css_class('spark-text')
        a11y.name(value, text)
        up = Gtk.Button(label='+')
        a11y.name(up, more)
        up.add_css_class('spark-btn')
        for button, direction in ((down, -1), (up, 1)):
            button.connect('clicked', self._stepped, setting, steps, current, fmt, value,
                           direction)
        row.append(down)
        row.append(value)
        row.append(up)
        card.append(row)
        value.refresh = lambda: value.set_text(fmt(current()))
        return value

    # state --------------------------------------------------------------------------------
    def refresh(self):
        """Show what the files say now (also called when appearance.json changes)."""
        self._busy = True
        settings = a11y.load()
        self.reader.set_active(screen_reader_on())
        self.contrast.set_active(settings.high_contrast)
        self.motion.set_active(not settings.animations)
        self.size_label.refresh()
        self.cursor_label.refresh()
        self._busy = False

    def _result(self, ok):
        self.failed.set_visible(not ok)
        if not ok:
            self.failed.set_text(tr('access_failed'))
            self.refresh()

    def _toggled(self, _switch, state, setting):
        if not self._busy:
            run(ARGV[setting](state), self._result)
        return False

    def _stepped(self, _button, setting, steps, current, fmt, value, direction):
        new = step(steps, current(), direction)
        value.set_text(fmt(new))
        run(ARGV[setting](new), self._result)

    # showing ------------------------------------------------------------------------------
    def show_menu(self):
        self.refresh()
        self.failed.set_visible(False)
        self.present()
        self.reader.grab_focus()

    def hide_menu(self):
        self.set_visible(False)

    def toggle(self):
        if self.get_visible():
            self.hide_menu()
        else:
            self.show_menu()
