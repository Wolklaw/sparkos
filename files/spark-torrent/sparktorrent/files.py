"""Choosing files inside a torrent: a folder tree with a box on each line, a search, and a line
that says how much the choice needs against the free space on the drive.

Used twice: in the add box for a .torrent file, and on its own once a magnet link's file list
arrives (or whenever you press Files)."""

import tkinter as tk
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .core import free_space, human_size
from .text import t
from .widgets import T, GlitchText, WolkButton, make_table

ON, OFF, SOME = "[x]", "[ ]", "[-]"
SEARCH_MS = 250


def split(path: str) -> List[str]:
    return [p for p in path.replace('\\', '/').split('/') if p]


class FilePicker(tk.Frame):
    """files: (path, size) in torrent order. wanted/done: per file. on_change runs after each
    change, so the dialog around it can turn its Download button on or off."""

    def __init__(self, parent: tk.Misc, app, files: Sequence[Tuple[str, int]],
                 wanted: Sequence[bool], folder: str, done: Optional[Sequence[int]] = None,
                 on_change: Optional[Callable[[], None]] = None, rows: int = 12):
        super().__init__(parent, bg=parent.cget("bg"))
        self.app, self.files, self.folder = app, list(files), folder
        self.on = [bool(w) for w in wanted]
        self.done = list(done) if done else [0] * len(self.files)
        self.on_change = on_change
        self.free: Optional[int] = free_space(folder)
        self._search_job: Optional[str] = None
        px = app.px

        bar = tk.Frame(self, bg=self.cget("bg"))
        bar.pack(fill="x", pady=(0, px(6)))
        tk.Label(bar, text=t('files.search'), bg=self.cget("bg"), fg=T["muted"],
                 font=app.f_label).pack(side="left")
        self.query = tk.StringVar()
        self.entry = tk.Entry(bar, textvariable=self.query, bg=T["panel2"], fg=T["text"],
                              insertbackground=T["accent"], relief="flat", font=app.f_body,
                              highlightthickness=1, highlightbackground=T["line2"],
                              highlightcolor=T["accent"], width=28)
        self.entry.pack(side="left", padx=(px(8), px(10)), ipady=px(2))
        self.query.trace_add("write", lambda *_a: self._search_soon())
        WolkButton(bar, t('files.none'), lambda: self.set_shown(False), app.f_label,
                   padx=px(8), pady=px(2)).pack(side="right")
        WolkButton(bar, t('files.all'), lambda: self.set_shown(True), app.f_label,
                   padx=px(8), pady=px(2)).pack(side="right", padx=(0, px(6)))

        self.table, self.tree = make_table(self, ('size',), show="tree headings")
        self.tree.configure(height=rows)
        self.tree.heading('#0', text=t('files.col_name'), anchor="w")
        self.tree.heading('size', text=t('col.size'), anchor="e")
        self.tree.column('#0', width=px(420), stretch=True)
        self.tree.column('size', width=px(90), anchor="e", stretch=False)
        self.table.pack(fill="both", expand=True)
        self.tree.bind("<ButtonRelease-1>", self._click)
        self.tree.bind("<space>", lambda _e: self._toggle_focused() or "break")

        self.summary = tk.Label(self, text="", bg=self.cget("bg"), fg=T["muted"],
                                font=app.f_small, anchor="w", justify="left")
        self.summary.pack(fill="x", pady=(px(6), 0))

        # every folder: the files under it (at any depth), for its box and its size
        self.under: Dict[str, List[int]] = {}
        self.parents: List[List[str]] = []
        for i, (path, _size) in enumerate(self.files):
            parts = split(path)
            dirs = ['d/' + '/'.join(parts[:k]) for k in range(1, len(parts))]
            self.parents.append(dirs)
            for d in dirs:
                self.under.setdefault(d, []).append(i)
        self.shown: List[int] = []
        self._build(range(len(self.files)))
        self.update_summary()

    # ── the tree ──

    def _build(self, indices) -> None:
        tree = self.tree
        tree.delete(*tree.get_children())
        self.shown = list(indices)
        open_all = len(self.shown) <= 200 or bool(self.query.get().strip())
        for i in self.shown:
            parts = split(self.files[i][0])
            parent = ''
            for k, d in enumerate(self.parents[i]):
                if not tree.exists(d):
                    tree.insert(parent, 'end', iid=d, text=parts[k], open=open_all or k == 0,
                                values=(human_size(sum(self.files[j][1]
                                                       for j in self.under[d])),))
                parent = d
            tree.insert(parent, 'end', iid=f'f{i}', text=parts[-1] if parts else '?',
                        values=(human_size(self.files[i][1]),))
        self._mark_all()

    def _mark(self, i: int) -> None:
        iid = f'f{i}'
        if self.tree.exists(iid):
            self.tree.item(iid, text=f"{ON if self.on[i] else OFF} {split(self.files[i][0])[-1]}",
                           tags=() if self.on[i] else ('muted',))

    def _mark_dir(self, d: str) -> None:
        if not self.tree.exists(d):
            return
        n = sum(1 for j in self.under[d] if self.on[j])
        box = ON if n == len(self.under[d]) else OFF if n == 0 else SOME
        self.tree.item(d, text=f"{box} {d.rsplit('/', 1)[-1]}", tags=() if n else ('muted',))

    def _mark_all(self) -> None:
        for i in self.shown:
            self._mark(i)
        for d in self.under:
            self._mark_dir(d)

    def _set(self, indices: Sequence[int], value: bool) -> None:
        dirs = set()
        for i in indices:
            self.on[i] = value
            self._mark(i)
            dirs.update(self.parents[i])
        for d in dirs:
            self._mark_dir(d)
        self.update_summary()

    def toggle(self, iid: str) -> None:
        if iid.startswith('f'):
            i = int(iid[1:])
            self._set([i], not self.on[i])
        elif iid in self.under:
            shown = set(self.shown)
            files = [j for j in self.under[iid] if j in shown]
            self._set(files, not all(self.on[j] for j in files))

    def set_shown(self, value: bool) -> None:
        """All / None: every file the search shows (all of them when the search is empty)."""
        self._set(self.shown, value)

    def _click(self, event) -> None:
        if self.tree.identify_region(event.x, event.y) not in ('tree', 'cell'):
            return
        if 'indicator' in self.tree.identify_element(event.x, event.y):
            return                                       # the arrow opens the folder
        iid = self.tree.identify_row(event.y)
        if iid:
            self.toggle(iid)

    def _toggle_focused(self) -> None:
        iid = self.tree.focus()
        if iid:
            self.toggle(iid)

    def _search_soon(self) -> None:
        if self._search_job is not None:
            self.after_cancel(self._search_job)
        self._search_job = self.after(SEARCH_MS, self._search)

    def _search(self) -> None:
        self._search_job = None
        words = self.query.get().lower().split()
        self._build(i for i, (path, _s) in enumerate(self.files)
                    if all(w in path.lower() for w in words))

    # ── what it adds up to ──

    def wanted(self) -> List[int]:
        return [i for i, on in enumerate(self.on) if on]

    def needed(self) -> int:
        """Bytes the chosen files still need on the drive."""
        return sum(max(0, self.files[i][1] - self.done[i]) for i in self.wanted())

    def fits(self) -> bool:
        return self.free is None or self.needed() <= self.free

    def ok(self) -> bool:
        return bool(self.wanted()) and self.fits()

    def set_folder(self, folder: str) -> None:
        self.folder, self.free = folder, free_space(folder)
        self.update_summary()

    def update_summary(self) -> None:
        chosen = self.wanted()
        size = sum(self.files[i][1] for i in chosen)
        text = t('files.summary', n=len(chosen), total=len(self.files), size=human_size(size))
        if self.free is not None:
            text += "  ·  " + t('files.free', free=human_size(self.free))
        colour = T["muted"]
        if not chosen:
            text, colour = t('files.nothing'), T["gold"]
        elif not self.fits():
            text = t('files.too_big', size=human_size(self.needed()),
                     free=human_size(self.free or 0))
            colour = T["pink"]
        self.summary.config(text=text, fg=colour)
        if self.on_change:
            self.on_change()


