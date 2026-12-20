"""The window's look: GTK CSS in the SparkOS colours, sharp 3px corners, and the magenta and
cyan channels slipping out of register as the only decoration (the focused cell, a pick,
a refusal). Glitch() plays the slip on a widget for a moment."""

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
window.spark-emoji {{
  background: {C['bg']};
  color: {C['text']};
  border: 1px solid {C['line_strong']};
  border-radius: 3px;
}}
.spark-emoji entry.search {{
  background: {C['bg2']};
  color: {C['text']};
  border: 1px solid {C['line_strong']};
  border-radius: 3px;
  box-shadow: none;
  min-height: 32px;
  font-family: monospace;
}}
.spark-emoji entry.search:focus-within {{
  border-color: {C['accent']};
  box-shadow: {SPLIT};
}}
.spark-emoji .tabs {{ border-bottom: 1px solid {C['line']}; padding-bottom: 4px; }}
.spark-emoji button.tab, .spark-emoji menubutton.tab > button {{
  min-width: 30px; min-height: 28px; padding: 0 4px;
  border-radius: 3px; border: 1px solid transparent;
  background: transparent; box-shadow: none; color: {C['muted']};
  font-size: 13pt;
}}
.spark-emoji button.tab:hover, .spark-emoji menubutton.tab > button:hover {{
  border-color: {C['line_strong']}; color: {C['text']};
  box-shadow: {SPLIT};
}}
.spark-emoji button.tab:checked {{
  border-color: {C['accent']}; color: {C['text']}; background: {C['surface']};
}}
.spark-emoji label.cell {{
  min-width: 36px; min-height: 36px; padding: 0;
  color: {C['text']}; font-size: 19pt;
}}
.spark-emoji label.cell.symbolcell {{ font-family: sans-serif; font-size: 16pt; }}
.spark-emoji flowboxchild.cellbox {{
  border-radius: 3px; border: 1px solid transparent; background: transparent;
}}
.spark-emoji flowboxchild.cellbox:hover, .spark-emoji flowboxchild.cellbox:focus-visible {{
  background: {C['surface']}; border-color: {C['line_strong']};
  box-shadow: {SPLIT};
}}
.spark-emoji label.cell.first {{ outline: 1px solid {C['accent']}; outline-offset: -2px; }}
button.cell {{
  min-width: 36px; min-height: 36px; padding: 0; border-radius: 3px;
  border: 1px solid transparent; background: transparent; box-shadow: none;
  color: {C['text']}; font-size: 19pt;
}}
button.cell:hover {{
  background: {C['surface2']}; border-color: {C['line_strong']};
  box-shadow: {SPLIT};
}}
.spark-emoji label.group-title {{
  font-family: monospace; font-size: 8pt; font-weight: 700; letter-spacing: 1px;
  color: {C['muted']};
}}
.spark-emoji label.status {{ font-family: monospace; font-size: 9pt; color: {C['muted']}; }}
.spark-emoji label.status.ok {{ color: {C['accent']}; }}
.spark-emoji label.status.warn {{ color: {C['pink']}; }}
.spark-emoji label.empty {{ color: {C['muted']}; }}
.spark-emoji .footer {{ border-top: 1px solid {C['line']}; padding-top: 4px; }}
.spark-emoji button.link {{
  min-height: 22px; padding: 0 8px; border-radius: 3px;
  border: 1px solid {C['line_strong']}; background: transparent; color: {C['text']};
  box-shadow: none; font-family: monospace; font-size: 9pt;
}}
.spark-emoji button.link:hover {{ box-shadow: {SPLIT}; }}
.spark-emoji scrollbar {{ background: transparent; border: none; }}
.spark-emoji scrollbar slider {{
  background: {C['surface2']}; border-radius: 3px; min-width: 6px; border: none;
}}
.spark-emoji scrollbar slider:hover {{ background: {C['muted']}; }}
popover > contents {{
  background: {C['surface']}; color: {C['text']};
  border: 1px solid {C['line_strong']}; border-radius: 3px;
  box-shadow: 0 6px 18px rgba(0,0,0,.5);
}}
popover modelbutton:hover, popover modelbutton:selected {{ background: {C['surface2']}; }}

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
    the user turned it off or the desktop asks for no animation."""

    def __init__(self, enabled: bool):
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
