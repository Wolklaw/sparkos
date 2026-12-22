"""The look: GTK CSS in the BotWatch palette, mono type, sharp 3px corners, UPPERCASE micro-labels,
and the magenta and cyan channels slipping out of register as the only decoration (headings,
the focused row, a copy, an error). Glitch() plays the slip on a widget for a moment, and does
nothing when the desktop asks for no animation."""

import random

from gi.repository import Gdk, GLib, Gtk

from . import a11y, core


def build(settings=None) -> str:
    """The CSS for one set of look settings (theme, glitch, text size)."""
    settings = settings or a11y.Settings()
    C = core.chrome(settings)
    on = C['ch_a'] != 'transparent'
    SPLIT = f"2px 0 0 {C['ch_a']}, -2px 0 0 {C['ch_b']}" if on else 'none'

    def slip(prop: str, decl: str) -> str:
        """The channel-slip shadow, or nothing when glitch is off."""
        return f"{prop}: {decl};" if on else ''

    css = f"""
window.spark-notes {{
  background: {C['bg']}; color: {C['text']};
  font-family: monospace;
}}
window.spark-notes.popup {{ border: 1px solid {C['line2']}; border-radius: 3px; }}
.spark-notes entry.search {{
  background: {C['panel']}; color: {C['text']};
  border: 1px solid {C['line2']}; border-radius: 3px; box-shadow: none; min-height: 30px;
}}
.spark-notes entry.search:focus-within {{
  border-color: {C['accent']}; box-shadow: {SPLIT};
}}
.spark-notes label.micro {{
  font-size: 8pt; font-weight: 700; letter-spacing: 1px; color: {C['muted']};
}}
.spark-notes label.heading {{
  font-size: 9pt; font-weight: 700; letter-spacing: 2px; color: {C['accent']};
  {slip('text-shadow', f"1px 0 0 {C['ch_a']}, -1px 0 0 {C['ch_b']}")}
}}
.spark-notes label.status {{ font-size: 9pt; color: {C['muted']}; }}
.spark-notes label.status.ok {{ color: {C['accent']}; }}
.spark-notes label.status.warn {{ color: {C['pink']}; }}
.spark-notes label.empty {{ color: {C['muted']}; }}
.spark-notes label.preview {{ font-size: 10pt; color: {C['text']}; }}
.spark-notes label.meta {{ font-size: 8pt; color: {C['dim']}; font-weight: 700; letter-spacing: 1px; }}
.spark-notes label.title {{ font-size: 10pt; font-weight: 700; color: {C['text']}; }}
.spark-notes label.snippet {{ font-size: 9pt; color: {C['muted']}; }}
.spark-notes list.rows {{ background: transparent; }}
.spark-notes list.rows > row {{
  background: {C['panel']}; border: 1px solid {C['line']}; border-radius: 3px;
  margin: 0 0 3px 0; padding: 0;
}}
.spark-notes list.rows > row:hover {{ background: {C['hover']}; border-color: {C['line2']}; }}
.spark-notes list.rows > row:selected {{
  background: {C['panel2']}; border-color: {C['accent']}; box-shadow: {SPLIT};
}}
.spark-notes list.rows > row.pinned {{ border-left: 3px solid {C['gold']}; }}
.spark-notes button.mini, .spark-notes button.action {{
  min-height: 22px; padding: 0 8px; border-radius: 3px; box-shadow: none;
  border: 1px solid {C['line2']}; background: transparent; color: {C['text']};
  font-size: 8pt; font-weight: 700; letter-spacing: 1px;
}}
.spark-notes button.mini:hover, .spark-notes button.action:hover {{
  box-shadow: {SPLIT}; border-color: {C['accent']};
}}
.spark-notes button.mini:checked, .spark-notes button.mini.on {{
  color: {C['gold']}; border-color: {C['gold']};
}}
.spark-notes button.action.primary {{
  background: {C['accent']}; color: {C['on_accent']}; border-color: {C['accent']};
}}
.spark-notes button.action.paused, .spark-notes button.action.danger {{
  color: {C['pink']}; border-color: {C['pink']};
}}
.spark-notes .footer {{ border-top: 1px solid {C['line']}; padding-top: 4px; }}
.spark-notes .side {{ border-right: 1px solid {C['line']}; }}
.spark-notes textview.editor, .spark-notes textview.editor text {{
  background: {C['panel']}; color: {C['text']}; font-size: 11pt;
  caret-color: {C['accent']};
}}
.spark-notes scrolledwindow.editorbox {{ border: 1px solid {C['line']}; border-radius: 3px; }}
.spark-notes scrollbar {{ background: transparent; border: none; }}
.spark-notes scrollbar slider {{ background: {C['line2']}; border-radius: 3px; min-width: 6px; border: none; }}
.spark-notes scrollbar slider:hover {{ background: {C['muted']}; }}
.spark-notes picture.thumb {{ border: 1px solid {C['line']}; border-radius: 3px; }}

.burst {{
  {slip('box-shadow', f"4px 0 0 {C['ch_a']}, -4px 0 0 {C['ch_b']}")}
  {slip('text-shadow', f"3px 0 0 {C['ch_a']}, -3px 0 0 {C['ch_b']}")}
}}
.burst-2 {{
  {slip('box-shadow', f"-3px 0 0 {C['ch_a']}, 3px 0 0 {C['ch_b']}")}
  {slip('text-shadow', f"-2px 0 0 {C['ch_a']}, 2px 0 0 {C['ch_b']}")}
}}
"""
    return a11y.scale_css(css, settings.scale)


