"""Pieces of interface in the house style, built on widgets.py: a drop-down, a slider, rows,
a text field, and the little dialog frame."""

from typing import Callable, List, Optional, Sequence, Tuple

import tkinter as tk

from .widgets import WolkButton, style


def menu(root: tk.Misc, font) -> tk.Menu:
    return style(tk.Menu(root, tearoff=0, bd=1,
                   relief='flat', font=font, activeborderwidth=0),
                 bg='panel', fg='text', activebackground='hover', activeforeground='accent',
                 disabledforeground='dim')


def entry(parent: tk.Misc, font, width: int = 30, show: str = '') -> tk.Entry:
    return style(tk.Entry(parent, font=font, width=width, show=show, relief='flat', bd=0,
                          highlightthickness=1),
                 bg='out_bg', fg='text', insertbackground='accent', selectbackground='line2',
                 selectforeground='text', highlightbackground='line', highlightcolor='accent')


class Choice(tk.Frame):
    """A drop-down: the current choice in a sharp box; click opens the list."""

    def __init__(self, parent: tk.Misc, options: Sequence[Tuple[str, str]], value: str,
                 command: Callable[[str], None], font, width: int = 28, bg: str = 'panel'):
        super().__init__(parent, padx=1, pady=1)
        style(self, bg='line2')
        self.options, self.value, self.command, self.font = list(options), value, command, font
        self.label = style(tk.Label(self, font=font, anchor='w',
                              padx=8, pady=4, width=width, cursor='hand2', takefocus=1),
                           bg='panel2', fg='text')
        self.label.pack(fill='x')
        for seq in ('<ButtonRelease-1>', '<Return>', '<space>', '<Down>'):
            self.label.bind(seq, self.open)
        self.label.bind('<Enter>', lambda _e: style(self, bg='accent'))
        self.label.bind('<Leave>', lambda _e: style(self, bg='line2'))
        self.paint()

    def paint(self):
        text = next((t for t, v in self.options if v == self.value), self.value or '')
        self.label.config(text=f"{text}  ▾")

    def open(self, _e=None):
        m = menu(self, self.font)
        for text, val in self.options:
            m.add_command(label=text, command=lambda v=val: self.set(v, fire=True))
        m.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self.winfo_height())

    def set(self, value: str, fire: bool = False):
        self.value = value
        self.paint()
        if fire:
            self.command(value)

    def set_options(self, options: Sequence[Tuple[str, str]], value: str):
        self.options = list(options)
        self.set(value)


class Slider(tk.Scale):
    """A flat horizontal slider; the command fires when the knob is let go (and on a click)."""

    def __init__(self, parent: tk.Misc, command: Callable[[float], None], low: float = 0,
                 high: float = 100, length: int = 260, bg: str = 'panel'):
        super().__init__(parent, from_=low, to=high, orient='horizontal', showvalue=False,
                         length=length, highlightthickness=0,
                         bd=0, sliderrelief='flat', width=12, sliderlength=14, takefocus=1)
        style(self, bg=bg, fg='text', troughcolor='out_bg', activebackground='accent_hov')
        self._cmd = command
        self.bind('<ButtonRelease-1>', lambda _e: command(float(self.get())))
        self.bind('<KeyRelease-Left>', lambda _e: command(float(self.get())))
        self.bind('<KeyRelease-Right>', lambda _e: command(float(self.get())))

    def put(self, value: float):
        self.set(value)


def label(parent: tk.Misc, text: str, font, fg: str = 'text', bg: str = 'panel',
          **kw) -> tk.Label:
    """fg and bg are palette keys."""
    return style(tk.Label(parent, text=text, font=font, anchor='w', justify='left', **kw),
                 fg=fg, bg=bg)


def rule(parent: tk.Misc, colour: str = 'line') -> tk.Frame:
    return style(tk.Frame(parent, height=1), bg=colour)


class Dialog(tk.Toplevel):
    """A small window in the house look with a message, an optional field and two buttons."""

    def __init__(self, app, title: str, message: str, ok: str, cancel: str = '',
                 field: Optional[str] = None, secret: bool = False,
                 on_ok: Optional[Callable[[str], None]] = None):
        super().__init__(app.root, padx=1, pady=1)
        style(self, bg='line2')
        self.title(title)
        self.on_ok = on_ok
        self.transient(app.root)
        body = style(tk.Frame(self, padx=18, pady=14), bg='panel')
        body.pack()
        label(body, title.upper(), app.font(9), fg='muted').pack(anchor='w')
        label(body, message, app.font(10), wraplength=380).pack(anchor='w', pady=(6, 8))
        self.entry = None
        if field is not None:
            self.entry = entry(body, app.font(10), 36, show='•' if secret else '')
            self.entry.insert(0, field)
            self.entry.pack(fill='x', pady=(0, 10))
            self.entry.focus_set()
            self.entry.bind('<Return>', lambda _e: self.accept())
        row = style(tk.Frame(body), bg='panel')
        row.pack(anchor='e')
        if cancel:
            WolkButton(row, cancel, self.destroy, app.font(9), 'ghost').pack(side='left', padx=4)
        WolkButton(row, ok, self.accept, app.font(9), 'primary').pack(side='left', padx=4)
        self.bind('<Escape>', lambda _e: self.destroy())
        self.update_idletasks()
        x = app.root.winfo_rootx() + (app.root.winfo_width() - self.winfo_reqwidth()) // 2
        y = app.root.winfo_rooty() + (app.root.winfo_height() - self.winfo_reqheight()) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def accept(self):
        value = self.entry.get() if self.entry is not None else ''
        self.destroy()
        if self.on_ok:
            self.on_ok(value)
