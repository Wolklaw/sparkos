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
    GlitchPanel, Toggle, Seek, MarkBase, IconButton as _IconButton, bg_key, follow, style,
)


class Mark(MarkBase):
    """Spark Controller's mark: a fan ring with three spokes in a frame, split into channels."""

    # same 32-unit geometry as make_icons.py
    RING = (7.5, 7.5, 24.5, 24.5)
    SPOKES = ((16, 16, 16, 8.5), (16, 16, 22.5, 19.75), (16, 16, 9.5, 19.75))

    def shape(self, offset, colour, k, width):
        ox, oy = offset[0] * k, offset[1] * k
        x0, y0, x1, y1 = self.RING
        self.create_oval(x0 * k + ox, y0 * k + oy, x1 * k + ox, y1 * k + oy,
                         outline=colour, width=width)
        for sx0, sy0, sx1, sy1 in self.SPOKES:
            self.create_line(sx0 * k + ox, sy0 * k + oy, sx1 * k + ox, sy1 * k + oy,
                             fill=colour, width=width)


class IconButton(_IconButton):
    """The shared IconButton plus the icons this app draws itself."""

    def _shape_extra(self, icon, dx, colour, k, w, P, line, poly, rect):
        if icon == "rotate":
            line(18, 9, 18, 18, 6, 18, 6, 6, 14, 6)
            poly(13, 3, 17.5, 6, 13, 9)
