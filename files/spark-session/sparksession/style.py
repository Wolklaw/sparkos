"""The look, shared by the polkit window and the greeter: GTK CSS in the BotWatch palette, mono
type, sharp 3px corners, UPPERCASE micro-labels, and the magenta and cyan channels slipping out
of register as the only decoration. `.spark-sec` is the CSS class on every window of this
package. glitch() plays the slip on a widget (an error, a heading); it does nothing when the
desktop asks for no animation.

The palette and the settings (text size, high contrast, reduced motion) come from a11y.py, the
one copy shared with the shell. build() makes the CSS for the current settings; install() loads
it and reloads it when ~/.config/spark/appearance.json changes."""

import os
import random

from . import a11y


def chrome(settings=None) -> dict:
    """The palette under the lower-case names this file uses, for the given settings."""
    return {k.lower(): v for k, v in a11y.palette(settings or a11y.Settings()).items()}


def build(settings=None) -> str:
    """The CSS for a text size and a palette. High contrast is white on black with solid white
    borders; its channel colours are transparent, so the slip draws nothing."""
    settings = settings or a11y.Settings()
    C = chrome(settings)
    split = f"2px 0 0 {C['ch_a']}, -2px 0 0 {C['ch_b']}"
    ch_a, ch_b = C['ch_a'], C['ch_b']

    def slip(decl: str) -> str:
        """The channel-slip declaration, or nothing when the palette has no slip (Glitch Off, high
        contrast): the rule keeps its other declarations."""
        return '' if ch_a == 'transparent' else decl
    focus = f"outline: 2px solid {C['accent']}; outline-offset: 2px;"
    border = '2px' if settings.high_contrast else '1px'
    css = f"""
window.spark-sec {{ background: {C['bg']}; color: {C['text']}; font-family: monospace; }}
.spark-sec .panel {{
  background: {C['panel']}; border: {border} solid {C['line2']}; border-radius: 3px; padding: 18px;
}}
.spark-sec label.micro {{ font-size: 8pt; font-weight: 700; letter-spacing: 1px; color: {C['muted']}; }}
.spark-sec label.heading {{
  font-size: 12pt; font-weight: 700; letter-spacing: 2px; color: {C['accent']};
  {slip(f'text-shadow: 1px 0 0 {ch_a}, -1px 0 0 {ch_b};')}
}}
.spark-sec label.big {{ font-size: 40pt; font-weight: 700; color: {C['text']}; }}
.spark-sec label.message {{ font-size: 11pt; color: {C['text']}; }}
.spark-sec label.fact {{ font-size: 9pt; color: {C['text']}; }}
.spark-sec label.status {{ font-size: 9pt; color: {C['muted']}; }}
.spark-sec label.status.warn {{ color: {C['pink']}; }}
.spark-sec label.status.ok {{ color: {C['accent']}; }}
.spark-sec entry, .spark-sec passwordentry {{
  background: {C['bg']}; color: {C['text']}; border: {border} solid {C['line2']};
  border-radius: 3px; box-shadow: none; min-height: 32px; caret-color: {C['accent']};
}}
.spark-sec entry:focus-within, .spark-sec passwordentry:focus-within {{
  border-color: {C['accent']}; {slip(f'box-shadow: {split};')} {focus}
}}
.spark-sec button {{
  min-height: 26px; padding: 0 12px; border-radius: 3px; box-shadow: none;
  border: {border} solid {C['line2']}; background: transparent; color: {C['text']};
  font-size: 9pt; font-weight: 700; letter-spacing: 1px;
}}
.spark-sec button:hover, .spark-sec button:focus {{ {slip(f'box-shadow: {split};')} border-color: {C['accent']}; }}
.spark-sec button:focus-visible {{ {focus} }}
.spark-sec button.primary {{ background: {C['accent']}; color: {C['on_accent']}; border-color: {C['accent']}; }}
.spark-sec button.danger {{ color: {C['pink']}; border-color: {C['pink']}; }}
.spark-sec button.user {{
  background: {C['panel']}; border: {border} solid {C['line2']}; border-radius: 3px; padding: 8px 14px;
}}
.spark-sec button.user:hover {{ background: {C['hover']}; }}
.spark-sec button.user.chosen {{
  background: {C['panel2']}; border-color: {C['accent']}; {slip(f'box-shadow: {split};')}
}}
.spark-sec dropdown > button {{ min-height: 32px; }}
.spark-sec popover > contents {{
  background: {C['panel']}; border: {border} solid {C['line2']}; border-radius: 3px; color: {C['text']};
}}
.burst {{
  {slip(f'box-shadow: 4px 0 0 {ch_a}, -4px 0 0 {ch_b};')}
  {slip(f'text-shadow: 3px 0 0 {ch_a}, -3px 0 0 {ch_b};')}
}}
.burst-2 {{
  {slip(f'box-shadow: -3px 0 0 {ch_a}, 3px 0 0 {ch_b};')}
  {slip(f'text-shadow: -2px 0 0 {ch_a}, 2px 0 0 {ch_b};')}
}}
"""
    return a11y.scale_css(css, settings.scale)


