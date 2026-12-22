"""The look, in GTK 3 CSS: the shared palette (palettes.pick), mono type, sharp 3px corners,
UPPERCASE micro-labels, and the magenta and cyan channels slipping out of register as the only
decoration (headings, the selected machine, an error, a button hover). Glitch() plays the slip on
a widget for a moment, and does nothing when the desktop asks for no animation.

The switches come from the two appearance files: the system default (/etc/spark/appearance.json)
and the user's own, which wins. install() watches both folders and reloads the CSS and the GTK
dark preference when either changes; with glitch off no slip colour is written."""

import json
import os
import random
from typing import Callable, Optional

from gi.repository import Gdk, Gio, GLib, Gtk

from . import palettes

SYSTEM_PATH = '/etc/spark/appearance.json'
DEFAULT_LOOK = {'theme': 'dark', 'glitch': True, 'high_contrast': False}
NAME = 'spark-boxes'


def _paths(environ=None):
    """(system file, user file), as the other Spark apps find them."""
    env = os.environ if environ is None else environ
    base = env.get('XDG_CONFIG_HOME') or os.path.join(os.path.expanduser('~'), '.config')
    return (env.get('SPARK_APPEARANCE_SYSTEM') or SYSTEM_PATH,
            os.path.join(base, 'spark', 'appearance.json'))


def _read(path: str) -> Optional[dict]:
    """The decoded object in `path`; {} when there is no file; None when it cannot be parsed."""
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else {}


def _overlay(base: dict, data: dict) -> dict:
    out = dict(base)
    if data.get('theme') in ('dark', 'light'):
        out['theme'] = data['theme']
    if isinstance(data.get('glitch'), bool):
        out['glitch'] = data['glitch']
    if isinstance(data.get('high_contrast'), bool):
        out['high_contrast'] = data['high_contrast']
    return out


def read_look(environ=None) -> Optional[dict]:
    """The theme, glitch and high-contrast switches: the system default, then the user's file.
    None when an existing file cannot be parsed (it may be mid-write): keep the last look."""
    system, user = _paths(environ)
    sys_data, user_data = _read(system), _read(user)
    if sys_data is None or user_data is None:
        return None
    return _overlay(_overlay(DEFAULT_LOOK, sys_data), user_data)


def chrome(look: dict) -> dict:
    """The colours the window uses, from the shared palette for these switches."""
    P = palettes.pick(look.get('theme', 'dark'), bool(look.get('high_contrast')),
                      bool(look.get('glitch', True)))
    return {
        'bg': P['BG'], 'panel': P['PANEL'], 'panel2': P['PANEL2'], 'hover': P['HOVER'],
        'line': P['LINE'], 'line2': P['LINE2'], 'text': P['TEXT'], 'muted': P['MUTED'],
        'dim': P['DIM'], 'accent': P['ACCENT'], 'on_accent': P['ON_ACCENT'], 'pink': P['PINK'],
        'ch_a': P['CH_A'], 'ch_b': P['CH_B'], 'gold': P['GOLD'],
    }


