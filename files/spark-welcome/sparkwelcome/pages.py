"""The ten steps. Each one only draws and reacts; the work happens in catalog, flatpak,
windows, drives and checks, in background threads started through App.bg."""

import os
import threading
import time
from typing import Any, Dict, List, Optional

import tkinter as tk

from . import APP_NAME, catalog as catalog_mod, checks, core, drives, flatpak, switch, windows
from .strings import LANG, t
from .widgets import (T, GlitchPanel, GlitchText, Segmented, Strip, Toggle, WolkButton, bg_key,
                      style)


class Scroller(tk.Frame):
    """A page that scrolls: the wheel anywhere in the window, or the thin bar on the right."""

    def __init__(self, parent: tk.Misc, app):
        super().__init__(parent)
        style(self, bg='bg')
        self.app = app
        self.bar = style(tk.Canvas(self, width=app.px(6), highlightthickness=0, bd=0), bg='bg')
        self.bar.pack(side="right", fill="y", padx=(0, app.px(4)))
        self.canvas = style(tk.Canvas(self, highlightthickness=0, bd=0), bg='bg')
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = style(tk.Frame(self.canvas), bg='bg')
        self.window = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda _e: self._region())
        self.canvas.bind("<Configure>", self._resized)
        self.canvas.configure(yscrollcommand=self._yset)
        self.bar.bind("<ButtonPress-1>", self._drag)
        self.bar.bind("<B1-Motion>", self._drag)
        self.lo, self.hi = 0.0, 1.0
        T.on_change(self._restyle)      # the thin bar is drawn with the current palette

    def _restyle(self):
        self._yset(self.lo, self.hi)

    def _resized(self, event):
        self.canvas.itemconfigure(self.window, width=event.width)
        self._region()

    def _region(self):
        height = max(self.inner.winfo_reqheight(), self.canvas.winfo_height())
        self.canvas.configure(scrollregion=(0, 0, self.canvas.winfo_width(), height))

    def _yset(self, lo, hi):
        self.lo, self.hi = float(lo), float(hi)
        self.bar.delete("all")
        if self.hi - self.lo >= 0.999:
            return
        h = self.bar.winfo_height()
        w = int(self.bar.cget("width"))
        self.bar.create_rectangle(w // 2 - 1, 0, w // 2, h, fill=T["line"], width=0)
        self.bar.create_rectangle(0, int(self.lo * h), w, max(int(self.lo * h) + 8,
                                                              int(self.hi * h)),
                                  fill=T["line2"], width=0)

    def _drag(self, event):
        span = self.hi - self.lo
        h = max(1, self.bar.winfo_height())
        self.canvas.yview_moveto(max(0.0, min(1.0 - span, event.y / h - span / 2)))

    def scroll(self, units: int):
        if self.inner.winfo_reqheight() > self.canvas.winfo_height():
            self.canvas.yview_scroll(units, "units")

    def top(self):
        self.canvas.yview_moveto(0)


class Page(tk.Frame):
    """A page: a scrolling column with "STEP N OF M" and a heading. Subclasses fill build()."""
    key = ''

    def __init__(self, parent: tk.Misc, app):
        super().__init__(parent)
        style(self, bg='bg')
        self.app = app
        self.px = app.px
        self.heading: Optional[GlitchText] = None
        self.scroller = Scroller(self, app)
        self.scroller.pack(fill="both", expand=True)
        self.col = style(tk.Frame(self.scroller.inner), bg='bg')
        self.col.pack(fill="both", expand=True, padx=self.px(28), pady=(self.px(22), self.px(28)))
        self.wrap = self.px(660)
        if self.key in self.app.order:
            self.micro(t('nav.step', n=self.app.order.index(self.key) + 1, total=len(self.app.order)),
                       colour='accent', pady=(0, 4))
        self.build()

    def build(self):
        raise NotImplementedError

    def shown(self):
        """Called each time the page comes to the front."""

    def scroll(self, units: int):
        self.scroller.scroll(units)

    # building blocks
    def title(self, text: str, parent: Optional[tk.Misc] = None) -> GlitchText:
        parent = parent or self.col
        heading = GlitchText(parent, text.upper(), self.app.tkfont(17), bg_key(parent))
        heading.pack(anchor="w", pady=(0, self.px(10)))
        if self.heading is None:
            self.heading = heading
            self.app.glitch.add(heading)
        return heading

    def para(self, text: str, parent: Optional[tk.Misc] = None, muted: bool = False,
             size: int = 10, pady=(0, 10), colour: Optional[str] = None,
             wrap: Optional[int] = None) -> tk.Label:
        parent = parent or self.col
        label = style(tk.Label(parent, text=text, font=self.app.font(size, False),
                               justify="left", anchor="w", wraplength=wrap or self.wrap),
                      bg=bg_key(parent), fg=colour or ('muted' if muted else 'text'))
        label.pack(anchor="w", fill="x", pady=(self.px(pady[0]), self.px(pady[1])))
        return label

    def micro(self, text: str, parent: Optional[tk.Misc] = None, colour: str = 'dim',
              pady=(14, 6)) -> tk.Label:
        """colour is a palette key."""
        parent = parent or self.col
        label = style(tk.Label(parent, text=text.upper(), font=self.app.font(8), anchor="w"),
                      bg=bg_key(parent), fg=colour)
        label.pack(anchor="w", fill="x", pady=(self.px(pady[0]), self.px(pady[1])))
        return label

    def button(self, parent: tk.Misc, text: str, command, variant: str = "ghost",
               side: str = "left") -> WolkButton:
        btn = WolkButton(parent, text, command, self.app.font(9), variant)
        btn.pack(side=side, padx=(0, self.px(8)))
        return btn

    def row(self, parent: Optional[tk.Misc] = None, pady=(6, 0)) -> tk.Frame:
        parent = parent or self.col
        frame = style(tk.Frame(parent), bg=bg_key(parent))
        frame.pack(anchor="w", fill="x", pady=(self.px(pady[0]), self.px(pady[1])))
        return frame

    def panel(self, parent: Optional[tk.Misc] = None, pady=(0, 8)) -> GlitchPanel:
        parent = parent or self.col
        box = GlitchPanel(parent, 'panel')
        style(box.inner, bg='panel')          # so children can ask bg_key(box.inner)
        box.pack(fill="x", pady=(self.px(pady[0]), self.px(pady[1])))
        return box

    def todo(self, text: str, parent: Optional[tk.Misc] = None) -> GlitchPanel:
        """The "what to do here" box under a step's introduction."""
        box = self.panel(parent, pady=(4, 12))
        inner = style(tk.Frame(box.inner), bg='panel')
        inner.pack(fill="x", padx=self.px(12), pady=self.px(9))
        self.micro(t('step.todo'), inner, colour='gold', pady=(0, 3))
        self.para(text, inner, size=9, pady=(0, 0), wrap=self.px(620))
        return box

    def card(self, title: str, text: str, parent: Optional[tk.Misc] = None,
             button: Optional[tuple] = None, title_colour: str = 'accent') -> tk.Frame:
        """A panel with a title line, a paragraph and, if given, one (label, command) button.
        title_colour is a palette key."""
        box = self.panel(parent, pady=(0, 6))
        inner = style(tk.Frame(box.inner), bg='panel')
        inner.pack(fill="x", padx=self.px(12), pady=self.px(8))
        head = style(tk.Frame(inner), bg='panel')
        head.pack(fill="x")
        style(tk.Label(head, text=title, font=self.app.font(9), anchor="w", justify="left",
                       wraplength=self.px(470)), bg='panel', fg=title_colour).pack(side="left")
        if button:
            WolkButton(head, button[0], button[1], self.app.font(8), padx=8,
                       pady=2).pack(side="right")
        style(tk.Label(inner, text=text, font=self.app.font(8, False),
                 anchor="w", justify="left", wraplength=self.px(600)), bg='panel', fg='text').pack(
                     fill="x", pady=(self.px(2), 0))
        return inner

    @staticmethod
    def clear(frame: tk.Misc):
        for child in frame.winfo_children():
            child.destroy()


# ─── 1. Welcome ───────────────────────────────────────────────

class WelcomePage(Page):
    key = 'welcome'

    def build(self):
        px = self.px
        top = style(tk.Frame(self.col), bg='bg')
        top.pack(fill="x")
        self.bot = None
        size = 320 if self.app.scale >= 1.75 else 240 if self.app.scale >= 1.25 else 160
        image_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                  'icons', f'sparkos-bot-{size}.png')
        if os.path.isfile(image_path):
            try:
                self.bot = tk.PhotoImage(master=self, file=image_path)
                style(tk.Label(top, image=self.bot), bg='bg').pack(side="left", anchor="n",
                                                                padx=(0, px(22)))
            except tk.TclError:
                self.bot = None
        text = style(tk.Frame(top), bg='bg')
        text.pack(side="left", fill="both", expand=True)
        self.title(t('welcome.title'), text)
        wrap = self.px(460)
        self.para(t('welcome.intro'), text, wrap=wrap)
        self.para(t('welcome.guide'), text, wrap=wrap)
        self.look_controls()
        self.micro(t('welcome.steps'))
        for i, name in enumerate(self.app.order[1:], 2):
            line = style(tk.Frame(self.col), bg='bg')
            line.pack(fill="x", pady=(0, px(4)))
            style(tk.Label(line, text=f"{i:02d}", font=self.app.font(9),
                     anchor="nw", width=3), bg='bg', fg='accent').pack(side="left", anchor="n")
            body = style(tk.Frame(line), bg='bg')
            body.pack(side="left", fill="x", expand=True)
            style(tk.Label(body, text=t(f'nav.{name}'),
                     font=self.app.font(9), anchor="w"), bg='bg', fg='text').pack(fill="x")
            style(tk.Label(body, text=t(f'welcome.step.{name}'),
                     font=self.app.font(8, False), anchor="w", justify="left",
                     wraplength=px(600)), bg='bg', fg='muted').pack(fill="x")
        bar = self.row(pady=(14, 0))
        self.start_btn = self.button(bar, t('welcome.start'), self.app.next, "primary")
        self.micro(t('welcome.how'))
        self.para(t('welcome.skip'), muted=True)


    def look_controls(self):
        """Theme and glitch, here and in Spark Settings: the same user file, so both show it."""
        theme, glitch = core.look_now()
        self.micro(t('look.title'))
        r = self.row(pady=(0, 4))
        style(tk.Label(r, text=t('look.theme'), font=self.app.font(9), anchor='w', width=10),
              bg='bg', fg='text').pack(side='left')
        Segmented(r, [(t('look.dark'), 'dark'), (t('look.light'), 'light')], theme,
                  lambda v: core.save_appearance(theme=v), self.app.font(9)).pack(side='left')
        r = self.row(pady=(0, 4))
        style(tk.Label(r, text=t('look.glitch'), font=self.app.font(9), anchor='w', width=10),
              bg='bg', fg='text').pack(side='left')
        Segmented(r, [(t('look.on'), 'on'), (t('look.off'), 'off')], 'on' if glitch else 'off',
                  lambda v: core.save_appearance(glitch=(v == 'on')),
                  self.app.font(9)).pack(side='left')
        self.para(t('look.note'), muted=True, size=8, pady=(4, 6))


