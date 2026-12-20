"""The Spark Torrent window: the list of downloads, the add box, and the settings."""

import os
import queue
import shutil
import subprocess
import tkinter as tk
import tkinter.font as tkfont
from typing import Callable, Dict, List, Optional, Tuple

from . import APP_CLASS, APP_NAME, core, dialogs, links
from . import pickdialog as filedialog
from .core import (PORT, eta, home_short, human_rate, human_size, log, pct, ratio_text,
                   reduced_motion, save_folder)
from .engine import BadTorrent, Engine, Peek, Snapshot, TorrentFile
from .files import FilePicker, FilesBox
from .text import t
from .widgets import (T, bg_key, style, Glitch, GlitchPanel, GlitchText, Mark, Segmented, Strip,
                      Toggle, WolkButton, make_table, pick_mono, style_tables)

TICK_MS = 1000
QUEUE_MS = 200
COLUMNS = ('name', 'size', 'progress', 'status', 'down', 'up', 'eta', 'ratio', 'peers')
WIDTHS = {'name': 300, 'size': 80, 'progress': 64, 'status': 130, 'down': 84, 'up': 84,
          'eta': 70, 'ratio': 56, 'peers': 64}
STATE_TAG = {'error': 'bad', 'paused': 'muted', 'done': 'good', 'seeding': 'good',
             'checking': 'warn', 'metadata': 'warn', 'choose': 'warn', 'downloading': ''}
ACTIVE = ('downloading', 'metadata', 'seeding', 'checking')


def launch(argv: List[str]) -> bool:
    """Start a program without waiting for it."""
    try:
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except OSError as exc:
        log.warning("couldn't start %s: %s", argv[0], exc)
        return False


def show_command(path: str, is_file: bool) -> List[str]:
    """Spark Files with the file selected (or the folder open); the desktop's opener otherwise."""
    spark_files = shutil.which('spark-files')
    if spark_files:
        return [spark_files, '--select', path] if is_file else [spark_files, path]
    return ['xdg-open', os.path.dirname(path) if is_file else path]


def short(name: str, n: int = 40) -> str:
    return name if len(name) <= n else name[:n - 1] + '…'


def centre(top: tk.Toplevel, root: tk.Misc) -> None:
    """Put a box over the middle of the window, a little above centre."""
    top.update_idletasks()
    try:
        x = root.winfo_rootx() + (root.winfo_width() - top.winfo_reqwidth()) // 2
        y = root.winfo_rooty() + (root.winfo_height() - top.winfo_reqheight()) // 3
        top.geometry(f"+{max(0, x)}+{max(0, y)}")
    except tk.TclError:
        pass


Choice = Tuple[str, Optional[List[int]]]      # (folder, file numbers or None for all)


