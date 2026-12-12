#!/usr/bin/python3
"""Make the SparkOS GTK theme from the dark theme built into GTK itself.

Other people's GTK apps (and the parts of Spark apps that set no style of their own: menus, file
and colour pickers, tooltips) use the GTK theme. GTK's own dark theme is taken from the installed
libraries, every colour in it is moved onto the Spark palette by what it paints (background, text,
line or shadow), the corners are made 3px, and a few Spark rules go on the end: the accent fill on
the main button of a dialog and the magenta and cyan split on hover.

Made at image build time from the GTK in the image, so the theme always matches the GTK that reads
it. Usage: make-gtk-theme.py THEME_DIR   (for example /usr/share/themes/SparkOS)
"""
import colorsys
import os
import re
import sys
import subprocess

# The Spark palette (BotWatch; files/spark-session/sparksession/style.py CHROME)
BG, PANEL, PANEL2, HOVER = "#04090b", "#0a1517", "#0e1f22", "#12292c"
LINE, LINE2 = "#143a3d", "#1f6a66"
TEXT, MUTED, DIM = "#d4f1ec", "#6f9f98", "#3b6460"
ACCENT, ON_ACCENT = "#3de8c8", "#02130f"
PINK, CH_A, CH_B, GOLD, GREEN = "#ff4d8d", "#ff2e88", "#22d8ff", "#f4c95d", "#52e8a4"