# ─── 2. What's different ──────────────────────────────────────

DIFFERENT = (('store', 'store'), ('games', ''), ('update', ''), ('letters', ''),
             ('password', ''), ('sandbox', ''), ('case', ''))


class DifferentPage(Page):
    key = 'different'

    def build(self):
        self.title(t('diff.title'))
        self.para(t('diff.intro'))
        self.todo(t('diff.todo'))
        for key, action in DIFFERENT:
            button = (t('diff.store.button'), lambda a=action: self.app.action(a)) if action else None
            self.card(t(f'diff.{key}.title'), t(f'diff.{key}'), button=button)


# ─── 3. What stays the same ───────────────────────────────────

SHORTCUTS = ('menu', 'switch', 'close', 'snap', 'desktop', 'lock', 'files', 'settings',
             'monitor', 'snip', 'clipboard', 'emoji', 'terminal', 'copy')


class FamiliarPage(Page):
    key = 'familiar'

    def build(self):
        px = self.px
        self.title(t('same.title'))
        self.para(t('same.intro'))
        self.todo(t('same.todo'))
        for key in ('taskbar', 'windows', 'files', 'mouse'):
            self.card(t(f'same.{key}.title'), t(f'same.{key}'))
        self.micro(t('same.keys'))
        box = self.panel(pady=(0, 6))
        grid = style(tk.Frame(box.inner), bg='panel')
        grid.pack(fill="x", padx=px(12), pady=px(8))
        grid.columnconfigure(1, weight=1)
        for row, key in enumerate(SHORTCUTS):
            style(tk.Label(grid, text=t(f'key.{key}'),
                     font=self.app.font(8), anchor="w", justify="left"), bg='panel', fg='accent').grid(
                         row=row, column=0, sticky="nw", padx=(0, px(14)), pady=px(2))
            style(tk.Label(grid, text=t(f'key.{key}.what'),
                     font=self.app.font(8, False), anchor="w", justify="left",
                     wraplength=px(380)), bg='panel', fg='text').grid(row=row, column=1, sticky="nw", pady=px(2))
        self.micro(t('welcome.swaps'))
        self.para(t('welcome.swaps.intro'), muted=True, size=9)
        for item in switch.SWAPS:
            box = self.panel(pady=(0, 6))
            inner = style(tk.Frame(box.inner), bg='panel')
            inner.pack(fill="x", padx=px(12), pady=px(8))
            head = style(tk.Frame(inner), bg='panel')
            head.pack(fill="x")
            style(tk.Label(head, text=item.name.upper(),
                     font=self.app.font(9), anchor="w"), bg='panel', fg='accent').pack(side="left")
            if switch.swap_installed(item):
                WolkButton(head, t('open'), lambda c=item.command: self.app.action(f'open:{c}'),
                           self.app.font(8), padx=8, pady=2).pack(side="right")
            style(tk.Label(inner, text=t('welcome.instead', win=t(f'swap.{item.key}.win')), font=self.app.font(8, False), anchor="w",
                     justify="left", wraplength=px(600)), bg='panel', fg='muted').pack(fill="x", pady=(px(2), 0))
            style(tk.Label(inner, text=t(f'swap.{item.key}.what'),
                     font=self.app.font(9, False), anchor="w", justify="left",
                     wraplength=px(600)), bg='panel', fg='text').pack(fill="x", pady=(px(2), 0))


