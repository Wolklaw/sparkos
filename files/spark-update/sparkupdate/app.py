"""The window: this version and the next, what changed (read from the versions' own files),
Check now, Restart, Roll back, settings and the log. Everything slow runs in a thread; the
window opens at once and says READING until the status is in."""

import os
import queue
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

import tkinter as tk
import tkinter.font as tkfont

from . import APP_CLASS, APP_NAME, APP_SLUG, HELPER, SYSTEM_LOG, VERSION
from . import core, liveapps, release, report_problem
from .core import Env, load_json, log, reduced_motion, run, save_json
from .notify import restart_pc
from .settings import (EVERY_HOURS, NOTIFY, REMIND_HOURS, STAGE, SystemSettings, UserPrefs,
                       as_args, load_prefs, load_system, save_prefs, write_system)
from .status import Deployment, Host, channel_of, read_host
from .text import EN, explain, t
from .engine import SPARK, engine
from .updater import (direct_state_path, load_state, rollback as do_rollback, system_run,
                      update_flatpak, user_state_path)
from .widgets import (MONO_FAMILIES, T, Glitch, GlitchPanel, GlitchText, Mark, Segmented,
                      Strip, Toggle, WolkButton, bg_key, follow, style)

NOW_UNIT = '/usr/lib/systemd/system/spark-update-now@.service'


# ─── What the window shows, gathered in a thread ─────────────


