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
    GlitchPanel, Toggle, MarkBase, IconButton as _IconButton,
)


class Mark(MarkBase):
    """Spark Games' mark: a gamepad (body, d-pad, two buttons), split into channels."""

    def shape(self, offset, colour, k, width):
        ox, oy = offset[0] * k, offset[1] * k

        def r(x0, y0, x1, y1):
            return x0 * k + ox, y0 * k + oy, x1 * k + ox, y1 * k + oy

        self.create_rectangle(*r(5.5, 10.5, 26.5, 22.5), outline=colour, width=width)
        self.create_rectangle(*r(8.5, 15.2, 14.5, 17.8), fill=colour, outline="")
        self.create_rectangle(*r(10.2, 13.5, 12.8, 19.5), fill=colour, outline="")
        self.create_rectangle(*r(18.6, 13.4, 21.2, 16.0), fill=colour, outline="")
        self.create_rectangle(*r(21.8, 17.0, 24.4, 19.6), fill=colour, outline="")


class IconButton(_IconButton):
    """The shared IconButton plus the icons this app draws itself."""

    def _shape_extra(self, icon, dx, colour, k, w, P, line, poly, rect):
        if icon == "rotate":
            line(18, 9, 18, 18, 6, 18, 6, 6, 14, 6)
            poly(13, 3, 17.5, 6, 13, 9)
        elif icon == "grid":
            for x, y in ((5, 5), (13, 5), (5, 13), (13, 13)):
                rect(x, y, x + 6, y + 6)
        elif icon == "list":
            for y in (6, 11, 16):
                rect(4, y, 6.5, y + 2.5)
                rect(9, y, 20, y + 2.5)
        elif icon == "search":
            rect(4.5, 4.5, 14.5, 14.5, fill=False)
            line(14.5, 14.5, 20, 20)
        elif icon == "add":
            line(5, 12, 19, 12)
            line(12, 5, 12, 19)
        elif icon == "settings":
            for y, x in ((7, 15), (12, 8), (17, 13)):
                line(4, y, 20, y)
                rect(x - 1.8, y - 2.4, x + 1.8, y + 2.4)
        elif icon == "rescan":
            line(18, 9, 18, 18, 6, 18, 6, 6, 14, 6)
            poly(13, 3, 17.5, 6, 13, 9)
        elif icon == "copy":
            rect(8, 8, 19, 19, fill=False)
            line(5, 15, 5, 5, 15, 5)


class ScrollBar(tk.Canvas):
    """A thin flat scrollbar in the house style; drag it or click the track.
    (From Spark Media's library.py.)"""

    def __init__(self, parent: tk.Misc, target: tk.Canvas, width: int):
        super().__init__(parent, width=width, highlightthickness=0, bd=0)
        style(self, bg='bg')
        self.target, self.first, self.last = target, 0.0, 1.0
        self._grab: Optional[float] = None
        self.bind("<Configure>", lambda _e: self.draw())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", lambda _e: setattr(self, '_grab', None))
        follow(self, self.draw)         # draw() reads T, so a switch redraws it

    def set(self, first, last):
        self.first, self.last = float(first), float(last)
        self.draw()

    def draw(self):
        self.delete("all")
        if self.last - self.first >= 0.999:
            return
        h, w = self.winfo_height(), int(self.cget("width"))
        y0, y1 = self.first * h, max(self.first * h + 12, self.last * h)
        self.create_rectangle(1, y0, w - 1, y1, fill=T["line2"], outline="")

    def _press(self, event):
        h = max(1, self.winfo_height())
        pos = event.y / h
        if self.first <= pos <= self.last:
            self._grab = pos - self.first
        else:
            self._grab = (self.last - self.first) / 2
            self._drag(event)

    def _drag(self, event):
        if self._grab is None:
            return
        h = max(1, self.winfo_height())
        self.target.yview_moveto(max(0.0, event.y / h - self._grab))