# ─── 4. Your drives ───────────────────────────────────────────

class DrivesPage(Page):
    key = 'drives'

    def build(self):
        self.title(t('drives.title'))
        self.para(t('drives.intro'))
        self.todo(t('drives.todo'))
        self.micro(t('drives.win'))
        self.win_area = style(tk.Frame(self.col), bg='bg')
        self.win_area.pack(fill="x")
        self.micro(t('drives.other'), pady=(20, 6))
        self.para(t('drives.other.intro'), muted=True, size=9, pady=(0, 6))
        self.other_area = style(tk.Frame(self.col), bg='bg')
        self.other_area.pack(fill="x")
        bar = self.row(pady=(8, 0))
        self.add_btn = self.button(bar, t('drives.add_none'), self.add, "primary")
        self.again_btn = self.button(bar, t('drives.again'), self.scan)
        self.result = style(tk.Frame(self.col), bg='bg')
        self.result.pack(fill="x")
        self.ticks: Dict[str, Toggle] = {}
        self.others: List[drives.OtherDrive] = []
        self.win: Optional[List[drives.WindowsDrive]] = None
        self.adding = False
        self.scanned = False
        self.add_btn.set_enabled(False)

    def shown(self):
        if not self.scanned:
            self.scan()

    def scan(self):
        if self.adding:
            return
        self.scanned = True
        self.clear(self.win_area)
        self.clear(self.other_area)
        self.clear(self.result)
        self.para(t('drives.looking'), self.other_area, muted=True)
        self.show_windows(drives.windows_drives())
        self.app.bg(drives.list_other_drives, self._listed)

    # Windows drives: SparkOS opens them at boot; this only says how each one is
    def show_windows(self, found: Optional[List[drives.WindowsDrive]]):
        self.win = found
        area = self.win_area
        if found is None:
            self.para(t('drives.win.no_report'), area, muted=True)
            return
        if not found:
            self.para(t('drives.win.none'), area, muted=True)
            return
        for d in found:
            box = self.panel(area, pady=(0, 6))
            inner = style(tk.Frame(box.inner), bg='panel')
            inner.pack(fill="x", padx=self.px(12), pady=self.px(8))
            head = style(tk.Frame(inner), bg='panel')
            head.pack(fill="x")
            name = d.name + (f"  ·  {d.label}" if d.letter and d.label else '')
            style(tk.Label(head, text=name, font=self.app.font(9),
                     anchor="w"), bg='panel', fg='text').pack(side="left")
            if d.mountpoint:
                WolkButton(head, t('open'), lambda p=d.mountpoint: self.open_folder(p),
                           self.app.font(8), padx=8, pady=2).pack(side="right")
            badge, colour = {'rw': (t('drives.rw'), 'accent'),
                             'ro': (t('drives.ro'), 'gold')}.get(
                                 d.mode, (t('drives.off'), 'pink'))
            style(tk.Label(head, text=badge, font=self.app.font(8), padx=self.px(6),
                           highlightthickness=1),
                  bg='panel', fg=colour, highlightbackground=colour).pack(
                      side="right", padx=(0, self.px(8)))
            if d.mountpoint:
                style(tk.Label(inner, text=f"→ {d.mountpoint}",
                         font=self.app.font(8, False), anchor="w"), bg='panel', fg='muted').pack(fill="x",
                                                                       pady=(self.px(2), 0))
            note, colour = '', 'gold'
            if d.locked:
                note = t('drives.win.locked')
            elif d.hibernated:
                note = t('drives.win.hibernated')
            elif d.by_choice:
                note, colour = t('drives.win.ro_choice', letter=d.letter or '?',
                                 conf=drives.CONF), 'muted'
            elif d.problem:
                note, colour = t('drives.win.problem', problem=d.problem), 'pink'
            if note:
                style(tk.Label(inner, text=note, font=self.app.font(8, False), anchor="w",
                               justify="left", wraplength=self.px(600)),
                      bg='panel', fg=colour).pack(fill="x", pady=(self.px(4), 0))
                box.burst(colour == 'pink')
        if any(d.letter for d in found):
            self.para(t('drives.win.keep'), area, muted=True, size=9, pady=(4, 0))

    # other drives: added to /etc/fstab here
    def _listed(self, result):
        self.clear(self.other_area)
        if isinstance(result, Exception):
            result = ([], str(result))
        found, problem = result
        self.others, self.ticks = found, {}
        if problem:
            self.para(t('drives.lsblk_failed', error=problem), self.other_area, colour='pink')
            self.app.event(error=True)
            return
        if not found:
            self.para(t('drives.other.none'), self.other_area, muted=True)
            self.update_add()
            return
        taken = drives.taken_names()
        for d in found:
            box = self.panel(self.other_area, pady=(0, 6))
            inner = style(tk.Frame(box.inner), bg='panel')
            inner.pack(fill="x", padx=self.px(12), pady=self.px(8))
            head = style(tk.Frame(inner), bg='panel')
            head.pack(fill="x")
            text = f"{d.title}  ·  {core.human_size(d.size)}  ·  {d.fstype}"
            if d.added:
                style(tk.Label(head, text=text, font=self.app.font(9),
                         anchor="w"), bg='panel', fg='text').pack(side="left")
                style(tk.Label(head, text=t('drives.added'),
                         font=self.app.font(8)), bg='panel', fg='accent').pack(side="right")
                where = d.open_now
            else:
                tick = Toggle(head, text, True, lambda _v: self.update_add(), self.app.font(9))
                tick.pack(side="left")
                self.ticks[d.path] = tick
                where = drives.folder_for(d, taken)
                d.target = where
            if where:
                style(tk.Label(inner, text=f"→ {where}",
                         font=self.app.font(8, False), anchor="w"), bg='panel', fg='muted').pack(fill="x",
                                                                       pady=(self.px(4), 0))
        self.update_add()
        self.app.event()

    def update_add(self):
        n = sum(1 for tick in self.ticks.values() if tick.value)
        self.add_btn.set_text(t('drives.add', n=n) if n > 1 else
                              t('drives.add_one') if n else t('drives.add_none'))
        self.add_btn.set_enabled(bool(n) and not self.adding)

    def add(self):
        chosen = [d for d in self.others if d.path in self.ticks and self.ticks[d.path].value]
        if self.adding or not chosen:
            return
        self.adding = True
        self.add_btn.set_enabled(False)
        self.again_btn.set_enabled(False)
        self.clear(self.result)
        self.para(t('drives.adding'), self.result, muted=True, pady=(10, 0))

        def work():
            return [(d, *drives.add_drive(d, d.target)) for d in chosen]

        self.app.bg(work, self._added)

    def _added(self, results):
        self.adding = False
        self.again_btn.set_enabled(True)
        self.clear(self.result)
        if isinstance(results, Exception):
            self.para(t('drives.err.generic') + f" {results}", self.result, colour='pink',
                      pady=(10, 0))
            self.update_add()
            self.app.event(error=True)
            return
        failed = False
        for d, where, problem in results:
            if where:
                line = t('drives.added_at', name=d.title, where=where)
                colour = 'gold' if problem else 'accent'
            else:
                line, colour = f"{d.title}: {problem}", 'pink'
                failed = True
            self.para(line, self.result, size=9, colour=colour, pady=(8, 0))
            if where and problem:
                self.para(problem, self.result, size=8, muted=True, pady=(2, 0))
        self.app.event(error=failed)
        self.clear(self.other_area)
        self.app.bg(drives.list_other_drives, self._listed)

    def open_folder(self, path: str):
        if core.open_url(path):
            self.app.set_status(t('status.opened'))
        else:
            self.app.set_status(t('status.cant_open'), 'pink', 6000)


