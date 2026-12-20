"""The Wolklaw look for Tk: BotWatch's app palette, mono type, sharp corners, and one recurring
fault, the magenta and cyan channels slipping out of register.

Most of it is shared: files/spark-common/shared_widgets.py (vendor.sh copies it in as
shared_widgets.py). What is here is only what this app has of its own."""

import random
from typing import Any, Callable, List, Optional, Tuple
import tkinter as tk
import tkinter.font as tkfont
from .shared_widgets import (  # noqa: F401
    T, MONO_FAMILIES, bg_key, follow, style, pick_mono, mix, Glitch, GlitchText, WolkButton,
    Segmented, Strip,
    GlitchPanel, Toggle, MarkBase, IconButton as _IconButton,
)


class Mark(MarkBase):
    """Spark Connect's mark: two machines joined by a line, split into channels."""

    # same 32-unit geometry as make_icons.py
    NODE_A = (5.5, 8.5, 12.5, 15.5)
    NODE_B = (19.5, 16.5, 26.5, 23.5)
    LINK = (12.5, 12, 16, 12, 16, 20, 19.5, 20)

    def shape(self, offset, colour, k, width):
        ox, oy = offset[0] * k, offset[1] * k
        for x0, y0, x1, y1 in (self.NODE_A, self.NODE_B):
            self.create_rectangle(x0 * k + ox, y0 * k + oy, x1 * k + ox, y1 * k + oy,
                                  outline=colour, width=width)
        pts = [v * k + (ox if i % 2 == 0 else oy) for i, v in enumerate(self.LINK)]
        self.create_line(*pts, fill=colour, width=width, joinstyle="miter")


class IconButton(_IconButton):
    """The shared IconButton plus the icons this app draws itself."""

    def _shape_extra(self, icon, dx, colour, k, w, P, line, poly, rect):
        if icon == "rotate":
            line(18, 9, 18, 18, 6, 18, 6, 6, 14, 6)
            poly(13, 3, 17.5, 6, 13, 9)
