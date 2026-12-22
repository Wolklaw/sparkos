"""The Wolklaw look for Tk: BotWatch's app palette, mono type, sharp corners, and one recurring
fault, the magenta and cyan channels slipping out of register.

Most of it is shared: files/spark-common/shared_widgets.py (vendor.sh copies it in as
shared_widgets.py). What is here is only what this app has of its own."""

from typing import Any, Callable, List, Optional, Tuple
import tkinter as tk
import tkinter.font as tkfont
from .shared_widgets import (  # noqa: F401
    T, MONO_FAMILIES, pick_mono, mix, style, follow, bg_key, Glitch, GlitchText, WolkButton, Segmented, Strip,
    GlitchPanel, Toggle, Seek, MarkBase, IconButton as _IconButton,
)


class Mark(MarkBase):
    """Spark Archive's mark: a box with a zip down its middle, split into channels."""

    # same 32-unit geometry as make_icons.py
    TEETH = ((14, 10.5, 16, 10.5), (16, 12.5, 18, 12.5), (14, 14.5, 16, 14.5), (16, 16.5, 18, 16.5))
    TAB = (14.5, 18, 17.5, 22)

    def shape(self, offset, colour, k, width):
        thin = max(1, round(1.3 * k))
        ox, oy = offset[0] * k, offset[1] * k
        self.create_rectangle(6.5 * k + ox, 8.5 * k + oy, 25.5 * k + ox, 23.5 * k + oy,
                              outline=colour, width=width)
        for x0, y0, x1, y1 in self.TEETH:
            self.create_line(x0 * k + ox, y0 * k + oy, x1 * k + ox, y1 * k + oy,
                             fill=colour, width=thin)
        x0, y0, x1, y1 = self.TAB
        self.create_rectangle(x0 * k + ox, y0 * k + oy, x1 * k + ox, y1 * k + oy,
                              fill=colour, outline="")


class IconButton(_IconButton):
    """The shared IconButton plus the icons this app draws itself."""

    def _shape_extra(self, icon, dx, colour, k, w, P, line, poly, rect):
        if icon == "rotate":
            line(18, 9, 18, 18, 6, 18, 6, 6, 14, 6)
            poly(13, 3, 17.5, 6, 13, 9)