# ─── 6 and 7. Games and Apps ──────────────────────────────────

class Tick(Toggle):
    """A Toggle that can be locked (installed, queued)."""

    def __init__(self, parent, text, command, font):
        self.locked = False
        super().__init__(parent, text, False, command, font)

    def set(self, value: bool, fire: bool = False):
        if self.locked and fire:
            return
        super().set(value, fire)

    def lock(self, on: bool):
        self.locked = on
        if on:
            self.value = False
        self.set_enabled(not on)


class AppRow(GlitchPanel):
    """One app: tick, name, whose app it is, a line about it, and how its install is going."""

    def __init__(self, parent: tk.Misc, page: 'InstallPage', entry: catalog_mod.Entry,
                 note: str = ''):
        super().__init__(parent, 'panel')
        app, px = page.app, page.px
        self.page, self.app, self.entry = page, app, entry
        body = style(tk.Frame(self.inner), bg='panel')
        body.pack(fill="x", padx=px(10), pady=px(8))
        right = style(tk.Frame(body), bg='panel')
        right.pack(side="right", anchor="n")
        self.state = style(tk.Label(right, text="", font=app.font(8)), bg='panel', fg='muted')
        self.state.pack(side="right", anchor="n", pady=(px(4), 0))
        self.retry_btn = WolkButton(right, t('apps.retry'), lambda: app.retry(entry.id),
                                    app.font(8), "danger", padx=8, pady=2)
        left = style(tk.Frame(body), bg='panel')
        left.pack(side="left", fill="x", expand=True)
        top = style(tk.Frame(left), bg='panel')
        top.pack(anchor="w", fill="x")
        self.tick = Tick(top, entry.label(LANG), lambda on: app.choose(entry, on), app.font(9))
        self.tick.pack(side="left")
        if entry.id in app.chosen:                  # ticked on an earlier visit
            self.tick.set(True)
        style(tk.Label(top, text=t('apps.by', who=entry.who(LANG)),
                 font=app.font(8, False)), bg='panel', fg='dim').pack(side="left", padx=(px(10), 0))
        style(tk.Label(left, text=entry.text(LANG),
                 font=app.font(9, False), anchor="w", justify="left",
                 wraplength=px(520)), bg='panel', fg='muted').pack(anchor="w", fill="x", pady=(px(4), 0))
        if note:
            style(tk.Label(left, text=note, font=app.font(8, False),
                     anchor="w", justify="left", wraplength=px(520)), bg='panel', fg='dim').pack(
                         anchor="w", fill="x", pady=(px(3), 0))
        self.error = style(tk.Label(left, text="", font=app.font(8, False),
                              anchor="w", justify="left", wraplength=px(520)), bg='panel', fg='pink')
        app.rows[entry.id] = self
        if entry.id in app.installed:
            self.set_installed()
        job = app.installer.jobs.get(entry.id)
        if job is not None:
            self.set_job(job)

    def set_installed(self):
        self.tick.lock(True)
        style(self.state, fg='accent')
        self.state.config(text=f"■ {t('apps.state.installed')}")
        self.retry_btn.pack_forget()
        self.error.pack_forget()

    def set_job(self, job: flatpak.Job):
        if job.state == flatpak.DONE:
            self.set_installed()
            self.burst()
            return
        self.tick.lock(job.state in (flatpak.QUEUED, flatpak.WORKING))
        if job.state == flatpak.QUEUED:
            style(self.state, fg='muted')
            self.state.config(text=t('apps.state.queued'))
        elif job.state == flatpak.WORKING:
            pct = f" {job.percent}%" if job.percent is not None else "…"
            style(self.state, fg='accent')
            self.state.config(text=t('apps.state.installing') + pct)
        elif job.state in (flatpak.FAILED, flatpak.CANCELLED):
            failed = job.state == flatpak.FAILED
            style(self.state, fg='pink')
            self.state.config(text=t('apps.state.failed' if failed else 'apps.state.stopped'))
            self.retry_btn.pack(side="right", padx=(0, self.page.px(8)))
            if failed:
                self.error.config(text=job.error)
                self.error.pack(anchor="w", fill="x", pady=(self.page.px(4), 0))
                self.burst(True)
            return
        self.retry_btn.pack_forget()
        self.error.pack_forget()


class InstallPage(Page):
    """Shared by Games and Apps: rows of apps whose ticks go on the App's one list."""

    rows: List[AppRow]

    def add_rows(self, entries: List[catalog_mod.Entry], notes: Optional[Dict[str, str]] = None):
        for entry in entries:
            row = AppRow(self.col, self, entry, (notes or {}).get(entry.id, ''))
            row.pack(fill="x", pady=(0, self.px(6)))
            self.rows.append(row)