def build(look: Optional[dict] = None) -> str:
    """The window CSS for one set of switches. The channel slip is written only while glitch is
    on, so with glitch off no slip colour is in the CSS."""
    look = DEFAULT_LOOK if look is None else {**DEFAULT_LOOK, **look}
    C = chrome(look)
    on = C['ch_a'] != 'transparent'
    SPLIT = f"2px 0 0 {C['ch_a']}, -2px 0 0 {C['ch_b']}" if on else 'none'

    def slip(prop: str, decl: str) -> str:
        """The channel-slip shadow, or nothing when glitch is off."""
        return f"{prop}: {decl};" if on else ''

    return f"""
window.{NAME}, .{NAME} {{
  background: {C['bg']}; color: {C['text']}; font-family: monospace;
}}
.{NAME} label {{ color: {C['text']}; }}
.{NAME} label.micro {{ font-size: 8pt; font-weight: 700; letter-spacing: 1px; color: {C['muted']}; }}
.{NAME} label.heading {{
  font-size: 10pt; font-weight: 700; letter-spacing: 2px; color: {C['accent']};
  {slip('text-shadow', f"1px 0 0 {C['ch_a']}, -1px 0 0 {C['ch_b']}")}
}}
.{NAME} label.big {{ font-size: 15pt; font-weight: 700; letter-spacing: 1px; }}
.{NAME} label.status {{ font-size: 9pt; color: {C['muted']}; }}
.{NAME} label.status.ok {{ color: {C['accent']}; }}
.{NAME} label.status.warn {{ color: {C['pink']}; }}
.{NAME} label.meta {{ font-size: 8pt; color: {C['dim']}; font-weight: 700; letter-spacing: 1px; }}
.{NAME} label.body {{ font-size: 10pt; color: {C['muted']}; }}
.{NAME} label.title {{ font-size: 10pt; font-weight: 700; }}
.{NAME} label.state {{ font-size: 8pt; font-weight: 700; letter-spacing: 1px; color: {C['muted']}; }}
.{NAME} label.state.running {{ color: {C['accent']}; }}
.{NAME} label.state.paused {{ color: {C['gold']}; }}
.{NAME} label.glyph {{
  font-size: 9pt; font-weight: 700; color: {C['accent']}; background: {C['panel2']};
  border: 1px solid {C['line2']}; border-radius: 3px; padding: 4px 0; min-width: 42px;
}}
.{NAME} .side {{ border-right: 1px solid {C['line']}; background: {C['panel']}; }}
.{NAME} .footer {{ border-top: 1px solid {C['line']}; }}
.{NAME} list, .{NAME} list.rows {{ background: transparent; }}
.{NAME} list.rows > row {{
  background: {C['panel']}; border: 1px solid {C['line']}; border-radius: 3px;
  margin: 0 0 3px 0; padding: 0;
}}
.{NAME} list.rows > row:hover {{ background: {C['hover']}; border-color: {C['line2']}; }}
.{NAME} list.rows > row:selected {{
  background: {C['panel2']}; border-color: {C['accent']}; box-shadow: {SPLIT};
}}
.{NAME} entry {{
  background: {C['panel']}; color: {C['text']}; caret-color: {C['accent']};
  border: 1px solid {C['line2']}; border-radius: 3px; box-shadow: none; min-height: 28px;
}}
.{NAME} entry:focus {{ border-color: {C['accent']}; box-shadow: {SPLIT}; }}
.{NAME} button.step {{ min-width: 28px; padding: 2px 6px; border-radius: 0; }}
.{NAME} button {{
  min-height: 24px; padding: 2px 10px; border-radius: 3px; box-shadow: none;
  border: 1px solid {C['line2']}; background: transparent; color: {C['text']};
  font-size: 8pt; font-weight: 700; letter-spacing: 1px; text-shadow: none;
}}
.{NAME} button:hover {{ box-shadow: {SPLIT}; border-color: {C['accent']}; background: transparent; }}
.{NAME} button:disabled {{ color: {C['dim']}; border-color: {C['line']}; box-shadow: none; }}
.{NAME} button.primary {{ background: {C['accent']}; color: {C['on_accent']}; border-color: {C['accent']}; }}
.{NAME} button.primary label {{ color: {C['on_accent']}; }}
.{NAME} button.primary:disabled {{ background: {C['panel2']}; color: {C['dim']}; border-color: {C['line']}; }}
.{NAME} button.primary:disabled label {{ color: {C['dim']}; }}
.{NAME} button.danger {{ color: {C['pink']}; border-color: {C['pink']}; }}
.{NAME} button.danger label {{ color: {C['pink']}; }}
.{NAME} button.danger:disabled label {{ color: {C['dim']}; }}
.{NAME} button.choice:checked {{ border-color: {C['accent']}; color: {C['accent']}; box-shadow: {SPLIT}; }}
.{NAME} button.choice:checked label {{ color: {C['accent']}; }}
.{NAME} notebook {{ background: transparent; }}
.{NAME} notebook > header {{ background: transparent; border-bottom: 1px solid {C['line']}; }}
.{NAME} notebook > header > tabs > tab {{
  background: transparent; border: none; padding: 4px 14px; min-height: 22px;
}}
.{NAME} notebook > header > tabs > tab:checked {{ border-bottom: 2px solid {C['accent']}; }}
.{NAME} notebook > header > tabs > tab label {{
  font-size: 8pt; font-weight: 700; letter-spacing: 1px; color: {C['muted']};
}}
.{NAME} notebook > header > tabs > tab:checked label {{ color: {C['accent']}; }}
.{NAME} scrolledwindow {{ border: none; }}
.{NAME} scrollbar {{ background: transparent; border: none; }}
.{NAME} scrollbar slider {{ background: {C['line2']}; border-radius: 3px; min-width: 6px; border: none; }}
.{NAME} progressbar trough {{ background: {C['panel2']}; border: 1px solid {C['line']}; border-radius: 3px; min-height: 6px; }}
.{NAME} progressbar progress {{ background: {C['accent']}; border-radius: 3px; min-height: 6px; }}
.{NAME} .dropzone {{
  border: 1px dashed {C['line2']}; border-radius: 3px; background: {C['panel']}; padding: 12px;
}}
.{NAME} .dropzone.hot {{ border-color: {C['accent']}; box-shadow: {SPLIT}; }}
.{NAME} combobox button {{ min-height: 24px; }}
.{NAME} checkbutton, .{NAME} radiobutton {{ color: {C['text']}; }}
.{NAME} .consolebar {{ background: {C['panel']}; border-bottom: 1px solid {C['line']}; padding: 4px 8px; }}

.burst {{
  {slip('box-shadow', f"4px 0 0 {C['ch_a']}, -4px 0 0 {C['ch_b']}")}
  {slip('text-shadow', f"3px 0 0 {C['ch_a']}, -3px 0 0 {C['ch_b']}")}
}}
.burst-2 {{
  {slip('box-shadow', f"-3px 0 0 {C['ch_a']}, 3px 0 0 {C['ch_b']}")}
  {slip('text-shadow', f"-2px 0 0 {C['ch_a']}, 2px 0 0 {C['ch_b']}")}
}}
"""


