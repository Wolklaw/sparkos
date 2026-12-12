"""Accessibility settings for the GTK 4 Spark pieces: text size, high contrast, reduced motion.

The one copy lives in files/spark-common/; spark-common/vendor.sh copies it into each app's package
(git-ignored there). The settings are the three lines Spark Settings and `spark access` write in
~/.config/spark/appearance.json:

    text_scale     1.0 is normal; 0.75 to 2.0
    high_contrast  true swaps the palette for white on black with solid borders and no channel slip
    animations     false is reduced motion (no glitch timers, no GTK animations)

The pure parts (reading the file, scaling CSS, contrast maths, the palettes) import nothing from
GTK, so the tests run anywhere. `Live` is the GTK part: it loads the CSS, re-reads the file when it
changes and calls back."""

import json
import os
import re
from typing import NamedTuple

MIN_SCALE, MAX_SCALE = 0.75, 2.0

# The Spark palette (BotWatch's teal one) and the high-contrast one. Normal: every text pair
# reaches 4.5:1 and every control border 3:1 on all four surfaces. High contrast: 7:1 text, white
# borders; the two channel colours are transparent so the slip draws nothing.
NORMAL = dict(
    BG='#04090b', PANEL='#0a1517', PANEL2='#0e1f22', HOVER='#12292c',
    LINE='#143a3d', LINE2='#2a8a84',
    TEXT='#d4f1ec', MUTED='#86b6af', DIM='#659790',
    ACCENT='#3de8c8', ON_ACCENT='#02130f', PINK='#ff4d8d', GOLD='#f4c95d',
    CH_A='#ff2e88', CH_B='#22d8ff',
)
HIGH = dict(
    BG='#000000', PANEL='#000000', PANEL2='#000000', HOVER='#1f1f1f',
    LINE='#ffffff', LINE2='#ffffff',
    TEXT='#ffffff', MUTED='#e6e6e6', DIM='#d0d0d0',
    ACCENT='#7ff7e3', ON_ACCENT='#000000', PINK='#ff9cc2', GOLD='#ffe28a',
    CH_A='transparent', CH_B='transparent',
)

SURFACES = ('BG', 'PANEL', 'PANEL2', 'HOVER')
# Text on a surface: (foreground, surfaces). Large text only needs 3:1, but none is below 4.5 here.
TEXT_ON_SURFACE = ('TEXT', 'MUTED', 'DIM', 'ACCENT', 'PINK', 'GOLD')
# Control borders (WCAG 1.4.11, 3:1). LINE is only the panel edge and separators: decoration.
BORDERS = ('LINE2',)
# Fixed pairs: (foreground, background)
FIXED_PAIRS = (('ON_ACCENT', 'ACCENT'),)


class Settings(NamedTuple):
    scale: float = 1.0
    high_contrast: bool = False
    animations: bool = True


def appearance_path(environ=None) -> str:
    env = os.environ if environ is None else environ
    base = env.get('XDG_CONFIG_HOME') or os.path.join(os.path.expanduser('~'), '.config')
    return os.path.join(base, 'spark', 'appearance.json')


def clamp_scale(value) -> float:
    try:
        scale = float(value)
    except (TypeError, ValueError):
        return 1.0
    if scale != scale:          # NaN
        return 1.0
    return round(min(MAX_SCALE, max(MIN_SCALE, scale)), 2)


def parse(data) -> Settings:
    """Settings from the decoded JSON; anything missing or odd is the default."""
    if not isinstance(data, dict):
        return Settings()
    return Settings(clamp_scale(data.get('text_scale', 1.0)),
                    data.get('high_contrast') is True,
                    data.get('animations', True) is not False)


def load(environ=None) -> Settings:
    try:
        with open(appearance_path(environ), encoding='utf-8') as f:
            return parse(json.load(f))
    except (OSError, ValueError):
        return Settings()


def palette(settings: Settings) -> dict:
    return HIGH if settings.high_contrast else NORMAL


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

class Live:
    """Loads the CSS for the current settings into the default display, applies them to GTK, and
    does it again whenever appearance.json changes. `css(settings)` returns the CSS text;
    `on_change(settings)` runs after a change (not at start) so a window can rebuild."""

    def __init__(self, css, on_change=None, environ=None):
        from gi.repository import Gdk, Gio, Gtk
        self._css, self._on_change, self._environ = css, on_change, environ
        self._display = Gdk.Display.get_default()
        self._gtk = Gtk
        self._provider = Gtk.CssProvider()
        self._settings_obj = Gtk.Settings.get_for_display(self._display) if self._display else None
        self._animations_default = (self._settings_obj.get_property('gtk-enable-animations')
                                    if self._settings_obj else True)
        self.settings = load(environ)
        self._apply()
        if self._display:
            Gtk.StyleContext.add_provider_for_display(
                self._display, self._provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        path = appearance_path(environ)
        self._monitor = None
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            self._monitor = Gio.File.new_for_path(os.path.dirname(path)).monitor_directory(
                Gio.FileMonitorFlags.NONE, None)
            self._monitor.connect('changed', self._changed)
        except Exception:
            self._monitor = None
        self._target = os.path.basename(path)

    @property
    def animations(self) -> bool:
        return self.settings.animations

    def _apply(self) -> None:
        self._provider.load_from_string(self._css(self.settings))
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

    def _changed(self, _monitor, file, other, _event) -> None:
        names = [f.get_basename() for f in (file, other) if f is not None]
        if self._target not in names:
            return
        new = load(self._environ)
        if new == self.settings:
            return
        old, self.settings = self.settings, new
        self._apply()
        if self._on_change:
            self._on_change(new, old)