class GamesPage(InstallPage):
    key = 'games'

    def build(self):
        self.rows = []
        self.title(t('games.title'))
        self.para(t('games.intro'))
        box = self.panel(pady=(4, 8))
        inner = style(tk.Frame(box.inner), bg='panel')
        inner.pack(fill="x", padx=self.px(12), pady=self.px(10))
        self.micro('Spark Games', inner, colour='accent', pady=(0, 6))
        self.para(t('games.spark'), inner, size=9, pady=(0, 6), wrap=self.px(620))
        self.para(t('games.spark.stores'), inner, size=9, muted=True, pady=(0, 8),
                  wrap=self.px(620))
        if swap_open(switch.swap('games')):
            self.button(inner, t('games.open'), lambda: self.app.action('open:spark-games'))
        self.micro(t('games.launchers'))
        self.add_rows(self.app.catalog.launchers)
        self.para(t('games.steam_move'), muted=True, pady=(6, 0))
        self.micro(t('games.anticheat.label'), colour='gold', pady=(22, 6))
        box = self.panel()
        inner = style(tk.Frame(box.inner), bg='panel')
        inner.pack(fill="x", padx=self.px(12), pady=self.px(10))
        self.para(t('games.anticheat'), inner, size=9, pady=(0, 8), wrap=self.px(620))
        self.button(inner, t('games.anticheat.button'), lambda: self.app.action('anticheat'))
        self.para(t('games.later'), muted=True, pady=(14, 0))


def swap_open(item: Optional[switch.Swap]) -> bool:
    return item is not None and switch.swap_installed(item)


class AppsPage(InstallPage):
    key = 'apps'

    def build(self):
        self.rows = []
        self.title(t('apps.title'))
        self.para(t('apps.intro'))
        spark = [e for e in self.app.optional if not switch.is_agent(e)]
        agents = [e for e in self.app.optional if switch.is_agent(e)]
        if spark:
            self.micro(t('apps.spark'))
            self.para(t('apps.spark.intro'), muted=True, size=9, pady=(0, 6))
            notes = {e.id: t('apps.instead', win=t(f'optional.{e.id[6:]}.win'))
                     for e in spark if e.id[6:] in switch.OPTIONAL_WIN}
            self.add_rows(spark, notes)
        if agents:
            self.micro(t('apps.agent'), pady=(18, 6))
            self.para(t('apps.agent.intro'), muted=True, size=9, pady=(0, 6))
            self.add_rows(agents)
        self.micro(t('apps.others'), pady=(18, 6))
        self.para(t('apps.others.intro'), muted=True, size=9, pady=(0, 6))
        for cat in self.app.catalog.categories:
            self.micro(cat.label(LANG))
            self.add_rows(cat.apps)
        self.button(self.row(pady=(4, 0)), t('apps.store'), lambda: self.app.action('store'))
        self.para(t('apps.flathub'), muted=True, pady=(14, 0))


# ─── 2. Moving from Windows ───────────────────────────────────