class App:
    def __init__(self, items: Optional[List[str]] = None, engine: Optional[Engine] = None,
                 opener: Callable[[List[str]], bool] = launch,
                 confirm_add: Optional[Callable[['App', Peek, str], Optional[Choice]]] = None,
                 pick_files: Optional[Callable[..., Optional[List[int]]]] = None,
                 ask: Optional[Callable[..., bool]] = None,
                 tell: Optional[Callable[..., object]] = None,
                 error: Optional[Callable[..., object]] = None,
                 clipboard: Optional[Callable[[], str]] = None,
                 inbox: 'Optional[queue.Queue[List[str]]]' = None):
        # the dialogs can be swapped (the tests answer them; nothing modal blocks a test)
        self.opener = opener
        self.confirm_add = confirm_add or AddBox.run
        self.pick_files = pick_files or FilesBox.run
        self.ask = ask or dialogs.askyesno
        self.tell = tell or dialogs.showinfo
        self.error = error or dialogs.showerror
        self.settings = core.load_settings()
        self.engine = engine or Engine(core.data_dir(), self.settings)
        self.inbox: 'queue.Queue[List[str]]' = inbox or queue.Queue()
        self.closed = False
        self.rows: Dict[str, Snapshot] = {}
        self.to_choose: List[str] = []        # magnet links whose file list came in
        self.picking = False

        self.root = tk.Tk(className=APP_CLASS)
        T.watch(self.root)
        self.root.report_callback_exception = self._report
        self.root.withdraw()
        self.root.title(APP_NAME)
        style(self.root, bg='bg')
        self.clipboard = clipboard or self._clipboard
        try:
            self.scale = max(1.0, self.root.winfo_fpixels('1i') / 96)
        except tk.TclError:
            self.scale = 1.0
        self.root.geometry(f"{self.px(1100)}x{self.px(600)}")
        self.root.minsize(self.px(860), self.px(440))
        family = pick_mono(self.root)
        self.f_body = tkfont.Font(root=self.root, family=family, size=9)
        self.f_small = tkfont.Font(root=self.root, family=family, size=8)
        self.f_label = tkfont.Font(root=self.root, family=family, size=7, weight="bold")
        self.f_title = tkfont.Font(root=self.root, family=family, size=11, weight="bold")
        self.f_head = tkfont.Font(root=self.root, family=family, size=15, weight="bold")
        self.f_brand = tkfont.Font(root=self.root, family=family, size=10, weight="bold")
        style_tables(self.root, self.f_body, self.f_label, self.px(24))
        self.glitch = Glitch(self.root, not reduced_motion())

        self._header()
        self.body = style(tk.Frame(self.root), bg='bg')
        self.body.pack(fill="both", expand=True)
        self.list_screen = ListScreen(self)
        self.settings_screen = SettingsScreen(self)
        self.screen: Optional[tk.Frame] = None
        self.show(self.list_screen)

        self.root.protocol("WM_DELETE_WINDOW", self.close)
        for seq in ("<Control-q>", "<Control-w>"):
            self.root.bind(seq, lambda _e: self.close())
        self.root.bind("<Control-o>", lambda _e: self.open_file())
        self.root.bind("<Control-v>", lambda _e: self.paste())
        self.root.bind("<Delete>", lambda _e: self.list_screen.remove_selected())
        self.root.bind("<Escape>", lambda _e: self.show(self.list_screen))
        self.root.deiconify()
        self.glitch.add(self.title, self.mark, self.strip)
        self.refresh()
        self.timers = {'tick': self.root.after(TICK_MS, self._tick),
                       'inbox': self.root.after(QUEUE_MS, self._poll_inbox)}
        self.to_choose = [tid for tid in self.engine.handles if self.engine.needs_choice(tid)]
        if self.to_choose:
            self.root.after_idle(self.choose_next)
        if items:
            self.root.after_idle(lambda: self.add_items(items))

    @staticmethod
    def _report(exc, value, tb):
        """A button or timer failed: into the log, so it can be found later."""
        log.error("in the window", exc_info=(exc, value, tb))

    def px(self, v: float) -> int:
        return int(round(v * self.scale))

    # ── header ──

    def _header(self):
        bar = style(tk.Frame(self.root), bg='bg')
        bar.pack(fill="x", padx=self.px(14), pady=(self.px(10), self.px(6)))
        self.mark = Mark(bar, self.px(26), 'bg')
        self.mark.pack(side="left")
        self.title = GlitchText(bar, APP_NAME.upper(), self.f_brand, 'bg')
        self.title.pack(side="left", padx=(self.px(8), 0))
        self.status = style(tk.Label(bar, text="", font=self.f_label), bg='bg', fg='accent')
        self.status.pack(side="right")
        self.strip = Strip(self.root, height=2)
        self.strip.pack(fill="x")
        self.flash_until = 0          # ticks left that a message stays in the header

    def set_status(self, key: str, colour: Optional[str] = None, hold: int = 0, **kw):
        self.status.config(text="● " + t(key, **kw))
        style(self.status, fg=colour or 'accent')
        self.flash_until = hold

    def show(self, screen: tk.Frame):
        if self.screen is screen:
            return
        if self.screen is not None:
            self.screen.pack_forget()
        self.screen = screen
        screen.pack(fill="both", expand=True)
        if screen is self.settings_screen:
            screen.load()
        self.event(screen.panel)

    def event(self, *targets, strong: bool = False):
        """Something happened: the house fault on the header and whatever else is named."""
        self.glitch.now(self.title, self.strip, *targets, strong=strong)

    # ── the clock ──

    def _tick(self):
        if self.closed:
            return
        try:
            events = self.engine.tick()
        except Exception:                         # never let one bad tick stop the clock
            log.exception("tick failed")
            events = []
        for kind, name in events:
            if kind == 'choose':
                if name not in self.to_choose:
                    self.to_choose.append(name)
                self.root.after_idle(self.choose_next)
            elif kind == 'finished':
                self.set_status('status.finished', hold=6, name=short(name))
                self.event(self.list_screen.panel)
            elif kind == 'ratio':
                self.set_status('status.ratio', 'muted', hold=6, name=short(name))
            elif kind == 'error':
                self.set_status('status.error', 'pink', hold=10, name=short(name))
                self.event(self.list_screen.panel, strong=True)
        self.refresh()
        if not self.closed:
            self.timers['tick'] = self.root.after(TICK_MS, self._tick)

    def refresh(self):
        snaps = self.engine.list()
        self.rows = {s.id: s for s in snaps}
        self.list_screen.fill(snaps)
        if self.flash_until > 0:
            self.flash_until -= 1
            return
        if self.screen is self.settings_screen:
            self.set_status('status.settings')
            return
        active = [s for s in snaps if s.state in ACTIVE]
        if active:
            self.set_status('status.active', n=len(active),
                            down=human_rate(sum(s.down for s in active)) or '0',
                            up=human_rate(sum(s.up for s in active)) or '0')
        elif snaps:
            self.set_status('status.quiet', 'muted', n=len(snaps))
        else:
            self.set_status('status.idle', 'muted')

    # ── adding ──

    def receive(self, items: List[str]):
        """From the socket's thread: a later start handed these over."""
        self.inbox.put(items)

    def _poll_inbox(self):
        if self.closed:
            return
        try:
            while True:
                items = self.inbox.get_nowait()
                try:
                    self.root.deiconify()
                    self.root.lift()
                    self.root.focus_force()
                except tk.TclError:
                    pass
                self.add_items(items)
        except queue.Empty:
            pass
        if not self.closed:
            self.timers['inbox'] = self.root.after(QUEUE_MS, self._poll_inbox)

    def add_items(self, items: List[str]) -> List[str]:
        """Add each link or file. Returns the ids that were added (or were already listed)."""
        done = []
        for item in links.classify_all(items):
            tid = self.add_item(item)
            if tid:
                done.append(tid)
        return done

    def add_item(self, item: links.Item) -> Optional[str]:
        if item.kind == 'bad':
            self.event(self.list_screen.panel, strong=True)
            self.error(t('bad.title'), t(f'bad.{item.reason}', value=short(item.value, 120)),
                       parent=self.root)
            return None
        try:
            peek = self.engine.peek(item.kind, item.value)
        except BadTorrent as exc:
            self.event(self.list_screen.panel, strong=True)
            self.error(t('bad.title'), t('bad.torrent'), detail=str(exc), parent=self.root)
            return None
        name = peek.name or links.magnet_name(item.value) or peek.id[:16]
        if peek.id in self.engine.handles:
            self.set_status('status.exists', 'gold', hold=4, name=short(name))
            self.list_screen.select(peek.id)
            return peek.id
        folder, wanted = save_folder(self.settings), None
        if self.settings.get('ask', True):
            choice = self.confirm_add(self, peek._replace(name=name), folder)
            if not choice:
                return None
            folder, wanted = choice
        try:
            os.makedirs(folder, exist_ok=True)
            if not os.access(folder, os.W_OK):
                raise PermissionError(folder)
        except OSError:
            self.error(t('folder.title'), t('folder.body', folder=home_short(folder)),
                       parent=self.root)
            return None
        try:
            tid, _new = self.engine.add(item.kind, item.value, folder, wanted)
        except BadTorrent as exc:
            self.error(t('bad.title'), t('bad.add'), detail=str(exc), parent=self.root)
            return None
        self.set_status('status.added', hold=4, name=short(name))
        self.refresh()
        self.list_screen.select(tid)
        self.event(self.list_screen.panel)
        return tid

    def open_file(self):
        path = filedialog.askopenfilename(
            parent=self.root, title=t('open.title'), initialdir=core.downloads_dir(),
            filetypes=[(t('open.filter'), '*.torrent')])
        if path:
            self.add_items([path])

    def _clipboard(self) -> str:
        try:
            return self.root.clipboard_get()
        except tk.TclError:
            return ''

    def paste(self):
        uri = links.find_in_text(self.clipboard())
        if not uri:
            self.tell(t('paste.title'), t('paste.none'), detail=t('paste.none_detail'),
                      parent=self.root)
            return
        self.add_items([uri])

    # ── actions on one download ──

    def pause(self, tid: str):
        self.engine.pause(tid)
        self.refresh()

    def resume(self, tid: str):
        self.engine.resume(tid)
        self.refresh()

    def choose_next(self):
        """Ask about the next magnet link whose file list came in (one box at a time)."""
        if self.picking or self.closed:
            return
        while self.to_choose:
            tid = self.to_choose.pop(0)
            if self.engine.needs_choice(tid):
                self.choose_files(tid)
                break
        if self.to_choose:
            self.root.after_idle(self.choose_next)

    def choose_files(self, tid: str) -> bool:
        """The file box for one download. True when something was chosen."""
        files: List[TorrentFile] = self.engine.files(tid)
        snap = self.rows.get(tid) or self.engine.snapshot(tid)
        if not files or snap is None or self.picking:
            return False
        first = self.engine.needs_choice(tid)
        if first and not self.settings.get('ask', True):
            free = core.free_space(snap.folder)
            if free is None or sum(f.size for f in files) <= free:
                self.engine.choose(tid, list(range(len(files))))
                self.refresh()
                return True
        self.picking = True
        try:
            wanted = self.pick_files(self, snap.name, files, snap.folder, first)
        finally:
            self.picking = False
        if wanted is None:
            if first:
                self.set_status('status.choose_later', 'gold', hold=6, name=short(snap.name))
            return False
        self.engine.choose(tid, wanted)
        self.refresh()
        self.event(self.list_screen.panel)
        return True

    def remove(self, tid: str, delete_files: bool = False) -> bool:
        snap = self.rows.get(tid)
        if snap is None:
            return False
        if delete_files:
            ok = self.ask(t('remove.title'), t('delete.ask', name=short(snap.name, 80)),
                          detail=t('delete.detail'), parent=self.root)
        else:
            ok = self.ask(t('remove.title'), t('remove.ask', name=short(snap.name, 80)),
                          detail=t('remove.keep'), parent=self.root)
        if not ok:
            return False
        self.engine.remove(tid, delete_files)
        self.refresh()
        self.event(self.list_screen.panel, strong=delete_files)
        return True

    def show_in_folder(self, tid: str):
        path, is_file = self.engine.location(tid)
        if not path:
            return
        if not os.path.exists(path):
            path, is_file = os.path.dirname(path) if is_file else path, False
        if not self.opener(show_command(path, is_file)):
            self.error(t('open_folder.title'), t('open_folder.body', path=home_short(path)),
                       parent=self.root)

    def change_settings(self, **changes):
        self.settings.update(changes)
        core.save_settings(self.settings)
        self.settings = core.load_settings()
        self.engine.apply(self.settings)
        self.list_screen.update_footer()

    # ── closing ──

    def run(self):
        self.root.mainloop()

    def close(self):
        if self.closed:
            return
        self.closed = True
        for timer in self.timers.values():
            try:
                self.root.after_cancel(timer)
            except tk.TclError:
                pass
        try:
            self.root.withdraw()
            self.root.update_idletasks()
        except tk.TclError:
            pass
        try:
            self.engine.close()
        except Exception:
            log.exception("engine close failed")
        try:
            self.root.destroy()
        except tk.TclError:
            pass


