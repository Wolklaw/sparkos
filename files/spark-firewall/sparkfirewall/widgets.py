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
    """Spark Firewall's mark: a shield with a seam down the middle, split into channels."""

    # same 32-unit geometry as make_icons.py
    SHIELD = ((16, 6), (25, 9.5), (25, 16.5), (16, 26), (7, 16.5), (7, 9.5))
    SEAM = (16, 10.5, 16, 21)

    def shape(self, offset, colour, k, width):
        ox, oy = offset[0] * k, offset[1] * k
        points = [c for x, y in self.SHIELD for c in (x * k + ox, y * k + oy)]
        self.create_polygon(points, outline=colour, fill="", width=width)
        sx0, sy0, sx1, sy1 = self.SEAM
        self.create_line(sx0 * k + ox, sy0 * k + oy, sx1 * k + ox, sy1 * k + oy,
                         fill=colour, width=width)


class IconButton(_IconButton):
    """The shared IconButton plus the icons this app draws itself."""

    def _shape_extra(self, icon, dx, colour, k, w, P, line, poly, rect):
        if icon == "rotate":
            line(18, 9, 18, 18, 6, 18, 6, 6, 14, 6)
            poly(13, 3, 17.5, 6, 13, 9)