SOURCES = {  # GTK major version: (resource with the dark theme, its folder for assets)
    3: ("/org/gtk/libgtk/theme/Adwaita/gtk-contained-dark.css", "/org/gtk/libgtk/theme/Adwaita/"),
    4: ("/org/gtk/libgtk/theme/Default/Default-dark.css", "/org/gtk/libgtk/theme/Default/"),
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


# Greys by role, on the lightness of GTK's grey (Adwaita dark: window #353535, views #2d2d2d,
# buttons #323232, borders #1b1b1b, dim text #919190, text #eeeeec)
BG_EXACT = {  # the common surfaces, so each lands on a Spark surface
    "#353535": BG, "#2d2d2d": PANEL, "#303030": PANEL, "#313131": PANEL2, "#323232": PANEL2,
    "#2e2e2e": PANEL, "#282828": PANEL, "#2a2a2a": PANEL, "#262626": "#081113",
    "#373737": HOVER, "#3a3a3a": HOVER, "#3c3c3c": HOVER, "#1e1e1e": "#060d0f",
    "#202020": "#060d0f", "#1b1b1b": "#03070a", "#141414": "#020506",
}
BG_RAMP = [(0.0, "#000000"), (0.106, "#03070a"), (0.2, PANEL), (0.24, HOVER), (0.36, LINE),
           (0.56, LINE2), (0.93, TEXT), (1.0, "#ffffff")]
TEXT_RAMP = [(0.0, "#000000"), (0.18, PANEL2), (0.36, DIM), (0.56, MUTED), (0.84, "#b2dcd4"),
             (0.93, TEXT), (1.0, "#eafffb")]
LINE_RAMP = [(0.0, LINE), (0.3, LINE), (0.45, LINE2), (0.6, MUTED), (0.93, TEXT), (1.0, "#ffffff")]

# Hues GTK uses for meaning, moved to Spark's: blue (accent, selection, links) to teal, red
# (destructive, errors) to pink, green (success) to Spark green, orange and yellow to gold
HUES = [((180, 260), 168), ((330, 360), 338), ((0, 20), 338), ((80, 175), 152), ((20, 70), 42)]
TEXT_HUES = [((180, 260), ACCENT), ((330, 360), PINK), ((0, 20), PINK), ((80, 175), GREEN),
             ((20, 70), GOLD)]

ROLE = {}
for p in ("color", "caret-color", "-gtk-secondary-caret-color", "text-decoration-color",
          "-gtk-icon-palette", "-gtk-icon-style"):
    ROLE[p] = "text"
for p in ("background", "background-color", "background-image"):
    ROLE[p] = "bg"
for p in ("box-shadow", "text-shadow", "-gtk-icon-shadow", "-gtk-icon-filter"):
    ROLE[p] = "shadow"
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


def map_colour(c, alpha, role):
    """Spark colour (r, g, b), alpha for GTK's colour c in role."""
    h, l, s = hue_of(c)
    grey = s < 0.12 or max(c) - min(c) < 24
    if role == "focus":  # focus rings: the accent, never fainter than 60%
        return (rgb(ACCENT), max(alpha, 0.6)) if alpha > 0 else (c, alpha)
    if not grey:
        if role == "text":
            out = in_range(h, TEXT_HUES)
            return (rgb(out) if out else c), alpha
        target = in_range(h, HUES)
        if target is None:
            return c, alpha
        if role == "line" or role == "shadow":
            if target == 168:  # blue rings and focus lines: the accent itself
                return (rgb(ACCENT) if l > 0.25 else rgb(LINE2)), alpha
        # keep GTK's lightness steps, a little darker so light text stays readable on the fill
        ll = l * (0.8 if target == 168 else 0.95)
        out = colorsys.hls_to_rgb(target / 360, ll, min(1.0, s))
        return tuple(v * 255 for v in out), alpha
    if role == "text":
        return ramp(TEXT_RAMP, l), alpha
    if role == "line":
        if max(c) < 8 and alpha < 1:  # dark translucent borders: a Spark line
            return rgb(LINE), 1.0
        return ramp(LINE_RAMP, l), alpha
    if role == "shadow":
        if min(c) > 200:  # Adwaita's white bevel highlights: Spark surfaces are flat
            return (255, 255, 255), 0.0
        if max(c) < 8:  # real shadows stay black
            return c, alpha
        return ramp(LINE_RAMP, l), alpha  # 1px inset shadows drawn as borders
    if alpha < 1 and max(c) < 8:  # black veils (dimming, overlays) stay black
        return c, alpha
    if alpha < 1 and min(c) > 200:  # white veils (hover tints): Spark text colour
        return rgb(TEXT), alpha
    exact = BG_EXACT.get(hexc(c))
    return (rgb(exact) if exact else ramp(BG_RAMP, l)), alpha


NAMED = {"white": (255, 255, 255), "black": (0, 0, 0)}
COLOUR_RE = re.compile(
    r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|rgba?\(\s*[\d.]+\s*,\s*[\d.]+\s*,\s*[\d.]+\s*(?:,\s*[\d.]+\s*)?\)"
    r"|\b(?:white|black)\b")


def fmt(c, a):
    if a >= 1:
        return hexc(c)
    return "rgba(%d, %d, %d, %s)" % (*(max(0, min(255, round(v))) for v in c), ("%.3f" % a).rstrip("0").rstrip("."))


def recolour(value, role):
    def one(m):
        t = m.group(0)
        if t in NAMED:
            c, a = NAMED[t], 1.0
        elif t.startswith("#"):
            c, a = rgb(t), 1.0
        else:
            nums = [float(x) for x in re.findall(r"[\d.]+", t)]
            c, a = tuple(nums[:3]), (nums[3] if len(nums) > 3 else 1.0)
        return fmt(*map_colour(c, a, role))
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


def convert(css, asset_dir):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    css = css.replace('url("assets/', 'url("resource://%sassets/' % asset_dir)

    def define(m):
        return "@define-color %s %s;" % (m.group(1), recolour(m.group(2), define_role(m.group(1))))
    css = re.sub(r"@define-color\s+([\w-]+)\s+([^;]+);", define, css)

    def decl(m):
        prop, val = m.group(1), m.group(2)
        if prop == "border-radius" or prop.endswith("-radius"):
            val = radius(val)
        if COLOUR_RE.search(val):
            val = recolour(val, role_of(prop))
        return "%s:%s;" % (prop, val)
    return re.sub(r"(?<![\w@-])([a-z-]+)\s*:([^;{}]+);", decl, css)


SPLIT = "2px 0 0 %s, -2px 0 0 %s" % (CH_A, CH_B)

EXTRA = {3: """
/* SparkOS: Spark's rules over GTK's (files/sparkos-theme/make-gtk-theme.py) */
button.suggested-action, button.suggested-action:backdrop {
  background-image: none; background-color: %(accent)s; color: %(on)s; border-color: %(accent)s;
  text-shadow: none; -gtk-icon-shadow: none; box-shadow: none; }
button.suggested-action label, button.suggested-action:backdrop label { color: %(on)s; }
button.suggested-action:hover { background-image: none; background-color: #6ff0d8; border-color: #6ff0d8;
  box-shadow: %(split)s; }
button.suggested-action:active, button.suggested-action:checked { background-image: none;
  background-color: #2fb39b; border-color: #2fb39b; color: %(on)s; }
button.suggested-action:disabled { background-image: none; background-color: %(panel2)s;
  border-color: %(line)s; color: %(dim)s; }
button:hover:not(:disabled), button:focus:hover { box-shadow: %(split)s; }
entry:focus, spinbutton:focus:not(.vertical) { border-color: %(accent)s; box-shadow: none; }
headerbar, .titlebar:not(headerbar) { background-image: none; background-color: %(panel)s;
  border-color: %(line)s; box-shadow: none; }
headerbar:backdrop, .titlebar:not(headerbar):backdrop { background-color: %(bg)s; }
tooltip, tooltip.background { background-color: %(panel)s; border: 1px solid %(line2)s; border-radius: 3px; }
tooltip * { color: %(text)s; }
""",
         4: """
/* SparkOS: Spark's rules over GTK's (files/sparkos-theme/make-gtk-theme.py) */
button.suggested-action, button.suggested-action:backdrop {
  background-image: none; background-color: %(accent)s; color: %(on)s; border-color: %(accent)s;
  text-shadow: none; -gtk-icon-shadow: none; box-shadow: none; }
button.suggested-action:hover { background-image: none; background-color: #6ff0d8; box-shadow: %(split)s; }
button.suggested-action:active, button.suggested-action:checked { background-image: none;
  background-color: #2fb39b; color: %(on)s; }
button.suggested-action:disabled { background-image: none; background-color: %(panel2)s; color: %(dim)s; }
button:hover:not(:disabled) { box-shadow: %(split)s; }
entry:focus-within, spinbutton:focus-within { outline-color: %(accent)s; }
headerbar { background-image: none; background-color: %(panel)s; box-shadow: inset 0 -1px %(line)s; }
headerbar:backdrop { background-color: %(bg)s; }
tooltip.background { background-color: %(panel)s; border: 1px solid %(line2)s; border-radius: 3px; }
tooltip > * { color: %(text)s; }
"""}


def source(major):
    """The dark theme CSS of GTK major, read in a separate python (GTK 3 and 4 can't share one)."""
    path = SOURCES[major][0]
    code = ("import sys, gi; gi.require_version('Gtk', '%d.0'); from gi.repository import Gtk, Gio; "
            "sys.stdout.buffer.write(Gio.resources_lookup_data(%r, 0).get_data())" % (major, path))
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    return subprocess.run([sys.executable, "-I", "-c", code], check=True, capture_output=True,
                          env=env).stdout.decode()


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    out = sys.argv[1]
    values = dict(accent=ACCENT, on=ON_ACCENT, split=SPLIT, panel=PANEL, panel2=PANEL2, bg=BG,
                  line=LINE, line2=LINE2, text=TEXT, dim=DIM)
    for major in (3, 4):
        css = convert(source(major), SOURCES[major][1]) + EXTRA[major] % values
        folder = os.path.join(out, "gtk-%d.0" % major)
        os.makedirs(folder, exist_ok=True)
        head = ("/* SparkOS GTK %d theme: GTK's own dark theme in Spark colours. Made by\n"
                " * files/sparkos-theme/make-gtk-theme.py; GTK's theme is LGPL-2.1-or-later. */\n" % major)
        with open(os.path.join(folder, "gtk.css"), "w") as f:
            f.write(head + css)
        with open(os.path.join(folder, "gtk-dark.css"), "w") as f:
            f.write('@import url("gtk.css");\n')
    with open(os.path.join(out, "index.theme"), "w") as f:
        f.write("[Desktop Entry]\nType=X-GNOME-Metatheme\nName=SparkOS\n"
                "Comment=The SparkOS look for GTK apps\nEncoding=UTF-8\n\n"
                "[X-GNOME-Metatheme]\nGtkTheme=SparkOS\nIconTheme=SparkOS\nCursorTheme=SparkOS-cursors\n")


if __name__ == "__main__":
    main()
