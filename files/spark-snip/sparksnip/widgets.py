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
    GlitchPanel, Toggle, MarkBase, follow, style,
)


class Mark(MarkBase):
    """Spark Snip's mark: viewfinder brackets around lines of text, split into channels."""

    def shape(self, offset, colour, k, width):
        s = self.size
        ox, oy = offset[0] * k, offset[1] * k
        inset, arm = 6.5 * k, 5.5 * k
        for cx, cy, dx, dy in ((inset, inset, 1, 1), (s - inset, inset, -1, 1),
                               (inset, s - inset, 1, -1), (s - inset, s - inset, -1, -1)):
            self.create_line(cx + ox, cy + dy * arm + oy, cx + ox, cy + oy,
                             cx + dx * arm + ox, cy + oy, fill=colour, width=width,
                             capstyle='projecting', joinstyle='miter')
        for y, length in ((12.6, 10.0), (16.0, 10.0), (19.4, 6.0)):
            self.create_line(11 * k + ox, y * k + oy, (11 + length) * k + ox,
                             y * k + oy, fill=colour, width=max(2, round(1.7 * k)),
                             capstyle='projecting')
