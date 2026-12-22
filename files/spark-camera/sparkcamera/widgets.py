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
    GlitchPanel, Toggle, IconButton as _IconButton, MarkBase, follow, style,
)


class Mark(MarkBase):
    """Spark Camera's mark: a camera body with a lens, split into channels. Same 32-unit
    geometry as make_icons.py."""

    BODY = (5.5, 10.5, 26.5, 25.5)
    TOP = (11.5, 7, 17.5, 10.5)
    LENS = (16, 18, 4.6)

    def shape(self, offset, colour, k, width):
        width = max(1, round(1.6 * k))
        fill_lens = colour == T["accent"]
        ox, oy = offset[0] * k, offset[1] * k
        x0, y0, x1, y1 = self.BODY
        self.create_rectangle(x0 * k + ox, y0 * k + oy, x1 * k + ox, y1 * k + oy,
                              outline=colour, width=width)
        x0, y0, x1, y1 = self.TOP
        self.create_rectangle(x0 * k + ox, y0 * k + oy, x1 * k + ox, y1 * k + oy,
                              outline=colour, width=width)
        cx, cy, r = self.LENS
        self.create_oval((cx - r) * k + ox, (cy - r) * k + oy, (cx + r) * k + ox,
                         (cy + r) * k + oy, outline=colour, width=width,
                         fill=colour if fill_lens else "")


class IconButton(_IconButton):
    """The shared IconButton plus the icons this app draws itself."""

    def _shape_extra(self, icon, dx, colour, k, w, P, line, poly, rect):
        if icon == "up":
            line(12, 19, 12, 6)
            line(7, 11, 12, 6, 17, 11)
        elif icon == "refresh":
            line(18, 12, 18, 18, 6, 18, 6, 6, 15, 6)
            poly(14, 3, 18.5, 6, 14, 9)
        elif icon == "open":
            line(13, 5, 19, 5, 19, 11)
            line(19, 5, 11, 13)
            line(16, 14, 16, 19, 5, 19, 5, 8, 10, 8)
        elif icon == "rotate":
            line(18, 9, 18, 18, 6, 18, 6, 6, 14, 6)
            poly(13, 3, 17.5, 6, 13, 9)
        elif icon == "rotate_ccw":
            line(6, 9, 6, 18, 18, 18, 18, 6, 10, 6)
            poly(11, 3, 6.5, 6, 11, 9)
        elif icon == "edit":
            # a crop mark: the two corner brackets every editor uses
            line(7, 3, 7, 17, 21, 17)
            line(3, 7, 17, 7, 17, 21)
        elif icon == "record":
            self.create_oval(*P(6, 6, 18, 18), fill=colour, outline="")
        elif icon == "stop":
            rect(6.5, 6.5, 17.5, 17.5)
        elif icon == "camera":
            rect(3.5, 8, 20.5, 19, fill=False)
            rect(8.5, 5, 14, 8)
            self.create_oval(*P(8.5, 10, 15.5, 17), outline=colour, width=w)
        elif icon == "mic":
            rect(9, 3.5, 15, 13.5, fill=False)
            line(6, 11, 6, 13, 9, 17, 15, 17, 18, 13, 18, 11)
            line(12, 17, 12, 21)
            line(8.5, 21, 15.5, 21)
        elif icon == "rename":
            line(5, 19, 5.8, 15, 16, 4.8, 19.2, 8, 9, 18.2, 5, 19)
            line(14, 7, 17, 10)


def style_tables(root: tk.Misc, font, heading_font, row_height: int) -> None:
    """The Treeview and scrollbar styles; the owner runs it through follow() so it is redone
    on every palette change."""
    from tkinter import ttk
    ttk_style = ttk.Style(root)
    try:
        ttk_style.theme_use('clam')
    except tk.TclError:
        pass
    ttk_style.configure("Spark.Treeview", background=T["panel"], fieldbackground=T["panel"],
                        foreground=T["text"], bordercolor=T["line"], lightcolor=T["panel"],
                        darkcolor=T["panel"], rowheight=row_height, font=font, borderwidth=0)
    ttk_style.map("Spark.Treeview", background=[("selected", T["hover"])],
                  foreground=[("selected", T["accent"])])
    ttk_style.configure("Spark.Treeview.Heading", background=T["panel2"], foreground=T["muted"],
                        bordercolor=T["line"], lightcolor=T["panel2"], darkcolor=T["panel2"],
                        font=heading_font, relief="flat", padding=(6, 4))
    ttk_style.map("Spark.Treeview.Heading", background=[("active", T["hover"])],
                  foreground=[("active", T["text"])])
    ttk_style.layout("Spark.Treeview", [("Spark.Treeview.treearea", {"sticky": "nswe"})])
    ttk_style.configure("Spark.Vertical.TScrollbar", background=T["panel2"], troughcolor=T["bg"],
                        bordercolor=T["bg"], arrowcolor=T["muted"], lightcolor=T["panel2"],
                        darkcolor=T["panel2"], gripcount=0)
    ttk_style.map("Spark.Vertical.TScrollbar", background=[("active", T["line2"])])