class WindowsPage(Page):
    key = 'windows'

    def build(self):
        self.title(t('win.title'))
        self.para(t('win.intro'))
        self.todo(t('win.todo'))
        self.para(t('win.safe'), muted=True)
        bar = self.row(pady=(4, 0))
        self.scan_btn = self.button(bar, t('win.scan'), self.scan)
        self.drives = style(tk.Frame(self.col), bg='bg')
        self.drives.pack(fill="x", pady=(self.px(10), 0))
        self.area = style(tk.Frame(self.col), bg='bg')
        self.area.pack(fill="x")
        self.extra = style(tk.Frame(self.col), bg='bg')     # programs and Steam games found
        self.extra.pack(fill="x")
        self.scanned = False
        self.parts: List[windows.Partition] = []
        self.cancel = threading.Event()
        self.copying = False
        self.users: List[windows.WindowsUser] = []
        self.user: Optional[windows.WindowsUser] = None
        self.ticks: Dict[str, Toggle] = {}
        self.sizes: Dict[str, tk.Label] = {}
        self.install_btns: Dict[Any, WolkButton] = {}

    def shown(self):
        if not self.scanned:
            self.scan()

    def stop(self):
        self.cancel.set()

    # drives
    def scan(self):
        if self.copying:
            return
        self.scanned = True
        self.clear(self.drives)
        self.clear(self.area)
        self.para(t('win.scanning'), self.drives, muted=True)
        self.app.bg(windows.list_partitions, self._scanned)

    def _scanned(self, result):
        self.clear(self.drives)
        if isinstance(result, Exception):
            result = ([], str(result))
        parts, problem = result
        self.parts = parts
        if problem:
            self.para(t('win.lsblk_failed', error=problem), self.drives, colour='pink')
            self.app.event(error=True)
            return
        if not parts:
            self.para(t('win.none'), self.drives, muted=True)
            return
        self.micro(t('win.drives'), self.drives, pady=(4, 6))
        for part in parts:
            box = self.panel(self.drives, pady=(0, 6))
            line = style(tk.Frame(box.inner), bg='panel')
            line.pack(fill="x", padx=self.px(12), pady=self.px(8))
            name = part.label or part.name
            style(tk.Label(line, text=f"{name}  ·  {core.human_size(part.size)}  ·  {part.path}", font=self.app.font(9),
                     anchor="w"), bg='panel', fg='text').pack(side="left")
            if part.locked:
                style(tk.Label(line, text=t('win.locked'),
                         font=self.app.font(8)), bg='panel', fg='gold').pack(side="right")
            else:
                WolkButton(line, t('win.open'), lambda p=part: self.mount(p), self.app.font(8),
                           padx=8, pady=2).pack(side="right")
        self.app.event()

    def mount(self, part: windows.Partition):
        if self.copying:
            return
        self.clear(self.area)
        self.para(t('win.mounting', name=part.label or part.name), self.area, muted=True,
                  pady=(12, 0))

        self.clear(self.extra)

        def work():
            point, problem = windows.mount_read_only(part)
            users = windows.find_users(point, part, self.parts) if point else []
            programs, steam = switch.Programs(), []
            if point:
                try:
                    profiles = [u.path for u in users]
                    programs = switch.find_programs(point, profiles)
                    steam = switch.steam_libraries(point, windows.Drives(point, part,
                                                                          self.parts))
                except Exception as exc:          # a damaged registry must not hide the files
                    core.log.info("programs not read: %s", exc)
            return point, problem, users, programs, steam

        self.app.bg(work, self._mounted)

    def _mounted(self, result):
        self.clear(self.area)
        self.clear(self.extra)
        if isinstance(result, Exception):
            result = (None, str(result), [], switch.Programs(), [])
        point, problem, users, programs, steam = result
        if point:
            self.show_programs(programs)
            self.show_steam(steam)
        if not point:
            self.para(problem, self.area, colour='pink', pady=(12, 0))
            self.app.event(error=True)
            return
        if not users:
            self.para(t('win.no_users', where=point), self.area, muted=True, pady=(12, 0))
            self.app.event()
            return
        self.users = users
        self.micro(t('win.account'), self.area, pady=(16, 6))
        if len(users) > 1:
            pick = Segmented(self.area, [(u.name, u.name) for u in users], users[0].name,
                             self.pick_user, self.app.font(8))
            pick.pack(anchor="w", pady=(0, self.px(8)))
        else:
            self.para(users[0].name, self.area, pady=(0, 4))
        self.folders = style(tk.Frame(self.area), bg='bg')
        self.folders.pack(fill="x")
        self.pick_user(users[0].name)
        self.app.event()

    def pick_user(self, name: str):
        if self.copying:
            return
        self.user = next(u for u in self.users if u.name == name)
        self.clear(self.folders)
        self.ticks, self.sizes = {}, {}
        for folder in self.user.folders:
            box = self.panel(self.folders, pady=(0, 6))
            line = style(tk.Frame(box.inner), bg='panel')
            line.pack(fill="x", padx=self.px(12), pady=self.px(7))
            tick = Toggle(line, folder.key, folder.key != 'Downloads',
                          lambda _v: self.update_copy(), self.app.font(9))
            tick.pack(side="left")
            self.ticks[folder.key] = tick
            size = style(tk.Label(line, text=t('win.measuring'),
                            font=self.app.font(8, False)), bg='panel', fg='dim')
            size.pack(side="left", padx=(self.px(10), 0))
            self.sizes[folder.key] = size
            style(tk.Label(line, text=f"→ {windows.destination(folder)}",
                     font=self.app.font(8, False)), bg='panel', fg='muted').pack(side="right")
            if folder.where:
                style(tk.Label(box.inner, text=folder.where,
                         font=self.app.font(8, False), anchor="w"), bg='panel', fg='dim').pack(
                    fill="x", padx=self.px(12), pady=(0, self.px(6)))
        bar = self.row(self.folders, pady=(10, 0))
        self.copy_btn = self.button(bar, '', self.copy, "primary")
        self.update_copy()
        self.cancel_btn = WolkButton(bar, t('win.cancel'), self.cancel.set, self.app.font(9),
                                     "danger")
        self.progress_label = style(tk.Label(self.folders, text="",
                                       font=self.app.font(8), anchor="w"), bg='bg', fg='muted')
        self.progress = Strip(self.folders, height=self.px(3))
        self.result = style(tk.Frame(self.folders), bg='bg')
        self.result.pack(fill="x")
        user = self.user

        def work():
            for folder in user.folders:
                if self.cancel.is_set():
                    return
                folder.size, folder.files = windows.measure(folder.path, self.cancel)
                self.app.post(self._measured, user, folder)

        self.app.bg(work)

    def update_copy(self):
        n = sum(1 for tick in self.ticks.values() if tick.value)
        self.copy_btn.set_text(t('win.copy', n=n) if n > 1 else
                               t('win.copy_one') if n else t('win.copy_none'))

    def _measured(self, user, folder):
        label = self.sizes.get(folder.key)
        if user is self.user and label is not None and label.winfo_exists():
            label.config(text=t('win.size' if folder.files != 1 else 'win.size.one',
                                size=core.human_size(folder.size or 0), files=folder.files or 0))

    def copy(self):
        if self.copying or self.user is None:
            return
        chosen = [f for f in self.user.folders if self.ticks[f.key].value]
        if not chosen:
            self.app.set_status(t('win.tick_one'), 'gold')
            return
        self.copying = True
        self.cancel.clear()
        self.copy_btn.set_enabled(False)
        self.scan_btn.set_enabled(False)
        self.cancel_btn.pack(side="left")
        self.clear(self.result)
        style(self.progress_label, fg='muted')
        self.progress_label.config(text=t('win.planning'))
        self.progress_label.pack(fill="x", pady=(self.px(12), self.px(4)), before=self.result)
        self.progress.pack(fill="x", before=self.result)
        self.progress.draw(fraction=0)
        last = [0.0]

        def progress(done, total, name):
            now = time.monotonic()
            if now - last[0] > 0.12 or not name:
                last[0] = now
                self.app.post(self._progress, done, total, name)

        def work():
            plan, claimed = windows.Plan(), set()
            for folder in chosen:
                plan.extend(windows.plan_copy(folder.path, windows.destination(folder), claimed,
                                              self.cancel))
                if self.cancel.is_set():
                    return windows.Summary(cancelled=True)
            short = windows.check_space(plan, windows.destination(chosen[0]))
            if short:
                return windows.Summary(skipped=len(plan.skipped), no_space=short)
            return windows.copy_plan(plan, progress, self.cancel)

        self.app.bg(work, self._copied)
        self.app.event()

    def _progress(self, done, total, name):
        if not self.progress.winfo_exists():
            return
        self.progress.draw(fraction=done / total if total else 1.0)
        style(self.progress_label, fg='accent')
        self.progress_label.config(text=t('win.copying', name=name or '…',
                                          done=core.human_size(done),
                                          total=core.human_size(total)))

    def _copied(self, summary):
        self.copying = False
        self.scan_btn.set_enabled(True)
        if not self.copy_btn.winfo_exists():
            return
        self.copy_btn.set_enabled(True)
        self.cancel_btn.pack_forget()
        self.progress.pack_forget()
        self.progress_label.pack_forget()
        self.clear(self.result)
        if isinstance(summary, Exception):
            self.para(t('win.copy_failed', error=summary), self.result, colour='pink',
                      pady=(12, 0))
            self.app.event(error=True)
            return
        if summary.no_space:
            need, free = summary.no_space
            self.para(t('win.no_space', need=core.human_size(need), free=core.human_size(free)),
                      self.result, colour='pink', pady=(12, 0))
            self.app.event(error=True)
            return
        box = self.panel(self.result, pady=(12, 0))
        inner = style(tk.Frame(box.inner), bg='panel')
        inner.pack(fill="x", padx=self.px(12), pady=self.px(10))
        head = 'win.done.cancelled' if summary.cancelled else 'win.done'
        self.micro(t(head), inner, colour='gold' if summary.cancelled else 'accent',
                   pady=(0, 6))
        lines = [t('win.done.copied', n=summary.copied,
                   size=core.human_size(summary.copied_bytes))]
        if summary.skipped:
            lines.append(t('win.done.skipped', n=summary.skipped))
        if summary.renamed:
            lines.append(t('win.done.renamed', n=summary.renamed))
        if summary.failed:
            lines.append(t('win.done.failed', n=len(summary.failed)))
        self.para('\n'.join(lines), inner, size=9, pady=(0, 4))
        for path, error in summary.failed[:6]:
            self.para(f"{path}: {error}", inner, size=8, colour='pink', pady=(0, 2))
        if len(summary.failed) > 6:
            self.para(t('win.done.more', n=len(summary.failed) - 6), inner, size=8,
                      colour='pink')
        box.burst(bool(summary.failed))
        self.app.event(error=bool(summary.failed))


    # programs and games found on the Windows drive
    def show_programs(self, found: switch.Programs):
        if not found.matched and not found.others:
            return
        self.micro(t('win.programs'), self.extra, pady=(22, 6))
        self.para(t('win.programs.intro'), self.extra, muted=True, size=9, pady=(0, 6))
        for program in found.matched:
            self.program_row(program)
        if found.others:
            box = self.panel(self.extra, pady=(4, 6))
            inner = style(tk.Frame(box.inner), bg='panel')
            inner.pack(fill="x", padx=self.px(12), pady=self.px(10))
            self.para(t('win.others', n=len(found.others)), inner, size=9, pady=(0, 6),
                      wrap=self.px(620))
            names = style(tk.Label(inner, text=', '.join(found.others),
                             font=self.app.font(8, False), anchor="w", justify="left",
                             wraplength=self.px(620)), bg='panel', fg='muted')
            bar = style(tk.Frame(inner), bg='panel')
            bar.pack(fill="x")
            btn = WolkButton(bar, t('win.others.show'), lambda: None, self.app.font(8),
                             padx=8, pady=2)

            def show():
                names.pack(fill="x", pady=(self.px(8), 0))
                btn.pack_forget()

            btn.command = show
            btn.pack(side="left")
            WolkButton(bar, t('apps.store'), lambda: self.app.action('store'), self.app.font(8),
                       padx=8, pady=2).pack(side="left", padx=(self.px(6), 0))

    def program_row(self, program: switch.Program):
        kind, key = program.answer
        box = self.panel(self.extra, pady=(0, 6))
        inner = style(tk.Frame(box.inner), bg='panel')
        inner.pack(fill="x", padx=self.px(12), pady=self.px(8))
        head = style(tk.Frame(inner), bg='panel')
        head.pack(fill="x")
        style(tk.Label(head, text=program.name, font=self.app.font(9),
                 anchor="w"), bg='panel', fg='text').pack(side="left")
        text, button = '', None
        if kind == 'spark':
            item = switch.swap(key)
            text = t('prog.spark', name=item.name if item else key)
            if item and switch.swap_installed(item):
                button = (t('open'), lambda c=item.command: self.app.action(f'open:{c}'))
        elif kind == 'games':
            text = t('prog.games')
            if swap_open(switch.swap('games')):
                button = (t('open'), lambda: self.app.action('open:spark-games'))
        elif kind in ('app', 'optional'):
            entry = self.app.entry(key if kind == 'app' else f'spark.{key}')
            if entry is None:
                text = t('prog.store')
            else:
                text = t('prog.optional' if kind == 'optional' else 'prog.app',
                         name=entry.label(LANG))
                if entry.id not in self.app.installed:
                    button = (t('prog.install'), lambda e=entry: self.queue(e))
        else:
            text = t(key)
        style(tk.Label(inner, text=text, font=self.app.font(8, False),
                 anchor="w", justify="left", wraplength=self.px(600)), bg='panel', fg='muted').pack(
                     fill="x", pady=(self.px(2), 0))
        if button:
            btn = WolkButton(head, button[0], button[1], self.app.font(8), padx=8, pady=2)
            btn.pack(side="right")
            if button[0] == t('prog.install'):
                self.install_btns[program.answer] = btn

    def queue(self, entry):
        self.app.install([entry])
        for answer, btn in self.install_btns.items():
            if answer[1] in (entry.id, entry.id[6:]) and btn.winfo_exists():
                btn.set_text(t('prog.queued'))
                btn.set_enabled(False)

    def show_steam(self, libraries: List[switch.SteamLibrary]):
        if not libraries:
            return
        self.micro(t('win.steam'), self.extra, pady=(22, 6))
        box = self.panel(self.extra)
        inner = style(tk.Frame(box.inner), bg='panel')
        inner.pack(fill="x", padx=self.px(12), pady=self.px(10))
        games = sum(len(lib.games) for lib in libraries)
        self.para(t('win.steam.found', n=games) if games else t('win.steam.none'), inner,
                  size=9, pady=(0, 6), wrap=self.px(620))
        for lib in libraries:
            head = style(tk.Frame(inner), bg='panel')
            head.pack(fill="x", pady=(self.px(4), self.px(2)))
            line = lib.where + (f"  ·  {len(lib.games)}" if lib.games else '')
            style(tk.Label(head, text=line, font=self.app.font(8),
                     anchor="w"), bg='panel', fg='muted').pack(side="left")
            if lib.common:
                WolkButton(head, t('win.steam.open'), lambda c=lib.common: self.open_folder(c),
                           self.app.font(8), padx=8, pady=2).pack(side="right")
            if lib.games:
                shown = ', '.join(lib.games[:12])
                if len(lib.games) > 12:
                    shown += ' ' + t('win.steam.more', n=len(lib.games) - 12)
                self.para(shown, inner, size=8, colour='dim', pady=(0, 4), wrap=self.px(620))
        self.para(t('win.steam.how', common=switch.STEAM_FLATPAK_COMMON), inner, size=9,
                  pady=(8, 0), wrap=self.px(620))

    def open_folder(self, path: str):
        if core.open_url(path):
            self.app.set_status(t('status.opened'))
        else:
            self.app.set_status(t('status.cant_open'), 'pink', 6000)


