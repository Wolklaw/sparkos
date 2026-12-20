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
    GlitchPanel, Toggle, Seek, MarkBase, IconButton as _IconButton, follow, style,
)


class Mark(MarkBase):
    """Spark Monitor's mark: a pulse line in a frame, split into channels."""

    # same 32-unit geometry as make_icons.py
    PULSE = (9, 17.5, 12.5, 17.5, 14.5, 12, 17.5, 21, 19.5, 15.5, 23, 15.5)

    def shape(self, offset, colour, k, width):
        ox, oy = offset[0] * k, offset[1] * k
        self.create_rectangle(6.5 * k + ox, 8.5 * k + oy, 25.5 * k + ox, 23.5 * k + oy,
                              outline=colour, width=width)
        pts = [v * k + (ox if i % 2 == 0 else oy) for i, v in enumerate(self.PULSE)]
        self.create_line(*pts, fill=colour, width=width, joinstyle="miter")


class IconButton(_IconButton):
    """The shared IconButton plus the icons this app draws itself."""

    def _shape_extra(self, icon, dx, colour, k, w, P, line, poly, rect):
        if icon == "rotate":
            line(18, 9, 18, 18, 6, 18, 6, 6, 14, 6)
            poly(13, 3, 17.5, 6, 13, 9)