def make_table(parent: tk.Misc, columns, show: str = "tree headings"):
    """A styled Treeview in a frame, with a scrollbar. Returns (frame, tree)."""
    from tkinter import ttk
    frame = style(tk.Frame(parent, padx=1, pady=1), bg='line')
    tree = ttk.Treeview(frame, columns=columns, style="Spark.Treeview", show=show,
                        selectmode="browse")
    bar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview,
                        style="Spark.Vertical.TScrollbar")
    tree.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    tree.pack(side="left", fill="both", expand=True)

    def tags():
        tree.tag_configure("muted", foreground=T["muted"])
        tree.tag_configure("warn", foreground=T["gold"])
        tree.tag_configure("hint", foreground=T["gold"])
        tree.tag_configure("off", foreground=T["dim"])

    follow(tree, tags)
    return frame, tree


class Choice(tk.Frame):
    """A drop-down: the current choice on a flat button, a menu of the others under it."""

    def __init__(self, parent: tk.Misc, font, command: Callable[[str], None], width: int = 24):
        super().__init__(parent, padx=1, pady=1)
        self.command, self.font, self.enabled = command, font, True
        self.hovered = False
        self.items: List[Tuple[str, str]] = []
        self.value = ''
        self.label = tk.Label(self, text="", font=font, anchor="w", padx=8, pady=4,
                              cursor="hand2", takefocus=1, width=width)
        self.label.pack(fill="x")
        for seq, fn in (("<Enter>", lambda _e: self._paint(True)),
                        ("<Leave>", lambda _e: self._paint(False)),
                        ("<FocusIn>", lambda _e: self._paint(True)),
                        ("<FocusOut>", lambda _e: self._paint(False)),
                        ("<ButtonRelease-1>", self._open), ("<Return>", self._open),
                        ("<space>", self._open), ("<Down>", self._open)):
            self.label.bind(seq, fn)
        follow(self, self._colour)

    def _colour(self):
        """Colour the button from the palette, for the state it is in (on, hovered, off)."""
        hot = self.hovered and self.enabled
        self.label.configure(fg=T["text"] if self.enabled else T["dim"],
                             bg=T["hover"] if hot else T["panel"])
        self.configure(bg=T["accent"] if hot else T["line2"] if self.enabled else T["line"])

    def _paint(self, hover: bool):
        if not self.enabled:
            return
        self.hovered = hover
        self._colour()

    def set_items(self, items: List[Tuple[str, str]], value: str = '') -> None:
        """items: (text, value). The first one is picked when value isn't among them."""
        self.items = list(items)
        self.set(value if any(v == value for _t, v in items) else (items[0][1] if items else ''))

    def set(self, value: str, fire: bool = False) -> None:
        self.value = value
        text = next((t for t, v in self.items if v == value), "")
        if len(text) > 30:
            text = text[:29] + "…"
        self.label.config(text=(text + "  ▾") if text else "")
        if fire:
            self.command(value)

    def set_enabled(self, on: bool) -> None:
        self.enabled = on
        self.hovered = False
        self.label.config(cursor="hand2" if on else "arrow", takefocus=1 if on else 0)
        self._colour()

    def _open(self, event=None):
        if not self.enabled or not self.items:
            return "break"
        if event is not None and str(event.type) == 'ButtonRelease':
            if self.winfo_containing(event.x_root, event.y_root) is not self.label:
                return "break"
        menu = style(tk.Menu(self, tearoff=0, font=self.font, bd=1, relief="flat",
                             activeborderwidth=0),
                     bg='panel', fg='text', activebackground='hover', activeforeground='accent')
        for text, value in self.items:
            menu.add_command(label=("■ " if value == self.value else "   ") + text,
                             command=lambda v=value: self.set(v, fire=True))
        self.menu = menu
        try:
            menu.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self.winfo_height())
        finally:
            menu.grab_release()
        return "break"
