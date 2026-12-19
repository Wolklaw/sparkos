"""Message boxes in the house style, in place of tkinter.messagebox.

Tk's own message boxes on Linux are drawn by Tk itself, in a style from the 1990s that matches
nothing else on the desktop. These take the same calls (showerror, showwarning, showinfo,
askyesno, askokcancel, with title, message, detail and parent), plus askname (a one-line text
prompt) and askbuttons (caller-named buttons), so a module only changes its import:
    from . import dialogs as messagebox

The one copy lives in files/spark-common/; vendor.sh copies it into each app's package.
Every colour comes live from shared_widgets.T and style(), so open dialogs follow theme and
glitch switches without reopening."""

import os
import tkinter as tk
import tkinter.font as tkfont
from typing import Iterable, List, Optional, Tuple

try:
    from .shared_widgets import T, style
except ImportError:
    from shared_widgets import T, style

MONO = ("Cascadia Mono", "Cascadia Code", "JetBrains Mono", "Hack", "Noto Sans Mono",
        "DejaVu Sans Mono", "Liberation Mono", "Consolas", "Courier New")
WORDS = {'en': {'ok': "OK", 'yes': "YES", 'no': "NO", 'cancel': "CANCEL",
                'error': "ERROR", 'warning': "WARNING", 'info': "NOTE", 'question': "QUESTION"},
         'fr': {'ok': "OK", 'yes': "OUI", 'no': "NON", 'cancel': "ANNULER",
                'error': "ERREUR", 'warning': "ATTENTION", 'info': "NOTE", 'question': "QUESTION"}}
_family: Optional[str] = None


def _lang() -> str:
    forced = os.environ.get('SPARK_LANG', '').strip().lower()[:2]
    if forced in WORDS:
        return forced
    for var in ('LC_ALL', 'LC_MESSAGES', 'LANG'):
        value = os.environ.get(var, '')
        if value:
            return 'fr' if value.lower().startswith('fr') else 'en'
    return 'en'


def _word(key: str) -> str:
    return WORDS[_lang()][key]


def _mono(root: tk.Misc) -> str:
    global _family
    if _family is None:
        try:
            have = {f.lower(): f for f in tkfont.families(root)}
            _family = next((have[f.lower()] for f in MONO if f.lower() in have), "TkFixedFont")
        except tk.TclError:
            _family = "TkFixedFont"
    return _family


def _owner(parent: Optional[tk.Misc]) -> tk.Misc:
    if parent is not None:
        try:
            return parent.winfo_toplevel()
        except tk.TclError:
            pass
    root = tk._default_root      # type: ignore[attr-defined]
    if root is None:
        root = tk.Tk()
        root.withdraw()
    return root


