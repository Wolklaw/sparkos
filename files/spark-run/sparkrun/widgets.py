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


CHEVRON = (11, 12, 15, 16, 11, 20)


CURSOR = (17, 20, 22, 20)


class Mark(MarkBase):
    """Spark Run's mark: a run prompt (a chevron and a cursor) in a frame, split into
channels."""

    def shape(self, offset, colour, k, width):
        ox, oy = offset[0] * k, offset[1] * k
        self.create_rectangle(6.5 * k + ox, 8.5 * k + oy, 25.5 * k + ox, 23.5 * k + oy,
                              outline=colour, width=width)
        self.create_line(*[v * k + (ox if i % 2 == 0 else oy)
                           for i, v in enumerate(CHEVRON)], fill=colour, width=width,
                         capstyle="projecting", joinstyle="miter")
        self.create_line(CURSOR[0] * k + ox, CURSOR[1] * k + oy, CURSOR[2] * k + ox,
                         CURSOR[3] * k + oy, fill=colour, width=width,
                         capstyle="projecting")


class IconButton(_IconButton):
    """The shared IconButton plus the icons this app draws itself."""

    def _shape_extra(self, icon, dx, colour, k, w, P, line, poly, rect):
        if icon == "rotate":
            line(18, 9, 18, 18, 6, 18, 6, 6, 14, 6)
            poly(13, 3, 17.5, 6, 13, 9)
