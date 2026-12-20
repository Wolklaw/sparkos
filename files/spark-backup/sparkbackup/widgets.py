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
    """Spark Backup's mark: three stacked layers (snapshots) in a frame, split into channels."""

    # same 32-unit geometry as make_icons.py
    LINES = (((6, 12), (16, 7), (26, 12), (16, 17), (6, 12)),
             ((6, 17), (16, 22), (26, 17)),
             ((6, 22), (16, 27), (26, 22)))

    def shape(self, offset, colour, k, width):
        ox, oy = offset[0] * k, offset[1] * k
        for points in self.LINES:
            flat = [v for x, y in points for v in (x * k + ox, y * k + oy)]
            self.create_line(*flat, fill=colour, width=width)


class IconButton(_IconButton):
    """The shared IconButton plus the icons this app draws itself."""

    def _shape_extra(self, icon, dx, colour, k, w, P, line, poly, rect):
        if icon == "rotate":
            line(18, 9, 18, 18, 6, 18, 6, 6, 14, 6)
            poly(13, 3, 17.5, 6, 13, 9)
