"""The Wolklaw look for Tk: BotWatch's app palette, mono type, sharp corners, and one recurring
fault, the magenta and cyan channels slipping out of register.

Most of it is shared: files/spark-common/shared_widgets.py (vendor.sh copies it in as
shared_widgets.py). What is here is only what this app has of its own."""

import random
from typing import Any, Callable, List, Optional, Tuple
import tkinter as tk
import tkinter.font as tkfont
from .shared_widgets import (  # noqa: F401
    T, MONO_FAMILIES, bg_key, follow, pick_mono, mix, style, Glitch, GlitchText, WolkButton,
    Segmented, Strip, GlitchPanel, Toggle, IconButton as _IconButton,
)


class Mark(tk.Canvas):
    """Spark Fonts' mark: a capital A, split into channels. Same 32-unit geometry as
    make_icons.py."""

    STROKES = (((9, 25.5), (16, 6.5), (23, 25.5)), ((11.6, 19.5), (20.4, 19.5)))

    def __init__(self, parent: tk.Misc, size: int, bg: str):  # bg: a palette key
        super().__init__(parent, width=size, height=size, highlightthickness=0, bd=0)
        style(self, bg=bg)  # a palette key name
        self.size = size
        self.running = False
        self.bind("<Enter>", lambda _e: self.micro())
        follow(self, self.draw)  # the outline and channels redraw on a palette switch

    def draw(self, a=(-1.0, 0.0), b=(1.0, 0.0), c=(0.0, 0.0), bars=()):
        self.delete("all")
        s = self.size
        k = s / 32
        self.create_rectangle(0, 0, s - 1, s - 1, fill=T["tile"], outline=T["line2"])
        width = max(1, round(2.4 * k))

        def shape(offset, colour):
            ox, oy = offset[0] * k, offset[1] * k
            for stroke in self.STROKES:
                pts = [v for x, y in stroke for v in (x * k + ox, y * k + oy)]
                self.create_line(*pts, fill=colour, width=width, joinstyle="miter",
                                 capstyle="projecting")

        if T.glitch:  # calm: no channel slip, the accent stroke alone
            shape(a, T["ch_a"])
            shape(b, T["ch_b"])
        shape(c, T["accent"])
        for y0, h, colour in bars:
            self.create_rectangle(1, y0, s - 1, y0 + h, fill=colour, stipple="gray50", width=0)

    def micro(self):
        if not self.running and T.glitch:
            self.draw(a=(-2.6, 0.4), b=(2.6, -0.4))
            self._root().after(130, lambda: None if self.running else self.draw())

    def burst(self, strong: bool = False):
        if self.running or not T.glitch:
            return
        self.running = True
        frames = [((random.uniform(-5, -2), random.uniform(-1, 1)),
                   (random.uniform(2, 5), random.uniform(-1, 1)),
                   (random.uniform(-1.2, 1.2), 0.0),
                   [(random.randint(2, self.size - 4), random.randint(1, 3),
                     random.choice([T["ch_a"], T["ch_b"]])) for _ in range(random.randint(1, 3))])
                  for _ in range(8 if strong else 6)]

        def step(i=0):
            if not self.winfo_exists():
                return
            if i < len(frames):
                self.draw(*frames[i])
                self._root().after(48, lambda: step(i + 1))
            else:
                self.draw()
                self.running = False

        step()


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
    from tkinter import ttk
    ttk_style = ttk.Style(root)
    try:
        ttk_style.theme_use('clam')
    except tk.TclError:
        pass
    ttk_style.configure("Spark.Treeview", rowheight=row_height, font=font, borderwidth=0)
    ttk_style.configure("Spark.Treeview.Heading", font=heading_font, relief="flat",
                        padding=(6, 4))
    ttk_style.layout("Spark.Treeview", [("Spark.Treeview.treearea", {"sticky": "nswe"})])
    ttk_style.configure("Spark.Vertical.TScrollbar", gripcount=0)

    def paint():  # the ttk colours, re-read on every palette switch
        ttk_style.configure("Spark.Treeview", background=T["panel"],
                            fieldbackground=T["panel"], foreground=T["text"],
                            bordercolor=T["line"], lightcolor=T["panel"], darkcolor=T["panel"])
        ttk_style.map("Spark.Treeview", background=[("selected", T["hover"])],
                      foreground=[("selected", T["accent"])])
        ttk_style.configure("Spark.Treeview.Heading", background=T["panel2"],
                            foreground=T["muted"], bordercolor=T["line"],
                            lightcolor=T["panel2"], darkcolor=T["panel2"])
        ttk_style.map("Spark.Treeview.Heading", background=[("active", T["hover"])],
                      foreground=[("active", T["text"])])
        ttk_style.configure("Spark.Vertical.TScrollbar", background=T["panel2"],
                            troughcolor=T["bg"], bordercolor=T["bg"], arrowcolor=T["muted"],
                            lightcolor=T["panel2"], darkcolor=T["panel2"])
        ttk_style.map("Spark.Vertical.TScrollbar", background=[("active", T["line2"])])

    follow(root, paint)


def make_table(parent: tk.Misc, columns, show: str = "tree headings"):
    """A styled Treeview in a frame, with a scrollbar. Returns (frame, tree)."""
    from tkinter import ttk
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
