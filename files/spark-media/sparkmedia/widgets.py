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
    GlitchPanel, Toggle, Seek, MarkBase, IconButton as _IconButton,
)


class Mark(MarkBase):
    """Spark Media's mark: a play triangle in a frame, split into channels."""

    def shape(self, offset, colour, k, width):
        ox, oy = offset[0] * k, offset[1] * k
        self.create_rectangle(6.5 * k + ox, 8.5 * k + oy, 25.5 * k + ox, 23.5 * k + oy,
                              outline=colour, width=width)
        self.create_polygon(13.5 * k + ox, 12 * k + oy, 13.5 * k + ox, 20 * k + oy,
                            20.5 * k + ox, 16 * k + oy, fill=colour, outline="")


class IconButton(_IconButton):
    """The shared IconButton plus the icons this app draws itself."""

    def _shape_extra(self, icon, dx, colour, k, w, P, line, poly, rect):
        if icon == "rotate":
            line(18, 9, 18, 18, 6, 18, 6, 6, 14, 6)
            poly(13, 3, 17.5, 6, 13, 9)
        elif icon == "rotate_ccw":
            line(6, 9, 6, 18, 18, 18, 18, 6, 10, 6)
            poly(11, 3, 6.5, 6, 11, 9)
        elif icon == "edit":
            # a crop mark: the two corner brackets every editor uses
            line(7, 3, 7, 17, 21, 17)
            line(3, 7, 17, 7, 17, 21)