CSS = build()

_provider = None
_monitors = []
_look: Optional[dict] = None
_on_change: Optional[Callable[[dict], None]] = None


def current() -> dict:
    """The switches in use now (the watcher's copy once installed)."""
    return dict(_look) if _look is not None else dict(read_look() or DEFAULT_LOOK)


def _apply() -> None:
    """Reads the switches; when they changed, reloads the CSS and the GTK dark preference."""
    global _look
    look = read_look()
    if look is None or look == _look:
        return
    prev, _look = _look, look
    _provider.load_from_data(build(look).encode())
    settings = Gtk.Settings.get_default()
    if settings is not None:
        settings.set_property('gtk-application-prefer-dark-theme', look['theme'] != 'light')
    if prev is not None and _on_change is not None:
        _on_change(look)


def _changed(_monitor, file, other, _event, target: str) -> None:
    names = [f.get_basename() for f in (file, other) if f is not None]
    if target in names:
        GLib.idle_add(_reload_idle)


def _reload_idle() -> bool:
    _apply()
    return False


def _watch(path: str) -> None:
    """Watches the folder of one appearance file, so a file written in place or by rename is seen."""
    folder = os.path.dirname(path)
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        pass
    if not os.path.isdir(folder):
        return
    try:
        monitor = Gio.File.new_for_path(folder).monitor_directory(Gio.FileMonitorFlags.NONE, None)
    except GLib.Error:
        return
    monitor.connect('changed', _changed, os.path.basename(path))
    _monitors.append(monitor)


def install(on_change: Optional[Callable[[dict], None]] = None) -> None:
    """Installs the window CSS and keeps it live. on_change(look) runs after a switch."""
    global _provider, _on_change
    if _provider is not None:
        return
    screen = Gdk.Screen.get_default()
    if screen is None:
        return
    _on_change = on_change
    _provider = Gtk.CssProvider()
    Gtk.StyleContext.add_provider_for_screen(screen, _provider,
                                             Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    _apply()
    if _look is None:                     # the files could not be read yet: the default look
        _provider.load_from_data(CSS.encode())
    system, user = _paths()
    _watch(system)
    _watch(user)


def animations_on() -> bool:
    settings = Gtk.Settings.get_default()
    return bool(settings.get_property('gtk-enable-animations')) if settings else False


def add_class(widget: Gtk.Widget, *names: str) -> None:
    ctx = widget.get_style_context()
    for name in names:
        ctx.add_class(name)


def label(text: str, *classes: str, xalign: float = 0.0, wrap: bool = False) -> Gtk.Label:
    widget = Gtk.Label(label=text, xalign=xalign)
    widget.set_line_wrap(wrap)
    if wrap:
        widget.set_max_width_chars(60)
    add_class(widget, *classes)
    return widget


class Glitch:
    """The house fault on a widget: two quick jolts of the channel split, then calm. Off when
    the user turned it off or the desktop asks for no animation (reduced motion)."""

    def __init__(self, enabled: bool = True):
        self.enabled = enabled

    def now(self, *widgets: Gtk.Widget) -> None:
        if not self.enabled or not animations_on():
            return
        for widget in widgets:
            if widget is None or widget.get_style_context().has_class('burst'):
                continue
            widget.get_style_context().add_class('burst')
            GLib.timeout_add(90, self._second, widget)

    @staticmethod
    def _second(widget: Gtk.Widget) -> bool:
        ctx = widget.get_style_context()
        ctx.remove_class('burst')
        ctx.add_class('burst-2')
        GLib.timeout_add(70 + random.randint(0, 60), Glitch._clear, widget)
        return False

    @staticmethod
    def _clear(widget: Gtk.Widget) -> bool:
        widget.get_style_context().remove_class('burst-2')
        return False
