#!/usr/bin/python3
"""Make a SparkOS GTK theme from the dark or light theme built into GTK itself.

Other people's GTK apps (and the parts of Spark apps that set no style of their own: menus, file
and colour pickers, tooltips) use the GTK theme. GTK's own theme is taken from the installed
libraries, every colour in it is moved onto the Spark palette by what it paints (background, text,
line or shadow), the corners are made 3px, and a few Spark rules go on the end: the accent fill on
the main button of a dialog and (unless --calm) the magenta and cyan split on hover.

Made at image build time from the GTK in the image, so the theme always matches the GTK that reads
it. Usage: make-gtk-theme.py THEME_DIR [--light] [--calm]
"""
import argparse
import colorsys
import os
import re
import subprocess
import sys

for _p in (os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "spark-common"),
           "/usr/share/spark/common"):
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)

import palettes  # noqa: E402

DARK_SOURCES = {  # GTK major version: (resource with the dark theme, its folder for assets)
    3: ("/org/gtk/libgtk/theme/Adwaita/gtk-contained-dark.css", "/org/gtk/libgtk/theme/Adwaita/"),
    4: ("/org/gtk/libgtk/theme/Default/Default-dark.css", "/org/gtk/libgtk/theme/Default/"),
}
LIGHT_SOURCES = {  # GTK major version: (resource with the light theme, its folder for assets)
    3: ("/org/gtk/libgtk/theme/Adwaita/gtk-contained.css", "/org/gtk/libgtk/theme/Adwaita/"),
    4: ("/org/gtk/libgtk/theme/Default/Default-light.css", "/org/gtk/libgtk/theme/Default/"),
}


def rgb(h):
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def hexc(c):
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(v))) for v in c)