# ─── The list ─────────────────────────────────────────────────────────

class ListScreen(tk.Frame):
    def __init__(self, app: App):
        super().__init__(app.body)
        style(self, bg='bg')
        self.app = app
        px = app.px
        tools = style(tk.Frame(self), bg='bg')
        tools.pack(fill="x", padx=px(14), pady=(px(12), px(8)))
        f = app.f_label

        def button(text, command, variant="ghost", side="left"):
            b = WolkButton(tools, t(text), command, f, variant=variant, padx=px(10), pady=px(4))
            b.pack(side=side, padx=(0, px(6)) if side == "left" else (px(6), 0))
            return b
        self.b_open = button('tool.open', app.open_file, "primary")
        self.b_paste = button('tool.paste', app.paste)
        style(tk.Frame(tools, width=1, height=px(20)), bg='line').pack(side="left", padx=px(6))
        self.b_pause = button('tool.pause', lambda: self._on_selected(app.pause))
        self.b_resume = button('tool.resume', lambda: self._on_selected(app.resume))
        self.b_files = button('tool.files', lambda: self._on_selected(app.choose_files))
        self.b_show = button('tool.show', lambda: self._on_selected(app.show_in_folder))
        self.b_remove = button('tool.remove', self.remove_selected, "danger")
        self.b_settings = button('tool.settings', lambda: app.show(app.settings_screen),
                                 side="right")

        self.panel = GlitchPanel(self, 'panel')
        self.panel.pack(fill="both", expand=True, padx=px(14))
        self.table, self.tree = make_table(self.panel.inner, COLUMNS)
        for col in COLUMNS:
            anchor = "w" if col in ('name', 'status') else "e"
            self.tree.heading(col, text=t(f'col.{col}'), anchor=anchor)
            self.tree.column(col, width=px(WIDTHS[col]), minwidth=px(40), anchor=anchor,
                             stretch=(col == 'name'))
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self.update_actions())
        self.tree.bind("<Double-1>", lambda _e: self._on_selected(app.show_in_folder))
        self.tree.bind("<Button-3>", self._popup)

        self.empty = style(tk.Frame(self.panel.inner), bg='panel')
        style(tk.Label(self.empty, text=t('empty.heading'),
                 font=app.f_head), bg='panel', fg='text').pack(pady=(px(90), px(8)))
        self.empty_body = style(tk.Label(self.empty, text=t('empty.body'), font=app.f_body, wraplength=px(520),
                                   justify="center"), bg='panel', fg='muted')
        self.empty_body.pack()
        style(tk.Label(self.empty, text=t('closing.body'),
                 font=app.f_small, wraplength=px(520), justify="center"), bg='panel', fg='dim').pack(pady=(px(14), 0))

        self.menu = style(tk.Menu(self, tearoff=0, bd=0,
                            font=app.f_body), bg='panel2', fg='text', activebackground='hover', activeforeground='accent')
        self.menu.add_command(label=t('tool.pause'), command=lambda: self._on_selected(app.pause))
        self.menu.add_command(label=t('tool.resume'),
                              command=lambda: self._on_selected(app.resume))
        self.menu.add_command(label=t('tool.files'),
                              command=lambda: self._on_selected(app.choose_files))
        self.menu.add_command(label=t('tool.show'),
                              command=lambda: self._on_selected(app.show_in_folder))
        self.menu.add_separator()
        self.menu.add_command(label=t('tool.remove'), command=self.remove_selected)
        self.menu.add_command(label=t('menu.delete'),
                              command=lambda: self._on_selected(
                                  lambda tid: app.remove(tid, delete_files=True)))

        foot = style(tk.Frame(self), bg='bg')
        foot.pack(fill="x", padx=px(14), pady=(px(6), px(10)))
        self.footer = style(tk.Label(foot, text="", font=app.f_small,
                               anchor="w"), bg='bg', fg='muted')
        self.footer.pack(side="left")
        self.shown: Optional[str] = None       # 'table' or 'empty'
        self.update_footer()
        self.update_actions()

    def update_footer(self):
        self.footer.config(text=t('footer.folder', folder=home_short(save_folder(
            self.app.settings))))

    def selected(self) -> Optional[str]:
        sel = self.tree.selection()
        return sel[0] if sel and sel[0] in self.app.rows else None

    def select(self, tid: str):
        if self.tree.exists(tid):
            self.tree.selection_set(tid)
            self.tree.see(tid)
            self.update_actions()

    def _on_selected(self, action: Callable[[str], object]):
        tid = self.selected()
        if tid:
            action(tid)

    def remove_selected(self):
        self._on_selected(self.app.remove)

    def _popup(self, event):
        row = self.tree.identify_row(event.y)
        if not row:
            return
        self.tree.selection_set(row)
        self.update_actions()
        snap = self.app.rows.get(row)
        can_pause = snap is not None and snap.state not in ('paused', 'done')
        self.menu.entryconfigure(0, state="normal" if can_pause else "disabled")
        self.menu.entryconfigure(1, state="disabled" if can_pause else "normal")
        has_list = snap is not None and snap.size > 0
        self.menu.entryconfigure(2, state="normal" if has_list else "disabled")
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def update_actions(self):
        snap = self.app.rows.get(self.selected() or '')
        on = snap is not None
        paused = on and snap.state in ('paused', 'done', 'error')
        self.b_pause.set_enabled(on and not paused)
        self.b_resume.set_enabled(on and paused)
        self.b_files.set_enabled(on and snap.size > 0)       # size 0: no file list yet
        self.b_show.set_enabled(on)
        self.b_remove.set_enabled(on)

    @staticmethod
    def values(s: Snapshot) -> tuple:
        state = t(f'state.{s.state}')
        if s.state == 'error' and s.error:
            state = f"{state}: {s.error}"
        peers = f"{s.seeds}/{s.peers}" if s.state in ACTIVE else ''
        done = '' if s.state in ('metadata', 'choose') else pct(s.progress)
        return (s.name, human_size(s.size) if s.size else t('size.unknown'), done,
                state, human_rate(s.down), human_rate(s.up), eta(s.eta),
                ratio_text(s.ratio), peers)

    def fill(self, snaps: List[Snapshot]):
        want = 'table' if snaps else 'empty'
        if want != self.shown:
            (self.empty if want == 'table' else self.table).pack_forget()
            (self.table if want == 'table' else self.empty).pack(fill="both", expand=True)
            self.shown = want
        ids = [s.id for s in snaps]
        for gone in set(self.tree.get_children()) - set(ids):
            self.tree.delete(gone)
        for i, s in enumerate(snaps):
            tags = (STATE_TAG[s.state],) if STATE_TAG[s.state] else ()
            if self.tree.exists(s.id):
                self.tree.item(s.id, values=self.values(s), tags=tags)
                if self.tree.index(s.id) != i:
                    self.tree.move(s.id, '', i)
            else:
                self.tree.insert('', i, iid=s.id, values=self.values(s), tags=tags)
        self.update_actions()


