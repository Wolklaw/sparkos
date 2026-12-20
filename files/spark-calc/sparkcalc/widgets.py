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
    """Spark Calc's mark: a plus and an equals sign in a frame, split into channels."""

    def shape(self, offset, colour, k, width):
        ox, oy = offset[0] * k, offset[1] * k
        self.create_rectangle(6.5 * k + ox, 8.5 * k + oy, 25.5 * k + ox, 23.5 * k + oy,
                              outline=colour, width=width)
        for x0, y0, x1, y1 in ((9.5, 16, 15.5, 16), (12.5, 13, 12.5, 19),
                               (17.5, 14, 22.5, 14), (17.5, 18, 22.5, 18)):
            self.create_line(x0 * k + ox, y0 * k + oy, x1 * k + ox, y1 * k + oy,
                             fill=colour, width=width, capstyle="butt")


class IconButton(_IconButton):
    """The shared IconButton plus the icons this app draws itself."""

    def _shape_extra(self, icon, dx, colour, k, w, P, line, poly, rect):
        if icon == "rotate":
            line(18, 9, 18, 18, 6, 18, 6, 6, 14, 6)
            poly(13, 3, 17.5, 6, 13, 9)
        elif icon == "history":
            line(6, 5, 18, 5)
            line(6, 10, 18, 10)
            line(6, 15, 13, 15)
            line(16, 15, 21, 15)
            line(6, 20, 13, 20)
            line(16, 20, 21, 20)