class FilesBox:
    """The picker on its own, for a download already in the list. Returns the chosen file
    numbers, or None for Cancel."""

    def __init__(self, app, name: str, files, folder: str, first: bool):
        self.app, self.result = app, None
        px = app.px
        top = self.top = tk.Toplevel(app.root, bg=T["line"])
        top.withdraw()
        top.title(t('files.title'))
        top.transient(app.root)
        top.minsize(px(560), px(360))
        inner = tk.Frame(top, bg=T["panel"])
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        tk.Frame(inner, bg=T["accent"], height=px(2)).pack(fill="x")
        body = tk.Frame(inner, bg=T["panel"])
        body.pack(fill="both", expand=True, padx=px(18), pady=(px(14), px(8)))
        self.heading = GlitchText(body, t('files.heading'), app.f_title, T["panel"])
        self.heading.pack(anchor="w")
        tk.Label(body, text=name, bg=T["panel"], fg=T["text"], font=app.f_body, anchor="w",
                 justify="left", wraplength=px(560)).pack(fill="x", pady=(px(6), 0))
        tk.Label(body, text=t('files.body_first' if first else 'files.body'), bg=T["panel"],
                 fg=T["dim"], font=app.f_small, anchor="w", justify="left",
                 wraplength=px(560)).pack(fill="x", pady=(px(2), px(10)))
        row = tk.Frame(inner, bg=T["panel"])
        row.pack(side="bottom", fill="x", padx=px(18), pady=(px(4), px(14)))
        self.b_ok = WolkButton(row, t('add.ok' if first else 'files.save'), self.ok,
                               app.f_label, variant="primary", padx=px(12), pady=px(4))
        self.b_ok.pack(side="right")
        WolkButton(row, t('add.cancel'), self.cancel, app.f_label,
                   padx=px(12), pady=px(4)).pack(side="right", padx=(0, px(6)))
        self.picker = FilePicker(body, app, [(f.path, f.size) for f in files],
                                 [True for _f in files] if first else [f.wanted for f in files],
                                 folder, [f.done for f in files], self._changed)
        self.picker.pack(fill="both", expand=True)
        self._changed()
        top.bind("<Escape>", lambda _e: self.cancel())
        top.protocol("WM_DELETE_WINDOW", self.cancel)

    def _changed(self):
        if hasattr(self, 'picker'):   # the picker calls this once while it is being built
            self.b_ok.set_enabled(self.picker.ok())

    def ok(self):
        if not self.picker.ok():
            self.app.glitch.now(self.heading, strong=True)
            return
        self.result = self.picker.wanted()
        self.top.destroy()

    def cancel(self):
        self.result = None
        self.top.destroy()

    @classmethod
    def run(cls, app, name: str, files, folder: str, first: bool) -> Optional[List[int]]:
        box = cls(app, name, files, folder, first)
        box._changed()
        from .app import centre
        centre(box.top, app.root)
        box.top.deiconify()
        box.top.lift()
        try:
            box.top.grab_set()
        except tk.TclError:
            pass
        box.picker.entry.focus_set()
        app.glitch.now(box.heading)
        app.root.wait_window(box.top)
        return box.result