_live = None
_on_change = None


def current() -> a11y.Settings:
    """The settings in use now (the live watcher's copy once installed)."""
    return _live.settings if _live is not None else a11y.load()


def _prefer_scheme(settings) -> None:
    """Tells GTK the light or dark scheme, so its own widgets (file choosers, menus) match."""
    display = Gdk.Display.get_default()
    gtk_settings = Gtk.Settings.get_for_display(display) if display else None
    if gtk_settings is None:
        return
    if gtk_settings.find_property('gtk-interface-color-scheme') is not None:
        scheme = Gtk.InterfaceColorScheme.LIGHT if settings.theme == 'light' \
            else Gtk.InterfaceColorScheme.DARK
        gtk_settings.set_property('gtk-interface-color-scheme', scheme)
    else:
        gtk_settings.set_property('gtk-application-prefer-dark-theme', settings.theme != 'light')


def _changed(new, old) -> None:
    _prefer_scheme(new)
    if _on_change:
        _on_change(new, old)


def install(on_change=None) -> None:
    """Installs the window CSS and keeps it live. on_change(new, old) runs after a switch."""
    global _live, _on_change
    if _live is not None:
        return
    if Gdk.Display.get_default() is None:
        return
    _on_change = on_change
    _live = a11y.Live(build, on_change=_changed)
    _prefer_scheme(_live.settings)


def animations_on() -> bool:
    display = Gdk.Display.get_default()
    settings = Gtk.Settings.get_for_display(display) if display else None
    return bool(settings.get_property('gtk-enable-animations')) if settings else False


class Glitch:
    """The house fault on a widget: two quick jolts of the channel split, then calm. Off when
    the user turned it off or the desktop asks for no animation (reduced motion)."""

    def __init__(self, enabled: bool = True):
        self.enabled = enabled

    def now(self, *widgets: Gtk.Widget) -> None:
        if not self.enabled or not animations_on():
            return
        for widget in widgets:
            if widget is None or widget.has_css_class('burst'):
                continue
            widget.add_css_class('burst')
            GLib.timeout_add(90, self._second, widget)

    @staticmethod
    def _second(widget: Gtk.Widget) -> bool:
        widget.remove_css_class('burst')
        widget.add_css_class('burst-2')
        GLib.timeout_add(70 + random.randint(0, 60), Glitch._clear, widget)
        return False

    @staticmethod
    def _clear(widget: Gtk.Widget) -> bool:
        widget.remove_css_class('burst-2')
        return False