# ─── 8. Check this PC ─────────────────────────────────────────

class ChecksPage(Page):
    key = 'checks'

    def build(self):
        self.title(t('checks.title'))
        self.para(t('checks.intro'))
        bar = self.row(pady=(0, 6))
        self.again = self.button(bar, t('checks.again'), self.run)
        self.list = style(tk.Frame(self.col), bg='bg')
        self.list.pack(fill="x", pady=(self.px(8), 0))
        self.running = False
        self.ran = False
        self.boxes: Dict[str, GlitchPanel] = {}

    def shown(self):
        if not self.ran:
            self.run()

    def run(self):
        if self.running:
            return
        self.running = True
        self.ran = True
        self.again.set_enabled(False)
        self.clear(self.list)
        self.boxes = {}
        for fn in checks.CHECKS:
            key = fn.__name__[6:]
            box = self.panel(self.list, pady=(0, 6))
            self.boxes[key] = box
            line = style(tk.Frame(box.inner), bg='panel')
            line.pack(fill="x", padx=self.px(12), pady=self.px(9))
            style(tk.Label(line, text=f"○ {t('check.' + key).upper()}",
                     font=self.app.font(9)), bg='panel', fg='dim').pack(side="left")
            style(tk.Label(line, text=t('checks.checking'),
                     font=self.app.font(8, False)), bg='panel', fg='dim').pack(side="right")

        def work():
            for fn in checks.CHECKS:
                key = fn.__name__[6:]
                try:
                    result = fn()
                except Exception as exc:     # noqa: BLE001
                    result = checks.Check(key, t('check.' + key), checks.WARN,
                                          t('check.crashed'), str(exc))
                self.app.post(self._show, result)

        self.app.bg(work, self._done)

    def _show(self, check: checks.Check):
        box = self.boxes.get(check.key)
        if box is None or not box.winfo_exists():
            return
        self.clear(box.inner)
        ok = check.status == checks.OK
        colour = 'accent' if ok else 'gold'
        inner = style(tk.Frame(box.inner), bg='panel')
        inner.pack(fill="x", padx=self.px(12), pady=self.px(9))
        top = style(tk.Frame(inner), bg='panel')
        top.pack(fill="x")
        style(tk.Label(top, text=f"● {check.title.upper()}", font=self.app.font(9)),
              bg='panel', fg=colour).pack(side="left")
        style(tk.Label(top, text=t('checks.ok') if ok else t('checks.look'),
                       font=self.app.font(8)), bg='panel', fg=colour).pack(side="right")
        self.para(check.summary, inner, size=9, pady=(5, 0), wrap=self.px(620))
        if check.detail:
            self.para(check.detail, inner, size=8, muted=True, pady=(3, 0), wrap=self.px(620))
        if check.fixes:
            bar = style(tk.Frame(inner), bg='panel')
            bar.pack(anchor="w", pady=(self.px(8), 0))
            for label, key in check.fixes:
                WolkButton(bar, label, lambda k=key: self.app.action(k), self.app.font(8),
                           padx=8, pady=2).pack(side="left", padx=(0, self.px(6)))
        box.burst(not ok)

    def _done(self, _result):
        self.running = False
        self.again.set_enabled(True)
        self.app.event()