# ─── Settings ─────────────────────────────────────────────────────────

class SettingsScreen(tk.Frame):
    def __init__(self, app: App):
        super().__init__(app.body)
        style(self, bg='bg')
        self.app = app
        px = app.px
        top = style(tk.Frame(self), bg='bg')
        top.pack(fill="x", padx=px(14), pady=(px(12), px(8)))
        WolkButton(top, t('settings.back'), lambda: app.show(app.list_screen), app.f_label,
                   padx=px(10), pady=px(4)).pack(side="left")
        self.heading = GlitchText(top, t('settings.heading'), app.f_title, 'bg')
        self.heading.pack(side="left", padx=(px(12), 0))

        self.panel = GlitchPanel(self, 'panel')
        self.panel.pack(fill="both", expand=True, padx=px(14), pady=(0, px(14)))
        cols = style(tk.Frame(self.panel.inner), bg='panel')
        cols.pack(fill="both", expand=True, padx=px(18), pady=px(14))
        left = style(tk.Frame(cols), bg='panel')
        left.pack(side="left", fill="both", expand=True, padx=(0, px(14)))
        style(tk.Frame(cols, width=1), bg='line').pack(side="left", fill="y")
        right = style(tk.Frame(cols), bg='panel')
        right.pack(side="left", fill="both", expand=True, padx=(px(18), 0))

        self._label(left, 'settings.folder')
        self.folder = style(tk.Label(left, text="", font=app.f_body,
                               anchor="w"), bg='panel', fg='text')
        self.folder.pack(fill="x", pady=(px(4), 0))
        row = style(tk.Frame(left), bg='panel')
        row.pack(fill="x", pady=(px(6), 0))
        WolkButton(row, t('settings.change'), self.choose_folder, app.f_label,
                   padx=px(10), pady=px(3)).pack(side="left")
        WolkButton(row, t('settings.default'), self.default_folder, app.f_label,
                   padx=px(10), pady=px(3)).pack(side="left", padx=(px(6), 0))
        self._note(left, t('settings.folder_body'))

        self.ask = Toggle(left, t('settings.ask'), True,
                          lambda v: app.change_settings(ask=v), app.f_label)
        self.ask.pack(anchor="w", pady=(px(16), 0))
        self._note(left, t('settings.ask_body'))

        self._label(left, 'settings.port', top_pad=16)
        self._note(left, t('settings.port_body', port=PORT))

        self._label(right, 'settings.ratio')
        self.ratio = Segmented(right, [(t(f'ratio.{r}'), r) for r in core.RATIOS], '1',
                               lambda v: app.change_settings(ratio=v), app.f_label)
        self.ratio.pack(anchor="w", pady=(px(4), 0))
        self._note(right, t('settings.ratio_body'))

        def limits(values):
            return [(t('limit.none') if v == 0 else human_size(v * 1024) + '/s', str(v))
                    for v in values]
        self._label(right, 'settings.down', top_pad=16)
        self.down = Segmented(right, limits(core.DOWN_LIMITS), '0',
                              lambda v: app.change_settings(down_kb=int(v)), app.f_label)
        self.down.pack(anchor="w", pady=(px(4), 0))
        self._label(right, 'settings.up', top_pad=12)
        self.up = Segmented(right, limits(core.UP_LIMITS), '0',
                            lambda v: app.change_settings(up_kb=int(v)), app.f_label)
        self.up.pack(anchor="w", pady=(px(4), 0))

        self._label(right, 'settings.closing', top_pad=16)
        self._note(right, t('closing.body'))

    def _label(self, parent, key, top_pad=0):
        style(tk.Label(parent, text=t(key), font=self.app.f_label,
                 anchor="w"), bg='panel', fg='muted').pack(fill="x", pady=(self.app.px(top_pad), 0))

    def _note(self, parent, text):
        """Small print that wraps to the width of its column."""
        note = style(tk.Label(parent, text=text, font=self.app.f_small,
                        anchor="w", justify="left", wraplength=self.app.px(360)), bg='panel', fg='dim')
        note.pack(fill="x", pady=(self.app.px(3), 0))
        note.bind("<Configure>", lambda e: note.config(wraplength=max(e.width - 4, 100)))

    def load(self):
        s = self.app.settings
        self.folder.config(text=home_short(save_folder(s)))
        self.ask.set(s['ask'])
        self.ratio.set(s['ratio'])
        self.down.set(str(s['down_kb']))
        self.up.set(str(s['up_kb']))
        self.app.set_status('status.settings')

    def choose_folder(self):
        path = filedialog.askdirectory(parent=self.app.root, title=t('add.choose_title'),
                                       initialdir=save_folder(self.app.settings), mustexist=True)
        if path:
            self.app.change_settings(folder=path)
            self.load()

    def default_folder(self):
        self.app.change_settings(folder='')
        self.load()


