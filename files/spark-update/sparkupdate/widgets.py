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
    """Spark Update's mark: an arrow rising out of a frame, split into channels."""

    # same 32-unit geometry as make_icons.py
    ARROW = (16, 21, 16, 11.5)
    HEAD = (11.5, 15.5, 16, 11, 20.5, 15.5)

    def shape(self, offset, colour, k, width):
        ox, oy = offset[0] * k, offset[1] * k
        self.create_rectangle(6.5 * k + ox, 8.5 * k + oy, 25.5 * k + ox, 23.5 * k + oy,
                              outline=colour, width=width)
        for pts in (self.ARROW, self.HEAD):
            xy = [v * k + (ox if i % 2 == 0 else oy) for i, v in enumerate(pts)]
            self.create_line(*xy, fill=colour, width=width, joinstyle="miter",
                             capstyle="projecting")


class IconButton(_IconButton):
    """The shared IconButton plus the icons this app draws itself."""

    def _shape_extra(self, icon, dx, colour, k, w, P, line, poly, rect):
        if icon == "rotate":
            line(18, 9, 18, 18, 6, 18, 6, 6, 14, 6)
            poly(13, 3, 17.5, 6, 13, 9)
