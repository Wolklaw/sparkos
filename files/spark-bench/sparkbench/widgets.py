"""The Wolklaw look for Tk: BotWatch's app palette, mono type, sharp corners, and one recurring
fault, the magenta and cyan channels slipping out of register.

Most of it is shared: files/spark-common/shared_widgets.py (vendor.sh copies it in as
shared_widgets.py). What is here is only what this app has of its own."""

import random
from typing import Any, Callable, List, Optional, Tuple
import tkinter as tk
import tkinter.font as tkfont
from .shared_widgets import (  # noqa: F401
    T, bg_key, follow, style, MONO_FAMILIES, pick_mono, mix, Glitch, GlitchText, WolkButton, Segmented, Strip,
    GlitchPanel, Toggle, MarkBase, IconButton as _IconButton,
)


class Mark(MarkBase):
    """Spark Bench's mark: a frame-time trace with one spike, in a frame, split into channels."""

    # same 32-unit geometry as make_icons.py
    FRAME = (4.5, 6.5, 27.5, 25.5)
    TRACE = (7, 20, 11, 20, 13.5, 11, 16, 20, 20, 20, 22, 16.5, 24, 20, 25.5, 20)

    def shape(self, offset, colour, k, width):
        ox, oy = offset[0] * k, offset[1] * k
        x0, y0, x1, y1 = self.FRAME
        self.create_rectangle(x0 * k + ox, y0 * k + oy, x1 * k + ox, y1 * k + oy,
                              outline=colour, width=max(1, width // 2))
        pts = [v * k + (ox if i % 2 == 0 else oy) for i, v in enumerate(self.TRACE)]
        self.create_line(*pts, fill=colour, width=width, joinstyle="miter")


class IconButton(_IconButton):
    """The shared IconButton plus the icons this app draws itself."""

    def _shape_extra(self, icon, dx, colour, k, w, P, line, poly, rect):
        if icon == "rotate":
            line(18, 9, 18, 18, 6, 18, 6, 6, 14, 6)
            poly(13, 3, 17.5, 6, 13, 9)