def elapsed(since, now: Optional[float] = None) -> str:
    """'0:07', '12:45', '1:02:09' since a timestamp; '0:00' when there is none."""
    try:
        secs = max(0, int((time.time() if now is None else now) - float(since)))
    except (TypeError, ValueError):
        secs = 0
    h, rest = divmod(secs, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


@dataclass
class Snapshot:
    host: Host
    conf: SystemSettings
    conf_warnings: List[str]
    state: Dict[str, Any]           # the system run's state (or the window's own checks)
    user_state: Dict[str, Any]
    current: Optional[Dict[str, Any]] = None     # release of the booted version
    other: Optional[Dict[str, Any]] = None       # release of the next or previous version
    other_dep: Optional[Deployment] = None
    compare: str = 'none'           # 'update', 'rollback', 'previous', 'none'
    system_install: bool = False
    engine: str = 'none'            # 'spark' when spark-update.timer is on, else 'none' (engine.py)
    held: str = ''                  # the version you rolled back from, while runs skip it
    read_at: float = field(default_factory=time.time)


def gather(env: Env) -> Snapshot:
    host = read_host(env)
    conf, warnings = load_system(env)
    state = load_state(env)
    held = state.get('held')
    direct = load_json(direct_state_path())
    if (direct.get('last_run') or 0) > (state.get('last_run') or 0):
        state = direct
    eng = engine(env)
    snap = Snapshot(host=host, conf=conf, conf_warnings=warnings, state=state,
                    user_state=load_json(user_state_path()),
                    system_install=os.path.isfile(env.path(NOW_UNIT)), engine=eng)
    if host.booted is not None:
        snap.held = held_version(held, host, eng)
        snap.current = release.load(host.booted.root(env))
        if host.rollback_queued and host.next_boot is not None:
            snap.other_dep, snap.compare = host.next_boot, 'rollback'
        elif host.update_ready:
            snap.other_dep, snap.compare = host.staged, 'update'
        elif host.rollback is not None:
            snap.other_dep, snap.compare = host.rollback, 'previous'
        if snap.other_dep is not None:
            snap.other = release.load(snap.other_dep.root(env))
    else:
        snap.current = release.load(env.path('/'), use_rpm=False)
    return snap


def held_version(held: Any, host: Host, eng: str) -> str:
    """The version a roll back holds back (updater._held_back), or ''. Only the spark
    engine honours the hold, and booting that version again (or a roll back not restarted
    yet, which still runs it) means it isn't held back from this PC."""
    if eng != SPARK or not isinstance(held, dict) or not held.get('digests'):
        return ''
    if host.booted is None or host.booted.digest in held['digests'] or host.update_ready:
        return ''
    return str(held.get('version') or '?')


def tail(path: str, lines: int = 200) -> List[str]:
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return f.read().splitlines()[-lines:]
    except OSError:
        return []


# ─── Look helpers (as in Spark Monitor) ──────────────────────

def detect_scale(root: tk.Tk) -> float:
    forced = os.environ.get('SPARK_UPDATE_SCALE')
    if forced:
        try:
            return max(0.5, min(4.0, float(forced)))
        except ValueError:
            pass
    if os.name != 'nt' and shutil.which('xrdb'):
        try:
            out = subprocess.run(['xrdb', '-query'], capture_output=True, text=True,
                                 timeout=3).stdout
            match = re.search(r'^Xft\.dpi:\s*([0-9.]+)', out, re.M)
            if match:
                return max(1.0, min(4.0, float(match.group(1)) / 96))
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    try:
        return max(1.0, min(4.0, root.winfo_fpixels('1i') / 96))
    except tk.TclError:
        return 1.0


def pick_mono_cached(root: tk.Tk) -> str:
    path = os.path.join(core.cache_dir(), 'font')
    try:
        with open(path, encoding='utf-8') as f:
            name = f.read().strip()
        if name and tkfont.Font(root, family=name).actual('family') == name:
            return name
    except OSError:
        pass
    families = {n.lower(): n for n in tkfont.families(root)}
    name = next((families[w.lower()] for w in MONO_FAMILIES if w.lower() in families),
                "TkFixedFont")
    try:
        with open(path, 'w', encoding='utf-8') as f:
            f.write(name)
    except OSError:
        pass
    return name


def load_icon(root: tk.Misc) -> Optional[tk.PhotoImage]:
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for path in (os.path.join(here, 'icons', f'{APP_SLUG}-64.png'),
                 os.path.join(here, 'icons', f'{APP_SLUG}-256.png')):
        if os.path.isfile(path):
            try:
                return tk.PhotoImage(master=root, file=path)
            except tk.TclError:
                pass
    return None


class FlatScrollbar(tk.Canvas):
    """A thin flat scrollbar in the house style (Tk's own is a raised 1990s one). Drag the
    thumb or click the track; set(first, last) is the yscrollcommand."""

    def __init__(self, parent: tk.Misc, yview: Callable, width: int):
        super().__init__(parent, width=width, highlightthickness=0, bd=0)
        style(self, bg='bg')
        self.yview, self.first, self.last, self.grab = yview, 0.0, 1.0, None
        self.bind("<Configure>", lambda _e: self.draw())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", lambda _e: setattr(self, 'grab', None))
        follow(self, self.draw)       # the thumb is drawn with the palette of the moment

    def set(self, first, last):
        self.first, self.last = float(first), float(last)
        self.draw()

    def draw(self):
        self.delete("all")
        if self.last - self.first >= 0.999:
            return
        h, w = max(1, self.winfo_height()), int(self.cget("width"))
        y0 = self.first * h
        self.create_rectangle(1, y0, w - 1, max(y0 + 12, self.last * h), fill=T["line2"],
                              outline="")

    def _press(self, event):
        pos = event.y / max(1, self.winfo_height())
        self.grab = pos - self.first if self.first <= pos <= self.last else \
            (self.last - self.first) / 2
        self._drag(event)

    def _drag(self, event):
        if self.grab is not None:
            self.yview('moveto', max(0.0, event.y / max(1, self.winfo_height()) - self.grab))


class Dialog(tk.Toplevel):
    """A house-style question: glitch title, plain text, buttons. on_answer(key or None)."""

    def __init__(self, app: 'App', title: str, body: str,
                 buttons: List[Tuple[str, str, str]], on_answer: Callable[[Optional[str]], None]):
        super().__init__(app.root)
        style(self, bg='bg')
        self.app, self.on_answer, self.done = app, on_answer, False
        px = app.px
        self.title(title)
        self.transient(app.root)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", lambda: self.answer(None))
        edge = style(tk.Frame(self, padx=1, pady=1), bg='line2')
        edge.pack(fill="both", expand=True)
        inner = style(tk.Frame(edge, padx=px(18), pady=px(14)), bg='panel')
        inner.pack(fill="both", expand=True)
        self.heading = GlitchText(inner, title.upper(), app.tkfont(11), 'panel')
        self.heading.pack(anchor="w")
        style(tk.Label(inner, text=body, font=app.font(9, False), justify="left", anchor="w",
                       wraplength=px(460)),
              bg='panel', fg='text').pack(anchor="w",
                                                                       pady=(px(8), px(14)))
        row = style(tk.Frame(inner), bg='panel')
        row.pack(anchor="e")
        self.buttons: Dict[str, WolkButton] = {}
        for key, label, variant in buttons:
            b = WolkButton(row, label, lambda k=key: self.answer(k), app.font(8), variant)
            b.pack(side="left", padx=(px(8), 0))
            self.buttons[key] = b
        self.bind("<Escape>", lambda _e: self.answer(None))
        self.update_idletasks()
        x = app.root.winfo_rootx() + (app.root.winfo_width() - self.winfo_reqwidth()) // 2
        y = app.root.winfo_rooty() + (app.root.winfo_height() - self.winfo_reqheight()) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
        try:
            self.grab_set()
        except tk.TclError:
            pass
        app.glitch.now(self.heading)

    def answer(self, key: Optional[str]):
        if self.done:
            return
        self.done = True
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()
        self.on_answer(key)


# ─── The window ──────────────────────────────────────────────

class App:
    def __init__(self, env: Optional[Env] = None, view: Optional[str] = None):
        if os.name == 'nt':
            try:
                import ctypes
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except (AttributeError, OSError):
                pass
        self.env = env or Env()
        self.root = tk.Tk(className=APP_CLASS)
        self.root.withdraw()
        T.watch(self.root)      # follows the theme and glitch switches live
        self.root.report_callback_exception = self._on_tk_error
        self.scale = detect_scale(self.root)
        try:
            self.root.tk.call('tk', 'scaling', self.scale * 96 / 72)
        except tk.TclError:
            pass
        self.mono = pick_mono_cached(self.root)
        self._fonts: Dict[Tuple[int, bool], tkfont.Font] = {}
        self.prefs: UserPrefs = load_prefs()
        self.glitch = Glitch(self.root, enabled=not reduced_motion() and self.prefs.glitch)
        self.snap: Optional[Snapshot] = None
        self.jobs: "queue.Queue[Tuple[Callable, Any]]" = queue.Queue()
        self.pending = 0
        self.busy: Optional[str] = None       # what's running: 'check', 'rollback', ...
        self.watch_until = 0.0                # poll the state file while a check runs
        self.view_name = ''
        self.views: Dict[str, tk.Frame] = {}
        self.change_rows: List[Tuple[str, str, str, str]] = []   # for tests: name, old, new, kind
        self.note_rows: List[str] = []                           # for tests: the notes shown
        self.pr_rows: List[str] = []                             # and the pull requests
        # The notes of the version you last opened this window on, read once: the window then
        # records this version's, but keeps showing what was new to you when it opened
        seen = load_json(user_state_path()).get('seen_notes')
        self.seen_notes: Optional[List[str]] = [str(x) for x in seen] \
            if isinstance(seen, list) else None
        self._seen_recorded = False
        self.dialog: Optional[Dialog] = None
        self.first_paint: Optional[float] = None
        self.check_started = 0.0
        self._poll_id: Optional[str] = None
        self._watch_id: Optional[str] = None
        self._build()
        self.show(view if view in ('main', 'settings', 'log', 'apps') else 'main', glitch=False)
        self.root.deiconify()
        self.glitch.add(self.title, self.mark, self.strip)
        self.reload()

    # look helpers
    def px(self, value: float) -> int:
        return int(round(value * self.scale))

    def font(self, size: int, bold: bool = True) -> Tuple[str, int, str]:
        return (self.mono, size, "bold" if bold else "normal")

    def tkfont(self, size: int, bold: bool = True) -> tkfont.Font:
        key = (size, bold)
        if key not in self._fonts:
            self._fonts[key] = tkfont.Font(self.root, family=self.mono, size=size,
                                           weight="bold" if bold else "normal")
        return self._fonts[key]

    def _on_tk_error(self, exc_type, exc_value, exc_tb):
        log.error("unhandled callback error", exc_info=(exc_type, exc_value, exc_tb))
        self.say(t('msg.failed', why=explain(str(exc_value) or exc_type.__name__)),
                 error=True)

    # — building —
    def _build(self):
        root, px, bg = self.root, self.px, 'bg'   # bg is a palette key
        root.title(APP_NAME)
        style(root, bg=bg)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.minsize(px(640), px(460))
        icon = load_icon(root)
        if icon is not None:
            root.iconphoto(True, icon)
            self._icon = icon
        head = style(tk.Frame(root), bg=bg)
        head.pack(fill="x", padx=px(14), pady=(px(10), px(8)))
        self.mark = Mark(head, px(34), bg)
        self.mark.pack(side="left")
        col = style(tk.Frame(head), bg=bg)
        col.pack(side="left", padx=(px(10), 0))
        self.title = GlitchText(col, "SPARK UPDATE", self.tkfont(14), bg)
        self.title.pack(anchor="w")
        self.status = style(tk.Label(col, text="● " + t('status.reading'),
                               font=self.font(7), anchor="w"), bg=bg, fg='muted')
        self.status.pack(anchor="w", padx=(px(6), 0))
        style(tk.Label(head, text=f"V{VERSION}", font=self.font(7), padx=px(6), pady=px(2),
                       highlightthickness=1),
              bg='panel', fg='muted', highlightbackground='line').pack(side="right", anchor="n", pady=(px(4), 0))
        # App updates sit in the header: the button row below is as wide as French allows
        self.apps_button = WolkButton(head, t('btn.apps'), lambda: self.show('apps'),
                                      self.font(8), 'ghost')
        self.apps_button.pack(side="right", anchor="n", padx=(0, px(8)))
        self.strip = Strip(root, height=px(2))
        self.strip.pack(fill="x")
        # the footer is packed before the body so a short window shrinks the body, not it
        foot = style(tk.Frame(root), bg=bg)
        foot.pack(side="bottom", fill="x", padx=px(14), pady=(px(6), px(10)))
        self.body = style(tk.Frame(root), bg=bg)
        self.body.pack(fill="both", expand=True, padx=px(14), pady=(px(10), 0))
        self.message = style(tk.Label(foot, text="", font=self.font(8, False),
                                anchor="w", justify="left"), bg=bg, fg='muted')
        self.message.pack(side="left", fill="x", expand=True)
        # shown only when something failed (see say)
        self.report_button = WolkButton(foot, t('btn.report'), self.on_report, self.font(8),
                                        'ghost')
        self.foot = foot
        self.fit_width(self.message)
        root.bind('<Expose>', self._exposed, add='+')
        root.bind('<FocusIn>', self._focused, add='+')
        root.bind('<Escape>', lambda _e: self.show('main') if self.view_name != 'main' else None)
        geometry = load_json(os.path.join(core.config_dir(), 'window.json')).get('geometry')
        if isinstance(geometry, str) and re.fullmatch(r'\d+x\d+(\+-?\d+\+-?\d+)?', geometry):
            root.geometry(geometry)
        else:
            sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
            root.geometry(f"{min(px(860), int(sw * 0.85))}x{min(px(640), int(sh * 0.85))}")

    def _exposed(self, event):
        if self.first_paint is None and event.widget is self.root:
            self.first_paint = time.monotonic()

    def _focused(self, event):
        if event.widget is self.root and self.snap and time.time() - self.snap.read_at > 30 \
                and not self.pending:
            self.reload()

    def fit_width(self, *labels: tk.Label):
        """Wrap each label at its parent's width, so a long line (an error) wraps in a narrow
        window instead of running past the edge."""
        for lab in labels:
            parent = lab.master
            parent.bind('<Configure>', lambda e, l=lab: l.config(wraplength=max(1, e.width - 2)),
                        add='+')

    def label(self, parent, text, size=7, fg=None, bold=True, **kw) -> tk.Label:
        """fg is a palette key (default muted); the label sits on its parent's colour."""
        return style(tk.Label(parent, text=text, font=self.font(size, bold), anchor="w",
                              justify="left", **kw), bg=bg_key(parent), fg=fg or 'muted')

    def panel(self, parent, heading: str) -> Tuple[GlitchPanel, tk.Frame]:
        p = GlitchPanel(parent, 'panel')
        style(p.inner, bg='panel')            # so labels on it can ask bg_key(p.inner)
        inner = style(tk.Frame(p.inner, padx=self.px(12), pady=self.px(10)), bg='panel')
        inner.pack(fill="both", expand=True)
        self.label(inner, heading.upper(), 7, 'accent').pack(anchor="w")
        return p, inner

    # — views —
    def show(self, name: str, glitch: bool = True):
        if name == self.view_name:
            return
        for v in self.views.values():
            v.pack_forget()
        self.view_name = name
        if name not in self.views or name in ('log', 'apps'):
            if name in self.views:
                self.views[name].destroy()
            frame = style(tk.Frame(self.body), bg='bg')
            self.views[name] = frame
            {'main': self._build_main, 'settings': self._build_settings,
             'log': self._build_log, 'apps': self._build_apps}[name](frame)
        self.views[name].pack(fill="both", expand=True)
        if name == 'main' and self.snap:
            self.render()
        if glitch:
            self.glitch.now(self.title)

    def _build_main(self, f: tk.Frame):
        px = self.px
        top = style(tk.Frame(f), bg='bg')
        top.pack(fill="x")
        top.columnconfigure(0, weight=1, uniform="pc")
        top.columnconfigure(1, weight=1, uniform="pc")
        self.pc_panel, pc = self.panel(top, t('panel.this_pc'))
        self.pc_panel.grid(row=0, column=0, sticky="nsew", padx=(0, px(5)))
        self.pc_version = self.label(pc, "—", 12, 'text')
        self.pc_version.pack(anchor="w", pady=(px(4), 0))
        self.pc_detail = self.label(pc, "", 8, 'muted', bold=False, wraplength=px(250))
        self.pc_detail.pack(anchor="w")
        self.next_panel, nx = self.panel(top, t('panel.next'))
        self.next_panel.grid(row=0, column=1, sticky="nsew", padx=(px(5), 0))
        self.next_version = self.label(nx, "—", 12, 'text')
        self.next_version.pack(anchor="w", pady=(px(4), 0))
        self.next_detail = self.label(nx, "", 8, 'muted', bold=False, wraplength=px(250))
        self.next_detail.pack(anchor="w")

        self.changes_panel, ch = self.panel(f, t('panel.changes_current'))
        self.changes_head = ch.winfo_children()[0]
        self.changes_note = self.label(ch, "", 8, 'muted', bold=False, wraplength=px(780))
        self.changes_note.pack(anchor="w", pady=(px(2), px(6)))
        self.fit_width(self.changes_note)
        # the release notes (scrolls when there are many: several updates' worth)
        self.notes_box = style(tk.Frame(ch), bg='panel')
        notes = style(tk.Text(self.notes_box, font=self.font(9, False), relief="flat",
                              borderwidth=0, padx=0, pady=0, wrap="word", height=1,
                              highlightthickness=0, cursor="arrow", spacing1=px(1), spacing3=px(3)),
                      bg='panel', fg='text')
        bar = FlatScrollbar(self.notes_box, notes.yview, px(5))
        style(bar, bg='panel')
        notes.config(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        notes.pack(side="left", fill="both", expand=True)
        notes.tag_config('day', font=self.font(8), spacing1=px(6))
        notes.tag_config('note', lmargin1=px(4), lmargin2=px(18))
        notes.tag_config('when', font=self.font(8, False))
        follow(notes, lambda: (notes.tag_config('day', foreground=T["accent"]),
                               notes.tag_config('when', foreground=T["dim"])))
        notes.bind("<Button-1>", lambda _e: "break")       # read only, no text cursor
        self.notes_text = notes
        self.versions_head = self.label(ch, t('changes.versions').upper(), 7, 'accent')
        self.changes_grid = style(tk.Frame(ch), bg='panel')
        self.changes_grid.pack(side="bottom", fill="x", anchor="w")   # before the notes: they shrink

        info = style(tk.Frame(f), bg='bg')
        self.apps_line = self.label(info, "", 8, 'text', bold=False, wraplength=px(800))
        self.apps_line.pack(anchor="w")
        self.check_line = self.label(info, "", 8, 'muted', bold=False, wraplength=px(800))
        self.check_line.pack(anchor="w", pady=(px(2), 0))
        self.fit_width(self.apps_line, self.check_line)

        row = style(tk.Frame(f), bg='bg')
        b = self.buttons = {}
        b['restart'] = WolkButton(row, t('btn.restart'), self.on_restart, self.font(8), 'primary')
        b['check'] = WolkButton(row, t('btn.check'), self.on_check, self.font(8), 'ghost')
        b['rollback'] = WolkButton(row, t('btn.rollback'), self.on_rollback, self.font(8),
                                   'danger')
        b['log'] = WolkButton(row, t('btn.log'), lambda: self.show('log'), self.font(8), 'ghost')
        b['settings'] = WolkButton(row, t('btn.settings'), lambda: self.show('settings'),
                                   self.font(8), 'ghost')
        b['log'].pack(side="right")
        b['settings'].pack(side="right", padx=(0, px(8)))
        self.button_row = row
        # Pack order is space order in Tk: the buttons and the status lines go in first, from
        # the bottom, so a short window shrinks the release notes (they scroll) and never hides
        # Check now, Roll back, Settings or Log.
        row.pack(side="bottom", fill="x", pady=(px(12), 0))
        info.pack(side="bottom", fill="x", pady=(px(10), 0))
        self.changes_panel.pack(fill="both", expand=True, pady=(px(10), 0))

    def _layout_buttons(self):
        b, px = self.buttons, self.px
        for key in ('restart', 'check', 'rollback'):
            b[key].pack_forget()
        snap = self.snap
        if snap and snap.host.restart_changes:
            b['restart'].pack(side="left", padx=(0, px(8)))
        b['check'].pack(side="left", padx=(0, px(8)))
        b['rollback'].pack(side="left")

    # — rendering the snapshot —
    def running(self) -> bool:
        state = self.snap.state if self.snap else {}
        return bool(state.get('running')) and time.time() - (state.get('last_run') or 0) < 3 * 3600

    def render_status(self):
        snap = self.snap
        if snap is None:
            return
        host, state, running = snap.host, snap.state, self.running()
        if self.env.fake:
            status, colour = t('status.test_data'), 'gold'
        elif running:
            status = t({'downloading': 'status.downloading', 'flatpak': 'status.flatpak'}
                       .get(state.get('phase'), 'status.checking'))
            # A clock that moves, so a long download doesn't look frozen.
            status += " · " + elapsed(state.get('phase_since') or state.get('last_run'))
            colour = 'gold'
        elif host.booted is None:
            status, colour = t('status.no_image'), 'pink'
        elif host.rollback_queued:
            status, colour = t('status.rolled_back'), 'gold'
        elif host.update_ready:
            status, colour = t('status.ready'), 'accent'
        elif state.get('result') == 'available':
            status, colour = t('status.available'), 'accent'
        elif state.get('result') == 'failed':
            status, colour = t('status.failed'), 'pink'
        elif snap.held:
            status, colour = t('status.held', version=snap.held), 'gold'
        else:
            status, colour = t('status.up_to_date'), 'accent'
        style(self.status, fg=colour)
        self.status.config(text="● " + status)

    def render(self):
        snap = self.snap
        if snap is None:
            return
        self.render_status()
        if 'main' not in self.views:
            return
        host, state, running = snap.host, snap.state, self.running()
        # this PC
        if host.booted is not None:
            b = host.booted
            self.pc_version.config(text=t('pc.version', version=b.version or '?'))
            self.pc_detail.config(text='\n'.join(x for x in (
                t('pc.built', date=core.when(b.timestamp)) if b.timestamp else '',
                b.image) if x))
        else:
            cur = snap.current or {}
            self.pc_version.config(text=t('pc.version', version=cur.get('version') or '?'))
            self.pc_detail.config(text=t('pc.unknown', why=host.error))
        # next restart
        nxt = host.next_boot if host.restart_changes else None
        if nxt is not None:
            style(self.next_version, fg='accent' if host.update_ready else 'gold')
            self.next_version.config(text=t('pc.version', version=nxt.version or '?'))
            words = t('next.rollback', version=nxt.version) if host.rollback_queued else \
                t('next.staged', version=nxt.version)
            words = words.split(', ', 1)[-1]
            extra = [words]
            if nxt.timestamp:
                extra.append(t('pc.built', date=core.when(nxt.timestamp)))
            self.next_detail.config(text='\n'.join(extra))
        else:
            style(self.next_version, fg='dim')
            self.next_version.config(text="—")
            self.next_detail.config(text=t('next.same'))

        self._render_changes(snap)
        self._render_lines(snap, running)
        self._layout_buttons()
        b = self.buttons
        b['restart'].set_text(t('btn.restart') if host.update_ready else t('btn.restart_plain'))
        available = state.get('result') == 'available' and not host.update_ready
        b['check'].set_text(t('btn.download') if available else t('btn.check'))
        b['check'].set_enabled(not running and self.busy is None and host.booted is not None)
        b['rollback'].set_text(t('btn.undo_rollback') if host.rollback_queued
                               else t('btn.rollback'))
        b['rollback'].set_enabled(self.busy is None and (host.rollback is not None or
                                                         host.rollback_queued))
        b['restart'].set_enabled(self.busy is None)
        if running:
            self._watch()

    def _render_changes(self, snap: Snapshot):
        for w in self.changes_grid.winfo_children():
            w.destroy()
        self.change_rows = []
        self.note_rows = []
        self.notes_box.pack_forget()
        self.versions_head.pack_forget()
        px = self.px
        g = self.changes_grid
        heading = {'update': 'panel.changes_update', 'rollback': 'panel.changes_rollback',
                   'previous': 'panel.changes_current'}.get(snap.compare, 'panel.contents')
        self.changes_head.config(text=t(heading).upper())
        other = snap.other_dep
        note = ''
        if snap.compare == 'previous' and other is not None:
            note = t('changes.since', version=other.version or '?')
        elif snap.compare in ('update', 'rollback'):
            note = t('changes.update')
        elif snap.host.booted is not None and snap.compare == 'none':
            note = t('changes.no_previous')
        if other is not None and snap.other is None:
            note = t('changes.unreadable', version=other.version or '?')

        if snap.compare == 'none' or snap.other is None:
            self.changes_note.config(text=note)
            rows = release.diff(None, snap.current) if snap.current else []
            for i, c in enumerate(rows):
                self._row(g, i, c.name, '', c.new, 'same')
            return
        if snap.compare == 'previous':
            old, new = snap.other, snap.current
        else:
            old, new = snap.current, snap.other

        # the release notes first: what's new in words, then the versions
        if snap.compare == 'rollback':        # what rolling back undoes: no "seen" for that
            notes = release.new_notes(new, old)
        else:
            notes = release.new_notes(old, new, self.seen_notes)
        # and the pull requests merged into it, from the build's own git history
        prs = release.new_prs(new, old) if snap.compare == 'rollback' else \
            release.new_prs(old, new)
        if notes:
            note = {'previous': t('changes.notes_since', version=other.version or '?')
                    if other is not None else '',
                    'update': t('changes.notes_update'),
                    'rollback': t('changes.notes_rollback')}[snap.compare]
        elif release.notes_of(old if snap.compare == 'rollback' else new) is None:
            note = (note + " " if note else "") + t('changes.no_notes')
        if notes or prs:
            self._render_notes(notes, prs)
            self.versions_head.pack(side="bottom", anchor="w", pady=(px(8), px(4)),
                                    after=self.changes_grid)
            self.notes_box.pack(fill="both", expand=True, after=self.versions_head)
        self.changes_note.config(text=note)

        changes = release.diff(old, new)
        moved = [c for c in changes if c.kind != 'same']
        same = [c for c in changes if c.kind == 'same']
        if not moved:
            self.label(g, t('changes.none'), 8, 'text', bold=False).grid(
                row=0, column=0, columnspan=3, sticky="w")
        for i, c in enumerate(moved):
            self._row(g, i, c.name, c.old, c.new, c.kind)
        if same:
            self.label(g, t('changes.same', n=len(same)) + ": " +
                       core.short([c.name for c in same], 4), 7, 'dim', bold=False,
                       wraplength=px(760)).grid(row=len(moved) + 1, column=0, columnspan=3,
                                                sticky="w", pady=(px(6), 0))

    def _render_notes(self, notes: List[Dict[str, str]], prs: Optional[List[Dict]] = None):
        text = self.notes_text
        text.config(state="normal")
        text.delete("1.0", "end")
        self.pr_rows = []
        day = None
        for n in notes:
            if n['date'] != day:
                day = n['date']
                text.insert("end", ("\n" if text.index("end-1c") != "1.0" else "") +
                            core.day_from_iso(day) + "\n", 'day')
            words = release.note_text(n)
            text.insert("end", "•  " + words + "\n", 'note')
            self.note_rows.append(words)
        if prs:
            text.insert("end", ("\n" if text.index("end-1c") != "1.0" else "") +
                        t('changes.prs', n=len(prs)) + "\n", 'day')
            for p in prs:
                line = f"#{p['number']}  {p['title']}"
                text.insert("end", "•  " + line + "  ", 'note')
                text.insert("end", core.when(core.parse_time(p['merged'])) + "\n", 'when')
                self.pr_rows.append(line)
        text.delete("end-2c", "end-1c")                  # no empty line at the bottom
        text.config(state="disabled")
        text.yview_moveto(0)

    def _row(self, g, i, name, old, new, kind):
        px = self.px
        self.change_rows.append((name, old, new, kind))
        self.label(g, name, 9, 'text', bold=kind != 'same').grid(row=i, column=0, sticky="w",
                                                                    padx=(0, px(18)))
        if kind == 'same':
            self.label(g, new, 9, 'muted', bold=False).grid(row=i, column=1, sticky="w")
            return
        if kind == 'added':
            text, colour = f"{new}  {t('changes.added').upper()}", 'gold'
        elif kind == 'removed':
            text, colour = f"{old}  {t('changes.removed').upper()}", 'pink'
        else:
            text, colour = f"{old}  →  {new}", 'accent'
        self.label(g, text, 9, colour, bold=False).grid(row=i, column=1, sticky="w")

    def _render_lines(self, snap: Snapshot, running: bool):
        state, conf = snap.state, snap.conf
        # apps
        if not conf.flatpak:
            apps = t('apps.off')
        else:
            parts = []
            for label, result in ((t('apps.system'), state.get('flatpak')),
                                  (t('apps.yours'), snap.user_state.get('flatpak'))):
                if not isinstance(result, dict):
                    parts.append(f"{label}: {t('apps.not_yet')}")
                elif result.get('ok') is False:
                    parts.append(f"{label}: " + t('apps.failed', when=core.when(result.get('at')),
                                                  why=explain(result.get('error'))))
                elif result.get('ok') is None:
                    parts.append(f"{label}: " + t('apps.unknown', when=core.when(result.get('at')),
                                                  why=explain(result.get('error'))))
                elif result.get('updated'):
                    parts.append(f"{label}: " + t('apps.updated', n=len(result['updated']),
                                                  when=core.when(result.get('at')),
                                                  names=core.short(result['updated'])))
                else:
                    parts.append(f"{label}: " + t('apps.none', when=core.when(result.get('at'))))
            apps = '   ·   '.join(parts)
        self.apps_line.config(text=t('panel.apps').upper() + "   " + apps)
        # checks
        lines = []
        if snap.held and state.get('result') != 'available':
            lines.append(t('check.held', version=snap.held))
        if state.get('result') == 'failed' and state.get('error'):
            lines.append(t('check.failed', why=explain(state['error'])))
        elif state.get('last_check'):
            lines.append(t('check.last', when=core.when(state['last_check'])))
        else:
            lines.append(t('check.never'))
        if state.get('result') == 'postponed' and state.get('reason'):
            key, args = state.get('reason_key'), state.get('reason_args')
            why = t(key, **args) if key in EN and isinstance(args, dict) else state['reason']
            lines.append(t('check.postponed', why=why))
        if not snap.system_install and not self.env.fake:
            lines.append(t('check.direct'))
        elif not conf.automatic:
            lines.append(t('check.off'))
        else:
            if conf.mode == NOTIFY:
                lines.append(t('check.notify_only'))
            if state.get('last_check') and not running:
                lines.append(t('check.next', when=core.when(state['last_check']
                                                            + conf.every_hours * 3600)))
        if snap.conf_warnings:
            lines.append(t('set.conf_warnings', lines='; '.join(snap.conf_warnings)))
        style(self.check_line, fg='pink' if state.get('result') == 'failed' else 'muted')
        self.check_line.config(text=' '.join(lines))

    def say(self, text: str, error: bool = False, good: bool = False):
        style(self.message, fg='pink' if error else 'accent' if good
                            else 'muted')
        self.message.config(text=text)
        if error and report_problem.available():
            self.report_button.pack(side="right", padx=(self.px(8), 0))
        else:
            self.report_button.pack_forget()
        if error:
            self.glitch.now(self.title, self.changes_panel if 'main' in self.views else
                            self.title, strong=True)

    def on_report(self):
        """Write the redacted report, open it, and ask before opening GitHub. Sends nothing."""
        self.report_button.set_enabled(False)
        self.say(t('msg.report_working'))

        def make():
            return report_problem.make_report(APP_SLUG)

        def done(result):
            self.report_button.set_enabled(True)
            if isinstance(result, Exception):
                self.say(t('msg.report_failed'), error=True)
                return
            report_problem.open_with_desktop(result['file'])
            where = report_problem.short_path(result['file'])
            self.say(t('msg.report_saved', file=where))
            url = result.get('url', '')

            def answered(key):
                if key != 'open':
                    return
                if not report_problem.open_with_desktop(url):
                    self.say(t('msg.report_no_browser', file=where), error=True)
            self.ask(t('btn.report'), t('msg.report_ask', file=where),
                     [('cancel', t('btn.cancel'), 'ghost'),
                      ('open', t('btn.report_open'), 'primary')], answered)
        self.work(make, done)

    # — threads —
    def work(self, fn: Callable[[], Any], done: Callable[[Any], None]):
        """Run fn in a thread and done(result) back in Tk's loop."""
        self.pending += 1

        def worker():
            try:
                result = fn()
            except Exception as exc:          # noqa: BLE001 - shown, and logged
                log.exception("background work failed")
                result = exc
            self.jobs.put((done, result))

        threading.Thread(target=worker, daemon=True).start()
        if self._poll_id is None:
            self._poll_id = self.root.after(40, self._poll)

    def _poll(self):
        self._poll_id = None
        while True:
            try:
                done, result = self.jobs.get_nowait()
            except queue.Empty:
                break
            self.pending -= 1
            done(result)
        if self.pending > 0:
            self._poll_id = self.root.after(40, self._poll)

    def reload(self, then: Optional[Callable[[], None]] = None):
        def done(result):
            if isinstance(result, Exception):
                self.say(t('msg.failed', why=explain(result)), error=True)
                return
            first = self.snap is None
            self.snap = result
            self._record_seen(result)
            if self.view_name == 'main':
                self.render()
            else:
                self.render_status()
            if first and 'main' in self.views:
                self.glitch.now(self.changes_panel)
            if then:
                then()

        self.work(lambda: gather(self.env), done)

    def _record_seen(self, snap: Snapshot):
        """Remember the notes of the version this PC runs, once per window: the next time,
        notes after these are the new ones (release.new_notes)."""
        ids = release.note_ids(snap.current)
        if self._seen_recorded or not ids or snap.host.booted is None:
            return
        self._seen_recorded = True
        ustate = load_json(user_state_path())
        ustate['seen_notes'] = ids
        save_json(user_state_path(), ustate)

    def _watch(self):
        """While a background check runs, re-read the state every 2 s (nothing otherwise)."""
        if self._watch_id is None:
            self._watch_id = self.root.after(2000, self._watched)

    def _watched(self):
        self._watch_id = None
        if self.pending:
            self._watch()
            return
        before = self.snap.state if self.snap else {}

        def then():
            st = self.snap.state
            if st.get('running'):
                return
            if self.busy == 'check' and (st.get('last_run') or 0) < self.check_started - 1:
                # the unit hasn't started its run yet: the state still holds the last run's
                # result, not this one's
                if time.time() - self.check_started < 120:
                    self._watch()
                    return
            if before.get('running') or self.busy == 'check':
                self.busy = None
                self.report_check(st)
                self.render()

        self.reload(then)

    # — actions —
    def test_data(self) -> bool:
        if self.env.fake:
            self.say(t('msg.test_data'))
            self.glitch.now(self.title)
            return True
        return False

    def on_check(self):
        snap = self.snap
        if snap is None or self.busy or self.test_data():
            return
        mode = 'stage' if (snap.conf.mode == STAGE or
                           snap.state.get('result') == 'available') else 'check'
        self.busy = 'check'
        self.say(t('msg.checking'))
        style(self.status, fg='gold')
        self.status.config(text="● " + t('status.checking'))
        self.buttons['check'].set_enabled(False)
        self.glitch.now(self.title)
        self.check_started = time.time()
        if snap.system_install:
            self.work(lambda: self._start_unit(mode), self._unit_started)
            if snap.conf.flatpak and mode == 'stage':
                self.work(self._user_flatpak, lambda _r: None)
        else:
            self.work(lambda: system_run(self.env, now_mode=mode, state_path=direct_state_path(),
                                         flatpak_scope='user'), self._direct_done)

    def _start_unit(self, mode: str):
        code, out, err = run(['systemctl', 'start', '--no-block',
                              f'spark-update-now@{mode}.service'], timeout=120)
        if code != 0 and os.path.isfile(HELPER):
            code, out, err = run(['pkexec', HELPER, mode], timeout=300)
        return code, (err or out).strip()

    def _unit_started(self, result):
        if isinstance(result, Exception) or result[0] != 0:
            self.busy = None
            why = result if isinstance(result, Exception) else result[1] or f"exit {result[0]}"
            self.say(t('msg.check_failed', why=why), error=True)
            self.render()
            return
        self.say(t('msg.check_started'))
        self.watch_until = time.time() + 3 * 3600
        self._watch()

    def _user_flatpak(self):
        ustate = load_json(user_state_path())
        ustate['flatpak'] = update_flatpak('user', run, time.time())
        save_json(user_state_path(), ustate)

    def _direct_done(self, result):
        self.busy = None
        if isinstance(result, Exception):
            self.say(t('msg.failed', why=explain(result)), error=True)
            return
        self.reload(lambda: self.report_check(self.snap.state))

    def report_check(self, st: Dict[str, Any]):
        res = st.get('result')
        if res == 'failed':
            self.say(t('msg.failed', why=explain(st.get('error'))), error=True)
        elif res == 'staged':
            self.say(t('msg.staged', version=st.get('staged_version', '')), good=True)
            self.glitch.now(self.title, self.next_panel, strong=True)
        elif res == 'available':
            self.say(t('msg.available', version=st.get('available_version', '')), good=True)
            self.glitch.now(self.title)
        elif res == 'up_to_date':
            self.say(t('msg.up_to_date'), good=True)
            self.glitch.now(self.title)

    def on_restart(self):
        if self.busy or self.test_data():
            return
        self.ask(t('restart.title'), t('restart.body'),
                 [('cancel', t('btn.cancel'), 'ghost'),
                  ('restart', t('btn.restart_plain'), 'primary')], self._restart_answer)

    def _restart_answer(self, key):
        if key != 'restart':
            return

        def done(ok):
            if ok is not True:
                self.say(t('msg.restart_failed'), error=True)

        self.work(restart_pc, done)

    def on_rollback(self):
        snap = self.snap
        if snap is None or self.busy or self.test_data():
            return
        host = snap.host
        if host.rollback_queued:
            self._do_rollback(undo=True)
            return
        old = host.rollback
        if old is None or host.booted is None:
            return
        self.ask(t('rollback.title'),
                 t('rollback.body', old=old.version or '?', date=core.day(old.timestamp),
                   current=host.booted.version or '?'),
                 [('cancel', t('btn.cancel'), 'ghost'),
                  ('rollback', t('rollback.go'), 'danger')],
                 lambda key: self._do_rollback() if key == 'rollback'
                 else self.say(t('msg.cancelled')))

    def _do_rollback(self, undo: bool = False):
        self.busy = 'rollback'
        self.render()

        def go():
            if os.path.isfile(HELPER):
                code, out, err = run(['pkexec', HELPER, 'rollback'], timeout=900)
                return code, (err or out).strip()
            return do_rollback(self.env)

        def done(result):
            self.busy = None
            if isinstance(result, Exception) or result[0] != 0:
                why = result if isinstance(result, Exception) else result[1]
                if not isinstance(result, Exception) and result[0] in (126, 127):
                    why = why or "no permission"
                self.say(t('msg.rollback_failed', why=why or '?'), error=True)
                self.render()
                return

            def after():
                host = self.snap.host
                if undo or not host.rollback_queued:
                    self.say(t('msg.unrolled'), good=True)
                    return
                version = host.next_boot.version if host.next_boot else '?'
                self.say(t('msg.rolled_back', version=version), good=True)
                self.glitch.now(self.title, self.next_panel, strong=True)
                self.ask(t('restart.title'), t('rollback.restart_now', version=version),
                         [('later', t('rollback.later'), 'ghost'),
                          ('restart', t('btn.restart_plain'), 'primary')],
                         self._restart_answer)

            self.reload(after)

        self.work(go, done)

    def ask(self, title, body, buttons, on_answer):
        if self.dialog is not None and self.dialog.winfo_exists():
            return

        def answered(key):
            self.dialog = None
            on_answer(key)

        self.dialog = Dialog(self, title, body, buttons, answered)

    # — settings —
    def _build_settings(self, f: tk.Frame):
        px = self.px
        snap = self.snap
        conf = snap.conf if snap else load_system(self.env)[0]
        self.edit = SystemSettings(conf.automatic, conf.mode, conf.every_hours, conf.flatpak,
                                   conf.apps_channel)
        self.edit_prefs = UserPrefs(self.prefs.notify, self.prefs.remind_hours, self.prefs.glitch)
        can_system = (self.env.fake or os.path.isfile(HELPER))

        p, sysp = self.panel(f, t('set.system'))
        p.pack(fill="x")

        def setter(obj, attr):
            return lambda v: setattr(obj, attr, v)

        self.set_widgets = {}
        w = self.set_widgets
        w['automatic'] = Toggle(sysp, t('set.automatic'), self.edit.automatic,
                                setter(self.edit, 'automatic'), self.font(8))
        w['automatic'].pack(anchor="w", pady=(px(8), 0))
        self.label(sysp, t('set.automatic_note'), 8, 'muted', bold=False,
                   wraplength=px(700)).pack(anchor="w", pady=(px(2), px(8)))
        line = style(tk.Frame(sysp), bg='panel')
        line.pack(anchor="w", pady=(0, px(6)))
        self.label(line, t('set.every').upper(), 7).pack(side="left", padx=(0, px(10)))
        w['every'] = Segmented(line, [(t('set.hours', n=h), h) for h in EVERY_HOURS],
                               self.edit.every_hours, setter(self.edit, 'every_hours'),
                               self.font(8))
        w['every'].pack(side="left")
        line = style(tk.Frame(sysp), bg='panel')
        line.pack(anchor="w", pady=(0, px(6)))
        self.label(line, t('set.mode').upper(), 7).pack(side="left", padx=(0, px(10)))
        w['mode'] = Segmented(line, [(t('set.mode.stage'), STAGE), (t('set.mode.notify'), NOTIFY)],
                              self.edit.mode, setter(self.edit, 'mode'), self.font(8))
        w['mode'].pack(side="left")
        w['flatpak'] = Toggle(sysp, t('set.flatpak'), self.edit.flatpak,
                              setter(self.edit, 'flatpak'), self.font(8))
        w['flatpak'].pack(anchor="w", pady=(px(2), px(6)))
        booted = self.snap.host.booted if self.snap else None
        self.channel_now = channel_of(booted.image) if booted is not None else ''
        self.channel_edit = self.channel_now or 'testing'
        self.channel_can = bool(can_system and booted is not None and not self.env.fake
                                and os.path.isfile(HELPER))
        line = style(tk.Frame(sysp), bg='panel')
        line.pack(anchor="w", pady=(0, px(2)))
        self.label(line, t('set.channel').upper(), 7).pack(side="left", padx=(0, px(10)))
        w['channel'] = Segmented(line, [(t('set.channel.stable'), 'stable'),
                                        (t('set.channel.testing'), 'testing')],
                                 self.channel_edit, self.set_channel, self.font(8))
        w['channel'].pack(side="left")
        self.label(sysp, t('set.channel_note') if self.channel_now
                   else t('set.channel_none'), 7, 'muted', bold=False,
                   wraplength=px(700)).pack(anchor="w", pady=(0, px(6)))
        self.label(sysp, t('set.admin_note') if can_system else t('set.no_helper'), 7,
                   'dim' if can_system else 'gold', bold=False,
                   wraplength=px(540)).pack(anchor="w")
        if not can_system:
            for key in ('automatic', 'flatpak'):
                w[key].unbind("<ButtonRelease-1>")
                style(w[key], fg='dim')
                w[key].config(cursor="arrow")

        p2, user = self.panel(f, t('set.user'))
        p2.pack(fill="x", pady=(px(10), 0))
        w['notify'] = Toggle(user, t('set.notify'), self.edit_prefs.notify,
                             setter(self.edit_prefs, 'notify'), self.font(8))
        w['notify'].pack(anchor="w", pady=(px(8), px(6)))
        line = style(tk.Frame(user), bg='panel')
        line.pack(anchor="w")
        self.label(line, t('set.remind').upper(), 7).pack(side="left", padx=(0, px(10)))
        w['remind'] = Segmented(line, [(t(f'set.remind.{h}'), h) for h in REMIND_HOURS],
                                self.edit_prefs.remind_hours,
                                setter(self.edit_prefs, 'remind_hours'), self.font(8))
        w['remind'].pack(side="left")

        row = style(tk.Frame(f), bg='bg')
        row.pack(fill="x", pady=(px(12), 0))
        WolkButton(row, t('btn.save'), self.on_save, self.font(8), 'primary').pack(side="left")
        WolkButton(row, t('btn.back'), lambda: self.show('main'), self.font(8),
                   'ghost').pack(side="left", padx=(px(8), 0))
        self.can_system = can_system

    def set_channel(self, value):
        self.channel_edit = value

    def _switch_channel(self):
        """After the settings are saved: follow the other channel, if you picked it."""
        want = self.channel_edit
        if not self.channel_can or want == self.channel_now:
            return
        self.busy = 'channel'
        self.render()

        def go():
            code, out, err = run(['pkexec', HELPER, 'channel', want], timeout=3 * 3600)
            return code, (err or out).strip()

        def done(result):
            self.busy = None
            if isinstance(result, Exception) or result[0] != 0:
                why = result if isinstance(result, Exception) else \
                    result[1] or ("cancelled" if result[0] in (126, 127) else f"exit {result[0]}")
                self.say(t('msg.channel_failed', why=why), error=True)
                self.render()
                return
            self.say(t('msg.channel_switched', channel=t(f'set.channel.{want}')), good=True)
            self.glitch.now(self.title)
            self.reload()

        self.work(go, done)

    def on_save(self):
        self.prefs = self.edit_prefs
        save_prefs(self.prefs)
        conf = self.snap.conf if self.snap else load_system(self.env)[0]
        if not self.can_system or as_args(conf) == as_args(self.edit):
            self.say(t('msg.saved'), good=True)
            self._switch_channel()
            return
        wanted = self.edit

        def go():
            if self.env.fake:
                write_system(self.env, wanted)
                return 0, ''
            code, out, err = run(['pkexec', HELPER, 'set', *as_args(wanted)], timeout=300)
            return code, (err or out).strip()

        def done(result):
            if isinstance(result, Exception) or result[0] != 0:
                why = result if isinstance(result, Exception) else \
                    result[1] or ("cancelled" if result[0] in (126, 127) else f"exit {result[0]}")
                self.say(t('msg.save_failed', why=why), error=True)
                return
            self.say(t('msg.saved'), good=True)
            self.glitch.now(self.title)
            self.reload()
            self._switch_channel()

        self.work(go, done)

    # — app updates (Spark Apps) —
    def _build_apps(self, f: tk.Frame):
        px = self.px
        self.apps_summary = liveapps.read(self.env)
        p, inner = self.panel(f, t('apps.heading'))
        p.pack(fill="both", expand=True)
        intro = self.label(inner, t('apps.intro'), 8, 'muted', bold=False, wraplength=px(780))
        intro.pack(anchor="w", pady=(px(4), px(2)))
        self.fit_width(intro)
        self.apps_checked = self.label(inner, "", 7, 'dim', bold=False, wraplength=px(780))
        self.apps_checked.pack(anchor="w", pady=(0, px(6)))
        self.fit_width(self.apps_checked)
        self.apps_grid = style(tk.Frame(inner), bg='panel')
        self.apps_grid.pack(fill="x", anchor="w")
        self.render_apps()
        row = style(tk.Frame(f), bg='bg')
        row.pack(fill="x", pady=(px(12), 0))
        self.apps_now_button = WolkButton(row, t('btn.apps_now'), self.on_apps_now,
                                              self.font(8), 'primary')
        self.apps_now_button.pack(side="left")
        self.apps_now_button.set_enabled(self.apps_summary.installed)
        WolkButton(row, t('btn.back'), lambda: self.show('main'), self.font(8),
                   'ghost').pack(side="left", padx=(px(8), 0))

    def render_apps(self):
        px, summary = self.px, self.apps_summary
        for child in self.apps_grid.winfo_children():
            child.destroy()
        self.app_rows: List[Tuple[str, str, str]] = []      # for tests: slug, version, state
        if summary.last_check:
            result = t(f'apps.result.{summary.result}') \
                if summary.result in ('ok', 'offline', 'refused', 'failed') else '?'
            self.apps_checked.config(text=t('apps.checked', when=core.when(summary.last_check),
                                            result=result))
        else:
            self.apps_checked.config(text=t('apps.never'))
        if not summary.rows:
            self.label(self.apps_grid, t('apps.no_rows') if os.path.isdir(
                self.env.path(liveapps.IMAGE_DIR)) else t('apps.not_installed'), 8, 'muted',
                bold=False, wraplength=px(700)).pack(anchor="w", pady=(px(6), 0))
            return
        for i, app in enumerate(summary.rows):
            if app.use == 'builtin':
                state, colour = t('apps.state.held'), 'gold'
            elif app.error:
                state, colour = t('apps.state.error', why=app.error), 'pink'
            elif app.waiting:
                state, colour = t('apps.state.needs_os', version=app.latest), 'gold'
            elif app.newer:
                state, colour = t('apps.state.newer', version=app.latest), 'accent'
            else:
                state, colour = t('apps.state.current'), 'muted'
            version = t('apps.versions' if app.on_live else 'apps.versions_builtin',
                        version=app.running)
            self.app_rows.append((app.slug, app.running, state))
            cell = style(tk.Frame(self.apps_grid), bg='panel')
            cell.grid(row=i, column=0, sticky="ew", pady=(0, px(8)))
            self.apps_grid.columnconfigure(0, weight=1)
            self.label(cell, app.name, 9, 'text').pack(anchor="w")
            self.label(cell, version, 8, 'muted', bold=False).pack(anchor="w")
            line = self.label(cell, state, 8, colour, bold=False, wraplength=px(560))
            line.pack(anchor="w")
            self.fit_width(line)
            if app.live or app.use == 'builtin':
                verb, key = ('use-live', 'btn.use_live') if app.use == 'builtin' \
                    else ('use-builtin', 'btn.use_builtin')
                WolkButton(self.apps_grid, t(key),
                           lambda a=app, v=verb: self.on_app_switch(a, v), self.font(8),
                           'ghost').grid(row=i, column=1, sticky="ne", padx=(px(10), 0))

    def _reload_apps(self):
        if self.view_name == 'apps':
            self.apps_summary = liveapps.read(self.env)
            self.render_apps()

    def on_apps_now(self):
        if self.busy or self.test_data():
            return
        before = liveapps.installed_versions(self.apps_summary)
        self.busy = 'apps'
        self.say(t('msg.apps_working'))
        self.apps_now_button.set_enabled(False)

        def done(result):
            self.busy = None
            self.apps_now_button.set_enabled(True)
            if isinstance(result, Exception) or result[0] != 0:
                why = result if isinstance(result, Exception) else result[1] or f"exit {result[0]}"
                self._reload_apps()
                self.say(t('msg.apps_failed', why=why), error=True)
                return
            self._reload_apps()
            names = {r.slug: r.name for r in self.apps_summary.rows}
            gone = liveapps.changed(before, liveapps.installed_versions(self.apps_summary))
            if gone:
                self.say(t('msg.apps_done', apps=', '.join(names.get(s, s) for s in gone)),
                         good=True)
                self.glitch.now(self.title)
            elif self.apps_summary.result in ('offline', 'refused', 'failed'):
                self.say(t('msg.apps_failed', why=t(f'apps.result.{self.apps_summary.result}')),
                         error=self.apps_summary.result != 'offline')
            else:
                self.say(t('msg.apps_none'), good=True)

        self.work(lambda: liveapps.start('update'), done)

    def on_app_switch(self, app, verb: str):
        if self.busy or self.test_data():
            return
        self.busy = 'apps'

        def done(result):
            self.busy = None
            if isinstance(result, Exception) or result[0] != 0:
                why = result if isinstance(result, Exception) else result[1] or f"exit {result[0]}"
                self.say(t('msg.apps_failed', why=why), error=True)
                return
            self._reload_apps()
            self.say(t('msg.apps_switched', app=app.name,
                       which=t('which.builtin' if verb == 'use-builtin' else 'which.live')),
                     good=True)

        self.work(lambda: liveapps.start(verb, app.slug), done)

    # — the log —
    def _build_log(self, f: tk.Frame):
        px = self.px
        box = style(tk.Frame(f, padx=1, pady=1), bg='line')
        box.pack(fill="both", expand=True)
        text = style(tk.Text(box, font=self.font(8, False), relief="flat", borderwidth=0,
                             padx=px(10), pady=px(8), wrap="word", highlightthickness=0),
                     bg='out_bg', fg='text', insertbackground='accent')
        bar = FlatScrollbar(box, text.yview, px(6))      # Tk's own scrollbar looks like 1995
        text.config(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        text.tag_config('h', font=self.font(8))
        follow(text, lambda: (text.tag_config('h', foreground=T["accent"]),
                              text.tag_config('cmd', foreground=T["sky"]),
                              text.tag_config('err', foreground=T["pink"])))
        for heading, path in ((t('log.system'), self.env.path(SYSTEM_LOG)),
                              (t('log.user'), core.user_log_path())):
            text.insert('end', f"{heading.upper()}  {path}\n", 'h')
            lines = tail(path)
            if not lines:
                text.insert('end', t('log.empty') + "\n\n")
                continue
            for ln in lines:
                tag = 'cmd' if ' $ ' in ln else 'err' if ('ERROR' in ln or 'exit 1' in ln) else ''
                text.insert('end', ln + "\n", tag)
            text.insert('end', "\n")
        text.config(state="disabled")
        text.see('end')
        self.log_text = text
        row = style(tk.Frame(f), bg='bg')
        row.pack(fill="x", pady=(px(10), 0))
        WolkButton(row, t('btn.back'), lambda: self.show('main'), self.font(8),
                   'ghost').pack(side="left")

    # — lifetime —
    def close(self):
        try:
            if self.root.state() == 'normal':
                save_json(os.path.join(core.config_dir(), 'window.json'),
                          {'geometry': self.root.geometry()})
        except tk.TclError:
            pass
        self.root.destroy()

    def run(self):
        self.root.mainloop()
