"""The Wolklaw look for Tk: BotWatch's app palette, mono type, sharp corners, and one recurring
fault, the magenta and cyan channels slipping out of register.

Most of it is shared: files/spark-common/shared_widgets.py (vendor.sh copies it in as
shared_widgets.py). What is here is only what this app has of its own."""

import random
from typing import Any, Callable, List, Optional, Tuple
import tkinter as tk
import tkinter.font as tkfont
from .shared_widgets import (  # noqa: F401
    T, MONO_FAMILIES, pick_mono, mix, Glitch, GlitchText, WolkButton, Segmented, Strip,
    GlitchPanel, Toggle, Seek, MarkBase, IconButton as _IconButton, style, follow, bg_key,
)


class Mark(MarkBase):
    """Spark Files' mark: a folder with two sheets in it, split into channels."""

    # same 32-unit geometry as make_icons.py
    FOLDER = (6, 10, 13, 10, 15, 12.5, 26, 12.5, 26, 24, 6, 24)
    SHEETS = ((10, 16.5, 22), (10, 20, 18.5))

    def shape(self, offset, colour, k, width):
        ox, oy = offset[0] * k, offset[1] * k
        pts = [v * k + (ox if i % 2 == 0 else oy) for i, v in enumerate(self.FOLDER)]
        self.create_polygon(*pts, outline=colour, fill="", width=width)
        for x0, y, x1 in self.SHEETS:
            self.create_line(x0 * k + ox, y * k + oy, x1 * k + ox, y * k + oy,
                             fill=colour, width=max(1, round(1.4 * k)))


class IconButton(_IconButton):
    """The shared IconButton plus the icons this app draws itself."""

    def _shape_extra(self, icon, dx, colour, k, w, P, line, poly, rect):
        if icon == "rotate":
            line(18, 9, 18, 18, 6, 18, 6, 6, 14, 6)
            poly(13, 3, 17.5, 6, 13, 9)
        elif icon == "new":
            line(14, 4, 6, 4, 6, 20, 18, 20, 18, 8, 14, 4)
            line(14, 4, 14, 8, 18, 8)
        elif icon == "save":
            line(5, 5, 16, 5, 19, 8, 19, 19, 5, 19, 5, 5)
            rect(8, 5, 15, 10, fill=False)
            rect(8, 13.5, 16, 19, fill=False)
        elif icon == "find":
            self.create_oval(*P(5, 5, 15, 15), outline=colour, width=w)
            line(14, 14, 19.5, 19.5)
        elif icon == "menu":
            line(5, 7, 19, 7)
            line(5, 12, 19, 12)
            line(5, 17, 19, 17)
        elif icon == "close":
            line(7, 7, 17, 17)
            line(17, 7, 7, 17)
        elif icon == "up":
            line(6, 15, 12, 9, 18, 15)
        elif icon == "down":
            line(6, 9, 12, 15, 18, 9)
        elif icon == "forward":
            line(5, 12, 18, 12)
            line(13, 7, 18, 12, 13, 17)
        elif icon == "parent":
            line(12, 19, 12, 6)
            line(7, 11, 12, 6, 17, 11)
        elif icon == "refresh":
            line(18, 8, 18, 4)
            line(18, 8, 14, 8)
            self.create_arc(*P(5, 5, 19, 19), start=40, extent=290, style="arc",
                            outline=colour, width=w)
        elif icon == "list":
            for y in (7, 12, 17):
                rect(4, y - 1, 6, y + 1)
                line(9, y, 20, y)
        elif icon == "grid":
            for x, y in ((5, 5), (13, 5), (5, 13), (13, 13)):
                rect(x, y, x + 6, y + 6, fill=False)
        elif icon == "split":
            rect(4, 5, 20, 19, fill=False)
            line(12, 5, 12, 19)
        elif icon == "eye":
            line(3, 12, 8, 7, 16, 7, 21, 12, 16, 17, 8, 17, 3, 12)
            rect(10.5, 10.5, 13.5, 13.5)
        elif icon == "newfolder":
            line(4, 18, 4, 6, 10, 6, 12, 8.5, 20, 8.5, 20, 18, 4, 18)
            line(9, 13.5, 15, 13.5)
            line(12, 10.5, 12, 16.5)
        elif icon == "terminal":
            rect(3.5, 5, 20.5, 19, fill=False)
            line(7, 9.5, 10, 12, 7, 14.5)
            line(12, 15, 16, 15)
        elif icon == "pin":
            line(9, 4, 15, 4)
            line(10, 4, 10, 11, 7, 14, 17, 14, 14, 11, 14, 4)
            line(12, 14, 12, 20)
        elif icon == "preview":
            rect(4, 5, 20, 19, fill=False)
            line(14, 5, 14, 19)
            line(16, 9, 18, 9)
            line(16, 12, 18, 12)
        elif icon == "plus":
            line(5, 12, 19, 12)
            line(12, 5, 12, 19)
        elif icon == "cancel":
            self.create_oval(*P(5, 5, 19, 19), outline=colour, width=w)
            line(8.5, 15.5, 15.5, 8.5)