def mix(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def ramp(stops, lum):
    """Colour for a grey of lightness lum (0..1) on a list of (lightness, colour) stops."""
    stops = [(l, rgb(c)) for l, c in stops]
    if lum <= stops[0][0]:
        return stops[0][1]
    for (l0, c0), (l1, c1) in zip(stops, stops[1:]):
        if lum <= l1:
            return mix(c0, c1, (lum - l0) / (l1 - l0))
    return stops[-1][1]


# Hues GTK uses for meaning, moved to Spark's: blue (accent, selection, links) to teal, red
# (destructive, errors) to pink, green (success) to Spark green, orange and yellow to gold
HUES = [((180, 260), 168), ((330, 360), 338), ((0, 20), 338), ((80, 175), 152), ((20, 70), 42)]

ROLE = {}
for _p in ("color", "caret-color", "-gtk-secondary-caret-color", "text-decoration-color",
           "-gtk-icon-palette", "-gtk-icon-style"):
    ROLE[_p] = "text"
for _p in ("background", "background-color", "background-image"):
    ROLE[_p] = "bg"
for _p in ("box-shadow", "text-shadow", "-gtk-icon-shadow", "-gtk-icon-filter"):
    ROLE[_p] = "shadow"
# everything starting border or outline is a line (handled in role_of)


def role_of(prop):
    if prop.startswith(("outline", "-gtk-outline")):
        return "focus"
    if prop.startswith("border"):
        return "line"
    return ROLE.get(prop, "bg")


def hue_of(c):
    h, l, s = colorsys.rgb_to_hls(*(v / 255 for v in c))
    return h * 360, l, s


def in_range(h, ranges):
    for (lo, hi), out in ranges:
        if lo <= h < hi:
            return out
    return None


def make_tables(light):
    pal = palettes.LIGHT if light else palettes.DARK
    bg, panel, panel2, hover = pal["BG"], pal["PANEL"], pal["PANEL2"], pal["HOVER"]
    line, line2 = pal["LINE"], pal["LINE2"]
    text, muted, dim = pal["TEXT"], pal["MUTED"], pal["DIM"]
    accent, pink, gold = pal["ACCENT"], pal["PINK"], pal["GOLD"]
    green = "#17703f" if light else "#52e8a4"

    if light:
        bg_exact = {
            "#f6f5f4": bg, "#faf9f8": bg,
            "#ffffff": panel, "#fcfcfc": panel, "#fbfafa": panel,
            "#eeeeec": panel2, "#e8e6e3": panel2, "#e9e9e3": panel2,
            "#e1dedb": hover, "#dad6d2": hover, "#d7d2ce": hover, "#d6d1cd": hover,
            "#cdc7c2": line, "#d5d0cc": line, "#cecece": line,
        }
        bg_ramp = [(0.0, text), (0.35, muted), (0.55, line2), (0.78, line),
                   (0.85, hover), (0.92, panel2), (0.96, bg), (1.0, panel)]
        text_ramp = [(0.0, "#0d1117"), (0.20, text), (0.45, muted), (0.60, dim),
                     (0.80, line2), (0.95, bg), (1.0, "#ffffff")]
        line_ramp = [(0.0, text), (0.45, line2), (0.78, line), (0.92, panel2), (1.0, panel)]
    else:
        bg_exact = {
            "#353535": bg, "#2d2d2d": panel, "#303030": panel, "#313131": panel2, "#323232": panel2,
            "#2e2e2e": panel, "#282828": panel, "#2a2a2a": panel, "#262626": "#081113",
            "#373737": hover, "#3a3a3a": hover, "#3c3c3c": hover, "#1e1e1e": "#060d0f",
            "#202020": "#060d0f", "#1b1b1b": "#03070a", "#141414": "#020506",
        }
        bg_ramp = [(0.0, "#000000"), (0.106, "#03070a"), (0.2, panel), (0.24, hover), (0.36, line),
                   (0.56, line2), (0.93, text), (1.0, "#ffffff")]
        text_ramp = [(0.0, "#000000"), (0.18, panel2), (0.36, dim), (0.56, muted), (0.84, "#b2dcd4"),
                     (0.93, text), (1.0, "#eafffb")]
        line_ramp = [(0.0, line), (0.3, line), (0.45, line2), (0.6, muted), (0.93, text), (1.0, "#ffffff")]

    text_hues = [((180, 260), accent), ((330, 360), pink), ((0, 20), pink),
                 ((80, 175), green), ((20, 70), gold)]
    return dict(pal=pal, light=light, bg_exact=bg_exact, bg_ramp=bg_ramp,
                text_ramp=text_ramp, line_ramp=line_ramp, text_hues=text_hues)


def map_colour(c, alpha, role, tbl):
    """Spark colour (r, g, b), alpha for GTK's colour c in role."""
    pal = tbl["pal"]
    light = tbl["light"]
    h, l, s = hue_of(c)
    grey = s < 0.12 or max(c) - min(c) < 24
    if role == "focus":  # focus rings: the accent, never fainter than 60%
        return (rgb(pal["ACCENT"]), max(alpha, 0.6)) if alpha > 0 else (c, alpha)
    if not grey:
        if role == "text":
            out = in_range(h, tbl["text_hues"])
            return (rgb(out) if out else c), alpha
        target = in_range(h, HUES)
        if target is None:
            return c, alpha
        if role == "line" or role == "shadow":
            if target == 168:  # blue rings and focus lines: the accent itself
                use_accent = (l < 0.75) if light else (l > 0.25)
                return (rgb(pal["ACCENT"]) if use_accent else rgb(pal["LINE2"])), alpha
        if light:
            ll = l * (0.45 if target == 168 else 0.75)
        else:
            ll = l * (0.8 if target == 168 else 0.95)
        out = colorsys.hls_to_rgb(target / 360, ll, min(1.0, s))
        return tuple(v * 255 for v in out), alpha
    if role == "text":
        return ramp(tbl["text_ramp"], l), alpha
    if role == "line":
        if max(c) < 8 and alpha < 1:  # dark translucent borders: a Spark line
            return (rgb(pal["LINE2"]), alpha) if light else (rgb(pal["LINE"]), 1.0)
        return ramp(tbl["line_ramp"], l), alpha
    if role == "shadow":
        if min(c) > 200:  # Adwaita's white bevel highlights: Spark surfaces are flat
            return (255, 255, 255), 0.0
        if max(c) < 8:  # real shadows stay black
            return c, alpha
        return ramp(tbl["line_ramp"], l), alpha  # 1px inset shadows drawn as borders
    if alpha < 1 and max(c) < 8:  # black veils (dimming, overlays) stay black
        return c, alpha
    if alpha < 1 and min(c) > 200:  # white veils (hover tints)
        return rgb(pal["TEXT"]), alpha  # a veil of the text colour: dark on light, light on dark
    exact = tbl["bg_exact"].get(hexc(c))
    return (rgb(exact) if exact else ramp(tbl["bg_ramp"], l)), alpha


NAMED = {"white": (255, 255, 255), "black": (0, 0, 0)}
COLOUR_RE = re.compile(
    r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|rgba?\(\s*[\d.]+\s*,\s*[\d.]+\s*,\s*[\d.]+\s*(?:,\s*[\d.]+\s*)?\)"
    r"|\b(?:white|black)\b")


def fmt(c, a):
    if a >= 1:
        return hexc(c)
    return "rgba(%d, %d, %d, %s)" % (*(max(0, min(255, round(v))) for v in c), ("%.3f" % a).rstrip("0").rstrip("."))


def recolour(value, role, tbl):
    def one(m):
        t = m.group(0)
        if t in NAMED:
            c, a = NAMED[t], 1.0
        elif t.startswith("#"):
            c, a = rgb(t), 1.0
        else:
            nums = [float(x) for x in re.findall(r"[\d.]+", t)]
            c, a = tuple(nums[:3]), (nums[3] if len(nums) > 3 else 1.0)
        return fmt(*map_colour(c, a, role, tbl))
    return COLOUR_RE.sub(one, value)


def radius(value):
    def one(m):
        n = float(m.group(1))
        return m.group(0) if n <= 3 or n >= 9999 else "3px"
    return re.sub(r"([\d.]+)px", one, value)


def define_role(name):
    if "border" in name:
        return "line"
    if any(k in name for k in ("bg", "base", "highlight", "shadow")):
        return "bg"
    return "text"


def convert(css, asset_dir, tbl):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    css = css.replace('url("assets/', 'url("resource://%sassets/' % asset_dir)

    def define(m):
        return "@define-color %s %s;" % (m.group(1), recolour(m.group(2), define_role(m.group(1)), tbl))
    css = re.sub(r"@define-color\s+([\w-]+)\s+([^;]+);", define, css)

    def decl(m):
        prop, val = m.group(1), m.group(2)
        if prop == "border-radius" or prop.endswith("-radius"):
            val = radius(val)
        if COLOUR_RE.search(val):
            val = recolour(val, role_of(prop), tbl)
        return "%s:%s;" % (prop, val)
    return re.sub(r"(?<![\w@-])([a-z-]+)\s*:([^;{}]+);", decl, css)


def extra_css(major, pal, light, calm):
    accent_act = hexc(mix(rgb(pal["ACCENT"]), rgb(pal["TEXT"] if light else pal["BG"]), 0.25))
    split = "" if calm else ("2px 0 0 %s, -2px 0 0 %s" % (pal["CH_A"], pal["CH_B"]))
    split_prop = (" box-shadow: %s;" % split) if split else ""
    values = dict(
        accent=pal["ACCENT"], accent_hov=pal["ACCENT_HOV"], accent_act=accent_act,
        on=pal["ON_ACCENT"], split_prop=split_prop,
        panel=pal["PANEL"], panel2=pal["PANEL2"], bg=pal["BG"],
        line=pal["LINE"], line2=pal["LINE2"], text=pal["TEXT"], dim=pal["DIM"],
        hover_split=("button:hover:not(:disabled), button:focus:hover { box-shadow: %s; }\n" % split
                     if (split and major == 3) else
                     "button:hover:not(:disabled) { box-shadow: %s; }\n" % split
                     if split else ""),
    )
    if major == 3:
        return """
/* SparkOS: Spark's rules over GTK's (files/sparkos-theme/make-gtk-theme.py) */
button.suggested-action, button.suggested-action:backdrop {
  background-image: none; background-color: %(accent)s; color: %(on)s; border-color: %(accent)s;
  text-shadow: none; -gtk-icon-shadow: none; box-shadow: none; }
button.suggested-action label, button.suggested-action:backdrop label { color: %(on)s; }
button.suggested-action:hover { background-image: none; background-color: %(accent_hov)s; border-color: %(accent_hov)s;%(split_prop)s }
button.suggested-action:active, button.suggested-action:checked { background-image: none;
  background-color: %(accent_act)s; border-color: %(accent_act)s; color: %(on)s; }
button.suggested-action:disabled { background-image: none; background-color: %(panel2)s;
  border-color: %(line)s; color: %(dim)s; }
%(hover_split)sentry:focus, spinbutton:focus:not(.vertical) { border-color: %(accent)s; box-shadow: none; }
headerbar, .titlebar:not(headerbar) { background-image: none; background-color: %(panel)s;
  border-color: %(line)s; box-shadow: none; }
headerbar:backdrop, .titlebar:not(headerbar):backdrop { background-color: %(bg)s; }
tooltip, tooltip.background { background-color: %(panel)s; border: 1px solid %(line2)s; border-radius: 3px; }
tooltip * { color: %(text)s; }
""" % values
    return """
/* SparkOS: Spark's rules over GTK's (files/sparkos-theme/make-gtk-theme.py) */
button.suggested-action, button.suggested-action:backdrop {
  background-image: none; background-color: %(accent)s; color: %(on)s; border-color: %(accent)s;
  text-shadow: none; -gtk-icon-shadow: none; box-shadow: none; }
button.suggested-action:hover { background-image: none; background-color: %(accent_hov)s;%(split_prop)s }
button.suggested-action:active, button.suggested-action:checked { background-image: none;
  background-color: %(accent_act)s; color: %(on)s; }
button.suggested-action:disabled { background-image: none; background-color: %(panel2)s; color: %(dim)s; }
%(hover_split)sentry:focus-within, spinbutton:focus-within { outline-color: %(accent)s; }
headerbar { background-image: none; background-color: %(panel)s; box-shadow: inset 0 -1px %(line)s; }
headerbar:backdrop { background-color: %(bg)s; }
tooltip.background { background-color: %(panel)s; border: 1px solid %(line2)s; border-radius: 3px; }
tooltip > * { color: %(text)s; }
""" % values


def source(major, light=False):
    """The dark or light theme CSS of GTK major, read in a separate python (GTK 3 and 4 can't share one)."""
    sources = LIGHT_SOURCES if light else DARK_SOURCES
    path = sources[major][0]
    code = ("import sys, gi; gi.require_version('Gtk', '%d.0'); from gi.repository import Gtk, Gio; "
            "sys.stdout.buffer.write(Gio.resources_lookup_data(%r, 0).get_data())" % (major, path))
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    return subprocess.run([sys.executable, "-I", "-c", code], check=True, capture_output=True,
                          env=env).stdout.decode()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build a SparkOS GTK 3 and GTK 4 theme.")
    parser.add_argument("theme_dir", help="Output directory (e.g. /usr/share/themes/SparkOS)")
    parser.add_argument("--light", action="store_true", help="Build the light variant")
    parser.add_argument("--calm", action="store_true", help="Omit magenta/cyan hover channel-slip")
    args = parser.parse_args(argv)

    out = args.theme_dir
    light, calm = args.light, args.calm
    sources = LIGHT_SOURCES if light else DARK_SOURCES
    tbl = make_tables(light)
    theme_name = os.path.basename(os.path.normpath(out)) or "SparkOS"
    kind = "light" if light else "dark"

    for major in (3, 4):
        css = convert(source(major, light), sources[major][1], tbl) + extra_css(major, tbl["pal"], light, calm)
        folder = os.path.join(out, "gtk-%d.0" % major)
        os.makedirs(folder, exist_ok=True)
        head = ("/* %s GTK %d theme: GTK's own %s theme in Spark colours. Made by\n"
                " * files/sparkos-theme/make-gtk-theme.py; GTK's theme is LGPL-2.1-or-later. */\n"
                % (theme_name, major, kind))
        with open(os.path.join(folder, "gtk.css"), "w", encoding="utf-8") as f:
            f.write(head + css)
        with open(os.path.join(folder, "gtk-dark.css"), "w", encoding="utf-8") as f:
            f.write('@import url("gtk.css");\n')
    with open(os.path.join(out, "index.theme"), "w", encoding="utf-8") as f:
        f.write("[Desktop Entry]\nType=X-GNOME-Metatheme\nName=%s\n"
                "Comment=The SparkOS look for GTK apps\nEncoding=UTF-8\n\n"
                "[X-GNOME-Metatheme]\nGtkTheme=%s\nIconTheme=SparkOS\nCursorTheme=SparkOS-cursors\n"
                % (theme_name, theme_name))


if __name__ == "__main__":
    main()
