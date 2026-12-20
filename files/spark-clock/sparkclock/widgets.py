"""The Wolklaw look for Tk: BotWatch's app palette, mono type, sharp corners, and one recurring
fault, the magenta and cyan channels slipping out of register.

Most of it is shared: files/spark-common/shared_widgets.py (vendor.sh copies it in as
shared_widgets.py). What is here is only what this app has of its own."""

from typing import Any, Callable, List, Optional, Tuple
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
from .shared_widgets import (  # noqa: F401
    T, MONO_FAMILIES, pick_mono, mix, style, follow, bg_key, Glitch, GlitchText, WolkButton,
    Segmented, Strip, GlitchPanel, Toggle, MarkBase, IconButton as _IconButton,
)


class Mark(MarkBase):
    """Spark Clock's mark: a clock face with two hands, split into channels. Same 32-unit
    geometry as make_icons.py."""

    CENTRE, RADIUS = (16.0, 16.5), 9.5
    HANDS = ((16.0, 16.5, 16.0, 10.0), (16.0, 16.5, 21.0, 19.5))

    def shape(self, offset, colour, k, width):
        ox, oy = offset[0] * k, offset[1] * k
        cx, cy = self.CENTRE
        r = self.RADIUS
        self.create_oval((cx - r) * k + ox, (cy - r) * k + oy, (cx + r) * k + ox,
                         (cy + r) * k + oy, outline=colour, width=width)
        for x0, y0, x1, y1 in self.HANDS:
            self.create_line(x0 * k + ox, y0 * k + oy, x1 * k + ox, y1 * k + oy,
                             fill=colour, width=width, capstyle="projecting")


class IconButton(_IconButton):
    """The shared IconButton plus the icons this app draws itself."""

    def _shape_extra(self, icon, dx, colour, k, w, P, line, poly, rect):
        if icon == "up":
            line(12, 19, 12, 6)
            line(7, 11, 12, 6, 17, 11)
        elif icon == "refresh":
            line(18, 12, 18, 18, 6, 18, 6, 6, 15, 6)
            poly(14, 3, 18.5, 6, 14, 9)
        elif icon == "open":
            line(13, 5, 19, 5, 19, 11)
            line(19, 5, 11, 13)
            line(16, 14, 16, 19, 5, 19, 5, 8, 10, 8)
        elif icon == "rotate":
            line(18, 9, 18, 18, 6, 18, 6, 6, 14, 6)
            poly(13, 3, 17.5, 6, 13, 9)
        elif icon == "rotate_ccw":
            line(6, 9, 6, 18, 18, 18, 18, 6, 10, 6)
            poly(11, 3, 6.5, 6, 11, 9)
        elif icon == "edit":
            # a crop mark: the two corner brackets every editor uses
            line(7, 3, 7, 17, 21, 17)
            line(3, 7, 17, 7, 17, 21)


def style_tables(root: tk.Misc, font, heading_font, row_height: int) -> None:
    """The ttk table and scrollbar styles, set again on every palette change."""
    follow(root, lambda: _ttk_styles(root, font, heading_font, row_height))


def _ttk_styles(root: tk.Misc, font, heading_font, row_height: int) -> None:
    st = ttk.Style(root)
    try:
        st.theme_use('clam')
    except tk.TclError:
        pass
    st.configure("Spark.Treeview", background=T["panel"], fieldbackground=T["panel"],
                 foreground=T["text"], bordercolor=T["line"], lightcolor=T["panel"],
                 darkcolor=T["panel"], rowheight=row_height, font=font, borderwidth=0)
    st.map("Spark.Treeview", background=[("selected", T["hover"])],
           foreground=[("selected", T["accent"])])
    st.configure("Spark.Treeview.Heading", background=T["panel2"], foreground=T["muted"],
                 bordercolor=T["line"], lightcolor=T["panel2"], darkcolor=T["panel2"],
                 font=heading_font, relief="flat", padding=(6, 4))
    st.map("Spark.Treeview.Heading", background=[("active", T["hover"])],
           foreground=[("active", T["text"])])
    st.layout("Spark.Treeview", [("Spark.Treeview.treearea", {"sticky": "nswe"})])
    st.configure("Spark.Vertical.TScrollbar", background=T["panel2"], troughcolor=T["bg"],
                 bordercolor=T["bg"], arrowcolor=T["muted"], lightcolor=T["panel2"],
                 darkcolor=T["panel2"], gripcount=0)
    st.map("Spark.Vertical.TScrollbar", background=[("active", T["line2"])])


def make_table(parent: tk.Misc, columns, show: str = "tree headings"):
    """A styled Treeview in a frame, with a scrollbar. Returns (frame, tree)."""
    frame = style(tk.Frame(parent, padx=1, pady=1), bg='line')
    tree = ttk.Treeview(frame, columns=columns, style="Spark.Treeview", show=show,
                        selectmode="browse")
    bar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview,
                        style="Spark.Vertical.TScrollbar")
    tree.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    tree.pack(side="left", fill="both", expand=True)

    def tags():
        tree.tag_configure("muted", foreground=T["muted"])
        tree.tag_configure("warn", foreground=T["gold"])
        tree.tag_configure("hint", foreground=T["gold"])
        tree.tag_configure("off", foreground=T["dim"])

    follow(tree, tags)
    return frame, tree