def _show(kind: str, title: str, message: str, buttons: List[Tuple[str, object, bool]],
          parent: Optional[tk.Misc], detail: str = '', cancel_value: object = None,
          field: Optional[str] = None, wait: bool = True) -> object:
    """buttons: (label, value, primary). Enter picks the primary one, Escape gives cancel_value.
    With field, a text box starts with that text and the primary button gives what was typed.
    With wait=False (for tests), returns the Toplevel without blocking."""
    owner = _owner(parent)
    colour_key = {'error': 'pink', 'warning': 'gold'}.get(kind, 'accent')
    family = _mono(owner)
    try:
        scale = max(1.0, owner.winfo_fpixels('1i') / 96)
    except tk.TclError:
        scale = 1.0

    def px(v: float) -> int:
        return int(round(v * scale))

    top = tk.Toplevel(owner)
    style(top, bg='line')
    top.withdraw()
    top.title(title or "")
    top.resizable(False, False)
    try:
        if owner.winfo_viewable():
            top.transient(owner)
    except tk.TclError:
        pass
    result: List[object] = [cancel_value]

    inner = tk.Frame(top)
    style(inner, bg='panel')
    inner.pack(fill="both", expand=True, padx=1, pady=1)

    bar = tk.Frame(inner, height=px(2))
    style(bar, bg=colour_key)
    bar.pack(fill="x")

    body = tk.Frame(inner)
    style(body, bg='panel')
    body.pack(fill="both", expand=True, padx=px(18), pady=(px(14), px(8)))

    kind_lbl = tk.Label(
        body,
        text="● " + _word(kind if kind in ('error', 'warning', 'info') else 'question'),
        font=(family, 7, "bold"), anchor="w",
    )
    style(kind_lbl, bg='panel', fg=colour_key)
    kind_lbl.pack(fill="x")

    if title:
        title_lbl = tk.Label(body, text=title, font=(family, 11, "bold"),
                             anchor="w", justify="left", wraplength=px(440))
        style(title_lbl, bg='panel', fg='text')
        title_lbl.pack(fill="x", pady=(px(4), 0))

    msg_lbl = tk.Label(body, text=message, font=(family, 9),
                       anchor="w", justify="left", wraplength=px(440))
    style(msg_lbl, bg='panel', fg='text')
    msg_lbl.pack(fill="x", pady=(px(8), 0))

    if detail:
        det_lbl = tk.Label(body, text=detail, font=(family, 8),
                           anchor="w", justify="left", wraplength=px(440))
        style(det_lbl, bg='panel', fg='muted')
        det_lbl.pack(fill="x", pady=(px(6), 0))

    entry = None
    if field is not None:
        edge = tk.Frame(body, padx=1, pady=1)
        style(edge, bg='line2')
        edge.pack(fill="x", pady=(px(10), 0))
        entry = tk.Entry(edge, font=(family, 9), relief="flat", highlightthickness=0)
        style(entry, bg='bg', fg='text', insertbackground='accent',
              selectbackground='line2', selectforeground='text')
        entry.pack(fill="x", ipady=px(3), padx=px(2))
        entry.insert(0, field)
        entry.select_range(0, "end")
        entry.focus_set()

    row = tk.Frame(inner)
    style(row, bg='panel')
    row.pack(fill="x", padx=px(18), pady=(px(6), px(14)))
    typed = object()

    def answer(value: object) -> None:
        result[0] = entry.get() if (value is typed and entry is not None) else value
        top.destroy()

    primary_value = cancel_value
    for label, value, primary in reversed(buttons):
        if primary and entry is not None:
            value = typed
        border = tk.Frame(row, padx=1, pady=1)
        button = tk.Label(border, text=label, font=(family, 8, "bold"),
                          padx=px(12), pady=px(4), cursor="hand2", takefocus=1)
        button.pack()
        border.pack(side="right", padx=(px(6), 0))

        hovered = [False]

        def paint(b=button, f=border, is_primary=primary, hov=hovered):
            try:
                if not b.winfo_exists():
                    T.off_change(paint)
                    return
            except tk.TclError:
                T.off_change(paint)
                return
            if hov[0]:
                b.config(bg=T['accent_hov'] if is_primary else T['hover'],
                         fg=T['on_accent'] if is_primary else T['text'])
                f.config(bg=T['ch_b'] if T.glitch else T['accent'])
            else:
                b.config(bg=T['accent'] if is_primary else T['bg'],
                         fg=T['on_accent'] if is_primary else T['text'])
                f.config(bg=T['accent'] if is_primary else T['line2'])

        T.on_change(paint)
        button.bind("<Destroy>",
                    lambda e, cb=paint, b=button: T.off_change(cb) if e.widget is b else None,
                    add='+')
        paint()

        def enter(_e, hov=hovered, cb=paint):
            hov[0] = True
            cb()

        def leave(_e, hov=hovered, cb=paint):
            hov[0] = False
            cb()

        button.bind("<Enter>", enter)
        button.bind("<Leave>", leave)
        button.bind("<FocusIn>", enter)
        button.bind("<FocusOut>", leave)
        button.bind("<ButtonRelease-1>", lambda _e, v=value: answer(v))
        button.bind("<space>", lambda _e, v=value: answer(v))
        if primary:
            primary_value = value
    top.bind("<Return>", lambda _e: answer(primary_value))
    top.bind("<KP_Enter>", lambda _e: answer(primary_value))
    top.bind("<Escape>", lambda _e: answer(cancel_value))
    top.protocol("WM_DELETE_WINDOW", lambda: answer(cancel_value))

    top._dialog_result = result  # type: ignore[attr-defined]
    top._dialog_entry = entry  # type: ignore[attr-defined]
    top._dialog_answer = answer  # type: ignore[attr-defined]
    top._dialog_primary = lambda: answer(primary_value)  # type: ignore[attr-defined]

    top.update_idletasks()
    try:
        if owner.winfo_viewable():
            x = owner.winfo_rootx() + (owner.winfo_width() - top.winfo_reqwidth()) // 2
            y = owner.winfo_rooty() + (owner.winfo_height() - top.winfo_reqheight()) // 3
        else:
            x = (top.winfo_screenwidth() - top.winfo_reqwidth()) // 2
            y = (top.winfo_screenheight() - top.winfo_reqheight()) // 3
        top.geometry(f"+{max(0, x)}+{max(0, y)}")
    except tk.TclError:
        pass
    top.deiconify()
    top.lift()
    if not wait:
        return top
    try:
        top.grab_set()
    except tk.TclError:
        pass
    top.focus_force()
    if entry is not None:
        entry.focus_set()
    owner.wait_window(top)
    return result[0]


def showerror(title: str = '', message: str = '', **kw) -> str:
    _show('error', title, message, [(_word('ok'), 'ok', True)], kw.get('parent'),
          kw.get('detail', ''), 'ok')
    return 'ok'


def showwarning(title: str = '', message: str = '', **kw) -> str:
    _show('warning', title, message, [(_word('ok'), 'ok', True)], kw.get('parent'),
          kw.get('detail', ''), 'ok')
    return 'ok'


def showinfo(title: str = '', message: str = '', **kw) -> str:
    _show('info', title, message, [(_word('ok'), 'ok', True)], kw.get('parent'),
          kw.get('detail', ''), 'ok')
    return 'ok'


def askyesno(title: str = '', message: str = '', **kw) -> bool:
    return bool(_show('question', title, message,
                      [(_word('no'), False, False), (_word('yes'), True, True)],
                      kw.get('parent'), kw.get('detail', ''), False))


def askokcancel(title: str = '', message: str = '', **kw) -> bool:
    return bool(_show('question', title, message,
                      [(_word('cancel'), False, False), (_word('ok'), True, True)],
                      kw.get('parent'), kw.get('detail', ''), False))


def askname(title: str = '', message: str = '', initial: str = '', **kw) -> Optional[str]:
    """A one-line text prompt. Gives the text, or None when cancelled."""
    if not initial and 'value' in kw:
        initial = kw['value']
    out = _show('question', title, message,
                [(_word('cancel'), None, False), (_word('ok'), None, True)],
                kw.get('parent'), kw.get('detail', ''), None, field=initial)
    return out if isinstance(out, str) else None


def askbuttons(title: str = '', message: str = '',
               buttons: Iterable[Tuple[str, object, bool]] = (),
               cancel_value: object = None, **kw) -> object:
    """A question whose buttons say what they do: (label, value, primary) each. Escape gives
    cancel_value."""
    return _show('question', title, message, list(buttons), kw.get('parent'),
                 kw.get('detail', ''), cancel_value)
