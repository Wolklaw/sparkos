"""Accessibility and appearance settings for the GTK 4 Spark pieces: theme, glitch, text size,
high contrast, reduced motion.

The one copy lives in files/spark-common/; spark-common/vendor.sh copies it into each app's package
(git-ignored there). The settings are written in ~/.config/spark/appearance.json (overlaid on the
system default in /etc/spark/appearance.json):

    theme          "dark" (default) or "light"
    glitch         true (default) for channel slip; false removes it everywhere
    text_scale     1.0 is normal; 0.75 to 2.0
    high_contrast  true swaps the palette for high-contrast with solid borders and no channel slip
    animations     false is reduced motion (no glitch timers, no GTK animations)

The pure parts (reading the file, scaling CSS, contrast maths, the palettes) import nothing from
GTK, so the tests run anywhere. `Live` is the GTK part: it loads the CSS, re-reads the file when it
changes and calls back."""

import json
import os
import re
from typing import NamedTuple

try:
    from . import palettes
except ImportError:
    import palettes

MIN_SCALE, MAX_SCALE = 0.75, 2.0
SYSTEM_PATH = '/etc/spark/appearance.json'

NORMAL = palettes.DARK
HIGH = palettes.DARK_HC
SURFACES = palettes.SURFACES
TEXT_ON_SURFACE = palettes.TEXT_ON_SURFACE
BORDERS = palettes.BORDERS
FIXED_PAIRS = palettes.FIXED_PAIRS


class Settings(NamedTuple):
    scale: float = 1.0
    high_contrast: bool = False
    animations: bool = True
    theme: str = 'dark'
    glitch: bool = True


def appearance_path(environ=None) -> str:
    env = os.environ if environ is None else environ
    base = env.get('XDG_CONFIG_HOME') or os.path.join(os.path.expanduser('~'), '.config')
    return os.path.join(base, 'spark', 'appearance.json')


def system_path(environ=None) -> str:
    env = os.environ if environ is None else environ
    return env.get('SPARK_APPEARANCE_SYSTEM') or SYSTEM_PATH


def clamp_scale(value) -> float:
    try:
        scale = float(value)
    except (TypeError, ValueError):
        return 1.0
    if scale != scale:          # NaN
        return 1.0
    return round(min(MAX_SCALE, max(MIN_SCALE, scale)), 2)


def _parse_scale(value, fallback: float) -> float:
    if isinstance(value, bool):
        return fallback
    try:
        scale = float(value)
    except (TypeError, ValueError):
        return fallback
    if scale != scale:          # NaN
        return fallback
    return round(min(MAX_SCALE, max(MIN_SCALE, scale)), 2)


def parse(data, base: Settings = Settings()) -> Settings:
    """Settings from decoded JSON overlaid on `base`; anything missing or invalid keeps `base`."""
    if not isinstance(data, dict):
        return base
    scale = _parse_scale(data['text_scale'], base.scale) if 'text_scale' in data else base.scale
    hc = data.get('high_contrast')
    high_contrast = hc if isinstance(hc, bool) else base.high_contrast
    anim = data.get('animations')
    animations = anim if isinstance(anim, bool) else base.animations
    theme_raw = data.get('theme')
    theme = theme_raw if theme_raw in ('dark', 'light') else base.theme
    glitch_raw = data.get('glitch')
    glitch = glitch_raw if isinstance(glitch_raw, bool) else base.glitch
    return Settings(scale, high_contrast, animations, theme, glitch)


_BAD = object()


def _read_json(path: str):
    """Decoded JSON from `path`, `{}` if missing, or `_BAD` if unreadable or invalid JSON."""
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return _BAD


def load_system(path=None, environ=None) -> Settings:
    target = system_path(environ) if path is None else path
    data = _read_json(target)
    if data is _BAD:
        return Settings()
    return parse(data, Settings())


def load(environ=None) -> Settings:
    base = load_system(environ=environ)
    data = _read_json(appearance_path(environ))
    if data is _BAD:
        return base
    return parse(data, base)


def load_strict(environ=None):
    """Like load(), but returns None when an existing file cannot be parsed (e.g. mid-write)."""
    sys_data = _read_json(system_path(environ))
    if sys_data is _BAD:
        return None
    user_data = _read_json(appearance_path(environ))
    if user_data is _BAD:
        return None
    return parse(user_data, parse(sys_data, Settings()))


def palette(settings: Settings) -> dict:
    return palettes.pick(settings.theme, settings.high_contrast, settings.glitch)


_PT = re.compile(r'(\d+(?:\.\d+)?)pt')


def scale_css(css: str, scale: float) -> str:
    """The same CSS with every `Npt` size multiplied by the text scale (unchanged at 1.0)."""
    if abs(scale - 1.0) < 0.001:
        return css

    def one(match):
        size = round(float(match.group(1)) * scale, 1)
        return ('%g' % size) + 'pt'
    return _PT.sub(one, css)