_live = None


def greeter_environ(environ=None) -> dict:
    """The environment the sign-in screen reads its settings from: the system default only
    (/etc/spark/appearance.json; SPARK_APPEARANCE_SYSTEM stays as an override for tests). The
    greeter runs as its own user, so the user's file (under a home folder) is never read."""
    env = os.environ if environ is None else environ
    out = {'XDG_CONFIG_HOME': '/nonexistent'}
    if env.get('SPARK_APPEARANCE_SYSTEM'):
        out['SPARK_APPEARANCE_SYSTEM'] = env['SPARK_APPEARANCE_SYSTEM']
    return out


def greeter_settings(environ=None) -> a11y.Settings:
    return a11y.load(greeter_environ(environ))


def _scheme(settings) -> None:
    """The GTK colour scheme follows the theme, so a window's own widgets (menus, entries) match."""
    from gi.repository import Gdk, Gtk
    display = Gdk.Display.get_default()
    gtk_settings = Gtk.Settings.get_for_display(display) if display is not None else None
    if gtk_settings is None:
        return
    light = settings.theme == 'light'
    if gtk_settings.find_property('gtk-interface-color-scheme') is not None:
        gtk_settings.set_property('gtk-interface-color-scheme',
                                  Gtk.InterfaceColorScheme.LIGHT if light
                                  else Gtk.InterfaceColorScheme.DARK)
    else:
        gtk_settings.set_property('gtk-application-prefer-dark-theme', not light)


def install(greeter: bool = False) -> None:
    """Load the CSS and follow the theme and glitch switches live. `greeter=True` reads only the
    system default (see greeter_environ). Safe to call twice."""
    global _live
    from gi.repository import Gdk
    if _live is not None:
        return
    display = Gdk.Display.get_default()
    if display is None:
        return
    _live = a11y.Live(build, lambda new, old: _scheme(new),
                      environ=greeter_environ() if greeter else None,
                      create_dirs=not greeter)
    _scheme(_live.settings)


def animations_on() -> bool:
    """False when the user asked for reduced motion (a11y.Live turns GTK's animations off)."""
    from gi.repository import Gdk, Gtk
    display = Gdk.Display.get_default()
    settings = Gtk.Settings.get_for_display(display) if display else None
    return bool(settings.get_property('gtk-enable-animations')) if settings else False


def glitch(*widgets) -> None:
    """Two quick jolts of the channel split, then calm (nothing when animations are off)."""
    from gi.repository import GLib
    if not animations_on():
        return
    for widget in widgets:
        if widget is None or widget.has_css_class('burst'):
            continue
        widget.add_css_class('burst')

        def second(w=widget):
            w.remove_css_class('burst')
            w.add_css_class('burst-2')

            def clear():
                w.remove_css_class('burst-2')
                return False
            GLib.timeout_add(70 + random.randint(0, 60), clear)
            return False
        GLib.timeout_add(90, second)