# ─── 9. Before you erase Windows ──────────────────────────────

class ErasePage(Page):
    key = 'erase'

    def build(self):
        self.title(t('erase.title'))
        self.para(t('erase.intro'))
        self.todo(t('erase.todo'))
        self.micro(t('erase.drives'), pady=(6, 6))
        self.drive_area = style(tk.Frame(self.col), bg='bg')
        self.drive_area.pack(fill="x")
        self.micro(t('win.before'), colour='gold', pady=(16, 6))
        self.para(t('win.before.intro'), muted=True, size=9, pady=(0, 6))
        for n in range(1, 10):
            self.card(t(f'win.before.{n}.title'), t(f'win.before.{n}'))
        self.micro(t('erase.how'), pady=(16, 6))
        self.card(t('erase.how.title'), t('erase.how.text'),
                  button=(t('erase.disks'), lambda: self.app.action('open:spark-disks')))
        self.card(t('erase.efi.title'), t('erase.efi'), title_colour='gold')

    def shown(self):
        self.clear(self.drive_area)
        found = drives.windows_drives()
        if not found:
            self.para(t('erase.drives.unknown'), self.drive_area, muted=True, size=9)
            return
        stay = [d for d in found if d.letter != 'C' and d.mountpoint]
        if any(d.letter == 'C' for d in found):
            self.card(t('erase.c.title'), t('erase.c'), self.drive_area, title_colour='gold')
        if stay:
            lines = '\n'.join(f"{d.name}  →  {d.mountpoint}" for d in stay)
            self.card(t('erase.stay.title'), t('erase.stay', drives=lines), self.drive_area)


# ─── 10. Done ──────────────────────────────────────────────────

class DonePage(Page):
    key = 'done'

    def build(self):
        self.title(t('done.title'))
        self.top = style(tk.Frame(self.col), bg='bg')     # what's left to install; packed when any
        self.intro = self.para(t('done.intro'))
        self.retry_btns: Dict[str, WolkButton] = {}
        self.install_btn: Optional[WolkButton] = None
        self.drawn: Optional[tuple] = None             # what the panel shows now
        for key, action in (('store', 'store'), ('keys', ''), ('settings', 'settings')):
            box = self.panel(pady=(0, 8))
            inner = style(tk.Frame(box.inner), bg='panel')
            inner.pack(fill="x", padx=self.px(12), pady=self.px(10))
            self.micro(t(f'done.{key}.title'), inner, colour='accent', pady=(0, 4))
            self.para(t(f'done.{key}'), inner, size=9, pady=(0, 8 if action else 0),
                      wrap=self.px(620))
            if action:
                WolkButton(inner, t(f'done.{key}.button'), lambda a=action: self.app.action(a),
                           self.app.font(8), padx=8, pady=2).pack(anchor="w")
        bar = self.row(pady=(16, 0))
        self.show_again = Toggle(bar, t('done.show_again'), self.app.show_again,
                                 self.app.set_show_again, self.app.font(9))
        self.show_again.pack(side="left")
        self.para(t('done.menu', name=APP_NAME), muted=True, pady=(12, 0))

    def failed(self) -> List[flatpak.Job]:
        return [j for j in self.app.installer.jobs.values() if j.state == flatpak.FAILED]

    def panel_state(self) -> str:
        if self.app.chosen:
            return 'list'
        if self.app.installer.busy():
            return 'busy'
        return 'failed' if self.failed() else ''

    def shown(self):
        self.refresh()

    def refresh(self):
        """Rebuild the panel at the top: what's ticked and not installed, or how installs are
        going, or which failed. Nothing when there's nothing to say."""
        state = self.panel_state()
        finished, total = self.app.installer.counts()
        drawn = (state, tuple(self.app.chosen) if state == 'list' else
                 (finished, total) if state == 'busy' else
                 tuple(j.app_id for j in self.failed()) if state == 'failed' else ())
        if drawn == self.drawn:                        # a percent tick: nothing new to show
            return
        self.drawn = drawn
        self.clear(self.top)
        self.retry_btns, self.install_btn = {}, None
        if not state:
            self.top.pack_forget()
            return
        self.top.pack(fill="x", pady=(0, self.px(10)), before=self.intro)
        box = self.panel(self.top, pady=(0, 0))
        inner = style(tk.Frame(box.inner), bg='panel')
        inner.pack(fill="x", padx=self.px(12), pady=self.px(10))
        if state == 'list':
            chosen = list(self.app.chosen.values())
            self.micro(t('done.list.title', n=len(chosen)), inner, colour='accent',
                       pady=(0, 4))
            for entry in chosen:
                self.para(f"■ {entry.label(LANG)}", inner, size=9, pady=(0, 2), wrap=self.px(620))
            self.install_btn = WolkButton(inner, t('done.list.install', n=len(chosen)),
                                          self.app.install_chosen, self.app.font(9), "primary")
            self.install_btn.pack(anchor="w", pady=(self.px(8), 0))
        elif state == 'busy':
            self.para(t('done.list.busy', done=min(finished + 1, total), total=total), inner,
                      size=9, pady=(0, 0), colour='gold', wrap=self.px(620))
        else:
            for job in self.failed():
                line = style(tk.Frame(inner), bg='panel')
                line.pack(fill="x", pady=(0, self.px(4)))
                btn = WolkButton(line, t('apps.retry'),
                                 lambda a=job.app_id: self.app.retry(a), self.app.font(8),
                                 "danger", padx=8, pady=2)
                btn.pack(side="right")
                self.retry_btns[job.app_id] = btn
                self.para(t('done.list.failed', name=job.name), line, size=9, pady=(0, 0),
                          colour='pink', wrap=self.px(480))


PAGE_CLASSES: Dict[str, Any] = {
    'welcome': WelcomePage, 'different': DifferentPage, 'familiar': FamiliarPage,
    'drives': DrivesPage, 'windows': WindowsPage, 'games': GamesPage, 'apps': AppsPage,
    'checks': ChecksPage, 'erase': ErasePage, 'done': DonePage,
}
