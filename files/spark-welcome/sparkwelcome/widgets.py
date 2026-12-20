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
    GlitchPanel, MarkBase, IconButton as _IconButton, style, bg_key,
)


class Mark(MarkBase):
    """Spark Welcome's mark: an arrow going in through an open frame, split into channels."""

    def shape(self, offset, colour, k, width):
        ox, oy = offset[0] * k, offset[1] * k
        self.create_line(16.5 * k + ox, 11 * k + oy, 16.5 * k + ox, 7.5 * k + oy,
                         25.5 * k + ox, 7.5 * k + oy, 25.5 * k + ox, 24.5 * k + oy,
                         16.5 * k + ox, 24.5 * k + oy, 16.5 * k + ox, 21 * k + oy,
                         fill=colour, width=width, capstyle="projecting", joinstyle="miter")
        self.create_rectangle(5 * k + ox, 14.8 * k + oy, 15 * k + ox, 17.2 * k + oy,
                              fill=colour, outline="")
        self.create_polygon(14 * k + ox, 11.5 * k + oy, 14 * k + ox, 20.5 * k + oy,
                            21 * k + ox, 16 * k + oy, fill=colour, outline="")


class Toggle(tk.Frame):
    """A tick box that looks clickable: a drawn box (empty when off, filled with a check mark
    when on) and its text, inside a bordered chip. On hover and focus the chip lights up and its
    edges split into the two channels, like WolkButton. Click, Return or Space flips it."""

    def __init__(self, parent: tk.Misc, text: str, value: bool,
                 command: Callable[[bool], None], font):
        self.pbg = bg_key(parent)       # a palette key: the colour behind the chip
        super().__init__(parent)
        style(self, bg=self.pbg)
        self.text, self.value, self.command = text, value, command
        self.enabled, self.hover = True, False
        f = font if isinstance(font, tkfont.Font) else tkfont.Font(root=parent, font=font)
        self.size = max(12, int(f.metrics("linespace") * 0.85))
        self.lbar = style(tk.Frame(self, width=3), bg=self.pbg)
        self.rbar = style(tk.Frame(self, width=3), bg=self.pbg)
        self.lbar.pack(side="left", fill="y")
        self.rbar.pack(side="right", fill="y")
        self.edge = tk.Frame(self, padx=1, pady=1)
        self.edge.pack(side="left", fill="both", expand=True)
        self.body = tk.Frame(self.edge, padx=8, pady=4, cursor="hand2")
        self.body.pack(fill="both", expand=True)
        self.box = tk.Canvas(self.body, width=self.size, height=self.size, highlightthickness=0,
                             bd=0, cursor="hand2")
        self.box.pack(side="left")
        self.label = tk.Label(self.body, text=text, font=font, padx=0, pady=0, cursor="hand2",
                              takefocus=1, highlightthickness=0, anchor="w", justify="left")
        self.label.pack(side="left", padx=(8, 0), fill="x", expand=True)
        self.parts = (self, self.lbar, self.rbar, self.edge, self.body, self.box, self.label)
        for widget in self.parts:
            widget.bind("<Enter>", self._enter)
            widget.bind("<Leave>", self._leave)
            widget.bind("<ButtonRelease-1>", self._click)
        self.label.bind("<FocusIn>", self._enter)
        self.label.bind("<FocusOut>", self._leave)
        self.label.bind("<Return>", self._click)
        self.label.bind("<space>", self._click)
        T.on_change(self._restyle)      # the tick is drawn with the current palette
        self.bind("<Destroy>", lambda e: T.off_change(self._restyle) if e.widget is self else None,
                  add="+")
        self._paint()

    def _restyle(self):
        self._paint(self.hover)

    def _enter(self, _e=None):
        self._paint(hover=True)

    def _leave(self, _e=None):
        self._paint(hover=False)

    def _click(self, event=None):
        if event is not None and str(event.type) == "ButtonRelease":
            under = self.winfo_containing(event.x_root, event.y_root)
            if under not in self.parts:
                return
        if self.enabled:
            self.set(not self.value, fire=True)

    def _paint(self, hover: bool = False):
        self.hover = hover and self.enabled
        on, live = self.value, self.enabled
        body = 'hover' if self.hover else 'panel2'
        if not live:
            body, edge, mark, text = 'panel', 'line', 'dim', 'dim'
        else:
            edge = 'accent' if (on or self.hover) else 'line2'
            mark = 'accent' if (on or self.hover) else 'muted'
            text = 'accent' if on else 'text'
        slip = self.hover and T.glitch
        style(self.lbar, bg='ch_a' if slip else self.pbg)
        style(self.rbar, bg='ch_b' if slip else self.pbg)
        style(self.edge, bg=edge)
        style(self.body, bg=body)
        self.body.config(cursor="hand2" if live else "arrow")
        style(self.label, bg=body, fg=text)
        self.label.config(cursor="hand2" if live else "arrow", takefocus=1 if live else 0)
        style(self.box, bg=body)
        self.box.config(cursor="hand2" if live else "arrow")
        c, s = self.box, self.size
        c.delete("all")
        if on and live:
            c.create_rectangle(0, 0, s - 1, s - 1, fill=T["accent"], outline=T["accent"])
            w = max(2, s // 6)
            c.create_line(s * 0.22, s * 0.52, s * 0.42, s * 0.72, s * 0.78, s * 0.28,
                          fill=T["on_accent"], width=w, capstyle="projecting",
                          joinstyle="miter")
        else:
            c.create_rectangle(1, 1, s - 2, s - 2, outline=T[mark], width=2)

    def set(self, value: bool, fire: bool = False):
        self.value = value
        self._paint(self.hover)
        if fire:
            self.command(value)

    def set_enabled(self, on: bool):
        self.enabled = on
        self._paint()


class IconButton(_IconButton):
    """The shared IconButton plus the icons this app draws itself."""

    def _shape_extra(self, icon, dx, colour, k, w, P, line, poly, rect):
        if icon == "rotate":
            line(18, 9, 18, 18, 6, 18, 6, 6, 14, 6)
            poly(13, 3, 17.5, 6, 13, 9)