def scale_px(px: int, scale: float) -> int:
    """A size in pixels that should grow with the text but never shrink below its base."""
    return int(round(px * max(1.0, scale)))


# --- contrast -------------------------------------------------------------------------------

def _channel(value: int) -> float:
    c = value / 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(color: str) -> float:
    h = color.lstrip('#')
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def audit(colors: dict, text_min: float, border_min: float = 3.0):
    """Every pair that matters in one palette as (name, ratio, minimum)."""
    rows = []
    for fg in TEXT_ON_SURFACE:
        for bg in SURFACES:
            rows.append(('%s on %s' % (fg, bg), contrast(colors[fg], colors[bg]), text_min))
    for fg, bg in FIXED_PAIRS:
        rows.append(('%s on %s' % (fg, bg), contrast(colors[fg], colors[bg]), text_min))
    for fg in BORDERS:
        for bg in SURFACES:
            rows.append(('border %s on %s' % (fg, bg), contrast(colors[fg], colors[bg]), border_min))
    return rows


def plain(text: str) -> str:
    """Notification markup (<b>, <i>, <a href>) as the plain words a screen reader should say."""
    import html
    return ' '.join(html.unescape(re.sub(r'<[^>]*>', '', text or '')).split())


def spoken(summary: str, body: str = '', app: str = '') -> str:
    """What is announced for a notification: 'App: Summary. Body' (parts that are empty are left out)."""
    head = plain(summary)
    if app and plain(app):
        head = '%s: %s' % (plain(app), head) if head else plain(app)
    body = plain(body)
    return '%s. %s' % (head.rstrip('.'), body) if head and body else (head or body)


# --- accessible names (GTK) ---------------------------------------------------------------------

def name(widget, label: str, description: str = '') -> None:
    """Give a widget the accessible name a screen reader says; optionally a description."""
    from gi.repository import Gtk
    props, values = [Gtk.AccessibleProperty.LABEL], [label]
    if description:
        props.append(Gtk.AccessibleProperty.DESCRIPTION)
        values.append(description)
    widget.update_property(props, values)
    setattr(widget, _NAME_KEY, label)       # GTK has no getter; the tests read the name from here


def hide(widget) -> None:
    """Take a decorative widget (a duplicate glitch layer, an icon next to its text) out of the
    accessibility tree."""
    from gi.repository import Gtk
    widget.update_state([Gtk.AccessibleState.HIDDEN], [True])
    setattr(widget, _HIDDEN_KEY, True)


_NAME_KEY, _HIDDEN_KEY = '_spark_a11y_name', '_spark_a11y_hidden'


def accessible_name(widget) -> str:
    """The name a screen reader would give a widget: the one set with name(), else the label of a
    button or label, else the text of the labels inside a button. '' when there is none. Used by
    the tests that walk a window."""
    from gi.repository import Gtk
    explicit = getattr(widget, _NAME_KEY, None)
    if explicit:
        return explicit
    if isinstance(widget, Gtk.Label):
        return widget.get_text()
    if isinstance(widget, (Gtk.Button, Gtk.CheckButton, Gtk.ToggleButton, Gtk.MenuButton)):
        text = widget.get_label() if hasattr(widget, 'get_label') else ''
        if text:
            return text
        parts = []
        stack, child = [], widget.get_first_child()
        while child:
            stack.append(child)
            child = child.get_next_sibling()
        while stack:
            node = stack.pop(0)
            if getattr(node, _HIDDEN_KEY, False):
                continue
            if isinstance(node, Gtk.Label) and node.get_text():
                parts.append(node.get_text())
            kid = node.get_first_child()
            while kid:
                stack.append(kid)
                kid = kid.get_next_sibling()
        return ' '.join(parts)
    return ''


def is_hidden(widget) -> bool:
    return bool(getattr(widget, _HIDDEN_KEY, False))


_NEEDS_NAME = ('Button', 'ToggleButton', 'CheckButton', 'MenuButton', 'Switch', 'Entry',
               'SearchEntry', 'PasswordEntry', 'SpinButton', 'DropDown', 'Scale', 'ComboBoxText')


def problems(root) -> list:
    """What would leave a screen-reader user guessing in the tree under `root`: an interactive
    widget with no name, and two visible labels in one container saying the same thing (the
    glitch layers that the tree should not hold twice). [] when it is clean. For the tests."""
    from gi.repository import Gtk
    found = []

    def named(widget):
        if accessible_name(widget):
            return True
        # a field may be named by its placeholder; GTK reads that out
        holder = widget.get_delegate() if hasattr(widget, 'get_delegate') else None
        for w in (widget, holder):
            if w is not None and getattr(w, 'get_placeholder_text', None) and w.get_placeholder_text():
                return True
        return False

    def walk(widget):
        if is_hidden(widget):
            return
        kind = type(widget).__name__
        if kind in _NEEDS_NAME and widget.get_visible() and not named(widget):
            found.append('unnamed %s' % kind)
        seen = {}
        child = widget.get_first_child()
        while child:
            if (isinstance(child, Gtk.Label) and child.get_visible() and not is_hidden(child)
                    and child.get_text()):
                seen[child.get_text()] = seen.get(child.get_text(), 0) + 1
            walk(child)
            child = child.get_next_sibling()
        for text, count in seen.items():
            if count > 1:
                found.append('%d labels say %r in one container' % (count, text))
    walk(root)
    return found


