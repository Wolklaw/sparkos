"""The Wolklaw look for Tk: BotWatch's app palette, mono type, sharp corners, and one recurring
fault, the magenta and cyan channels slipping out of register.

Most of it is shared: files/spark-common/shared_widgets.py (vendor.sh copies it in as
shared_widgets.py). What is here is only what this app has of its own."""

import random
from typing import Any, Callable, List, Optional, Tuple
import tkinter as tk
import tkinter.font as tkfont
from .shared_widgets import (  # noqa: F401
    T, MONO_FAMILIES, pick_mono, mix, style, follow, bg_key, Glitch, GlitchText, WolkButton, Segmented, Strip,
    GlitchPanel, Toggle, Seek, MarkBase, IconButton as _IconButton,
)


class Mark(MarkBase):
    """Spark Edit's mark: three lines of text and a caret in a frame, split into channels."""

    # same 32-unit geometry as make_icons.py
    LINES = ((9.5, 12.5, 22.5), (9.5, 16, 19.5), (9.5, 19.5, 14.5))
    CARET = (16.8, 17.2, 16.8, 21.8)

    def shape(self, offset, colour, k, width):
        ox, oy = offset[0] * k, offset[1] * k
        self.create_rectangle(6.5 * k + ox, 8.5 * k + oy, 25.5 * k + ox, 23.5 * k + oy,
                              outline=colour, width=width)
        for x0, y, x1 in self.LINES:
            self.create_line(x0 * k + ox, y * k + oy, x1 * k + ox, y * k + oy,
                             fill=colour, width=max(1, round(1.4 * k)))
        x0, y0, x1, y1 = self.CARET
        self.create_line(x0 * k + ox, y0 * k + oy, x1 * k + ox, y1 * k + oy,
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