# ─── The add box ──────────────────────────────────────────────────────

class AddBox:
    """Name, size and folder (and the files, for a .torrent with several), then Download or
    Cancel. Returns (folder, file numbers or None for all), or None."""

    def __init__(self, app: App, peek: Peek, folder: str):
        self.app, self.folder, self.result = app, folder, None
        self.size, self.picker = peek.size, None
        px = app.px
        top = self.top = style(tk.Toplevel(app.root), bg='line')
        top.withdraw()
        top.title(t('add.title'))
        many = len(peek.file_list) > 1
        top.resizable(many, many)
        top.transient(app.root)
        inner = style(tk.Frame(top), bg='panel')
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        style(tk.Frame(inner, height=px(2)), bg='accent').pack(fill="x")
        body = style(tk.Frame(inner), bg='panel')
        body.pack(fill="both", expand=True, padx=px(18), pady=(px(14), px(8)))
        self.heading = GlitchText(body, t('add.heading'), app.f_title, 'panel')
        self.heading.pack(anchor="w")
        wrap = px(460)

        def field(key, value, colour='text'):
            style(tk.Label(body, text=t(key), font=app.f_label,
                     anchor="w"), bg='panel', fg='muted').pack(fill="x", pady=(px(10), 0))
            label = style(tk.Label(body, text=value, font=app.f_body,
                             anchor="w", justify="left", wraplength=wrap), bg='panel', fg=colour)
            label.pack(fill="x", pady=(px(2), 0))
            return label
        field('add.name', peek.name)
        if peek.size is None:
            field('add.size', t('add.size_magnet'), 'muted')
        elif not many:
            field('add.size', human_size(peek.size))
        self.folder_label = field('add.folder', home_short(folder))
        self.space = None
        if many:
            style(tk.Label(body, text=t('add.files'), font=app.f_label,
                     anchor="w"), bg='panel', fg='muted').pack(fill="x", pady=(px(10), px(4)))
        else:
            self.space = field('add.space', '')

        row = style(tk.Frame(inner), bg='panel')
        row.pack(side="bottom", fill="x", padx=px(18), pady=(px(8), px(14)))
        self.b_ok = WolkButton(row, t('add.ok'), self.ok, app.f_label, variant="primary",
                               padx=px(12), pady=px(4))
        self.b_ok.pack(side="right")
        WolkButton(row, t('add.cancel'), self.cancel, app.f_label,
                   padx=px(12), pady=px(4)).pack(side="right", padx=(0, px(6)))
        WolkButton(row, t('add.change'), self.change, app.f_label,
                   padx=px(12), pady=px(4)).pack(side="left")
        if many:
            self.picker = FilePicker(body, app, peek.file_list, [True] * len(peek.file_list),
                                     folder, on_change=self.update_ok, rows=10)
            self.picker.pack(fill="both", expand=True)
        top.bind("<Return>", lambda _e: self.ok())
        top.bind("<KP_Enter>", lambda _e: self.ok())
        top.bind("<Escape>", lambda _e: self.cancel())
        top.protocol("WM_DELETE_WINDOW", self.cancel)
        self.update_ok()

    def fits(self) -> bool:
        if self.picker is not None:
            return self.picker.ok()
        free = core.free_space(self.folder)
        return self.size is None or free is None or self.size <= free

    def update_ok(self):
        if not hasattr(self, 'b_ok'):
            return
        self.b_ok.set_enabled(self.fits())
        if self.space is not None:
            free = core.free_space(self.folder)
            if free is None:
                self.space.config(text='')
                style(self.space, fg='muted')
            elif self.size is not None and self.size > free:
                self.space.config(text=t('add.space_short', size=human_size(self.size),
                                         free=human_size(free)))
                style(self.space, fg='pink')
            else:
                self.space.config(text=t('add.space_free', free=human_size(free)))
                style(self.space, fg='muted')

    def change(self):
        path = filedialog.askdirectory(parent=self.top, title=t('add.choose_title'),
                                       initialdir=self.folder, mustexist=False)
        if path:
            self.folder = path
            self.folder_label.config(text=home_short(path))
            if self.picker is not None:
                self.picker.set_folder(path)
            self.update_ok()

    def ok(self):
        if not self.fits():
            self.app.glitch.now(self.heading, strong=True)
            return
        self.result = (self.folder, self.picker.wanted() if self.picker is not None else None)
        self.top.destroy()

    def cancel(self):
        self.result = None
        self.top.destroy()

    @classmethod
    def run(cls, app: App, peek: Peek, folder: str) -> Optional[Choice]:
        box = cls(app, peek, folder)
        centre(box.top, app.root)
        box.top.deiconify()
        box.top.lift()
        try:
            box.top.grab_set()
        except tk.TclError:
            pass
        box.top.focus_force()
        app.glitch.now(box.heading)
        app.root.wait_window(box.top)
        return box.result