def announce(widget, text: str, urgent: bool = False) -> bool:
    """Have the screen reader say `text` now (GTK 4.14 and later). False when GTK cannot."""
    from gi.repository import Gtk
    send = getattr(widget, 'announce', None)
    if send is None or not text:
        return False
    priority = (Gtk.AccessibleAnnouncementPriority.HIGH if urgent
                else Gtk.AccessibleAnnouncementPriority.MEDIUM)
    try:
        send(text, priority)
        return True
    except Exception:
        return False


# --- the live watcher (GTK) --------------------------------------------------------------------

def _add_provider(Gtk, display, provider) -> None:
    """Adds the provider to the display: GTK 4 has a per-display call, GTK 3 per screen."""
    if hasattr(Gtk.StyleContext, 'add_provider_for_display'):
        Gtk.StyleContext.add_provider_for_display(
            display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    else:
        from gi.repository import Gdk
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


class Live:
    """Loads the CSS for the current settings into the default display, applies them to GTK, and
    does it again whenever appearance.json changes. `css(settings)` returns the CSS text;
    `on_change(settings)` runs after a change (not at start) so a window can rebuild."""

    def __init__(self, css, on_change=None, environ=None, create_dirs=True):
        """`create_dirs=False` is for reading only (the sign-in screen): a missing config folder
        is left missing, and the watch is set up only if it already exists."""
        from gi.repository import Gdk, Gio, Gtk
        self._css, self._on_change, self._environ = css, on_change, environ
        self._display = Gdk.Display.get_default()
        self._gtk = Gtk
        self._provider = Gtk.CssProvider()
        if not self._display:
            self._settings_obj = None
        elif hasattr(Gtk.Settings, 'get_for_display'):
            self._settings_obj = Gtk.Settings.get_for_display(self._display)
        else:                                                    # GTK 3
            from gi.repository import Gdk
            self._settings_obj = Gtk.Settings.get_for_screen(Gdk.Screen.get_default())
        self._animations_default = (self._settings_obj.get_property('gtk-enable-animations')
                                    if self._settings_obj else True)
        self.settings = load(environ)
        self._apply()
        if self._display:
            _add_provider(Gtk, self._display, self._provider)
        path = appearance_path(environ)
        self._monitor = None
        try:
            if create_dirs:
                os.makedirs(os.path.dirname(path), exist_ok=True)
            if os.path.isdir(os.path.dirname(path)):
                self._monitor = Gio.File.new_for_path(os.path.dirname(path)).monitor_directory(
                    Gio.FileMonitorFlags.NONE, None)
                self._monitor.connect('changed', self._changed)
        except Exception:
            self._monitor = None
        self._target = os.path.basename(path)

        sys_path = system_path(environ)
        self._sys_target = os.path.basename(sys_path)
        self._sys_monitor = None
        sys_dir = os.path.dirname(sys_path)
        if sys_dir and os.path.isdir(sys_dir):
            try:
                self._sys_monitor = Gio.File.new_for_path(sys_dir).monitor_directory(
                    Gio.FileMonitorFlags.NONE, None)
                self._sys_monitor.connect('changed', self._changed)
            except Exception:
                self._sys_monitor = None

    @property
    def animations(self) -> bool:
        return self.settings.animations

    def _apply(self) -> None:
        css = self._css(self.settings)
        if hasattr(self._provider, 'load_from_string'):          # GTK 4.12 and later
            self._provider.load_from_string(css)
        else:                                                    # GTK 3
            self._provider.load_from_data(css.encode('utf-8'))
        s = self._settings_obj
        if s is None:
            return
        s.set_property('gtk-enable-animations',
                       self._animations_default if self.settings.animations else False)
        if s.find_property('gtk-interface-contrast') is not None:
            # 0 = no preference, 2 = more contrast
            try:
                s.set_property('gtk-interface-contrast', 2 if self.settings.high_contrast else 0)
            except Exception:
                pass

    def _changed(self, monitor, file, other, _event) -> None:
        names = [f.get_basename() for f in (file, other) if f is not None]
        if monitor is self._sys_monitor and self._sys_monitor is not None:
            wanted = (self._sys_target,)
        elif monitor is self._monitor and self._monitor is not None:
            wanted = (self._target,)
        else:
            wanted = (self._target, self._sys_target)
        if not any(t in names for t in wanted):
            return
        new = load_strict(self._environ)
        if new is None or new == self.settings:
            return
        old, self.settings = self.settings, new
        self._apply()
        if self._on_change:
            self._on_change(new, old)
