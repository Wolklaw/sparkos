"""The window: header, the list of steps on the left, the page, and Back/Next at the bottom.
Also the command line and the self-test."""

import argparse
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple

import tkinter as tk
import tkinter.font as tkfont
from . import dialogs as messagebox

from . import APP_CLASS, APP_ID, APP_NAME, APP_SLUG, PAGES, VERSION, windows
from . import catalog as catalog_mod
from . import checks, core, flatpak, switch
from .core import log
from .strings import LANG, t
from .widgets import T, Glitch, GlitchText, Mark, Strip, WolkButton, pick_mono, style


def detect_scale(root: tk.Tk) -> float:
    """UI scale. Tk ignores the desktop's scaling on Linux, but the desktop publishes it to X
    programs as Xft.dpi, so read that."""
    forced = os.environ.get('SPARK_WELCOME_SCALE')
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


HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_image(root: tk.Misc, name: str, system: str = '') -> Optional[tk.PhotoImage]:
    for path in (os.path.join(HERE, 'icons', name), system):
        if path and os.path.isfile(path):
            try:
                return tk.PhotoImage(master=root, file=path)
            except tk.TclError:
                log.exception("could not load %s", path)
    return None


class App:
    def __init__(self, start_page: str = 'welcome'):
        if os.name == 'nt':                      # Windows dev runs only: no bitmap stretching
            try:
                import ctypes
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except (AttributeError, OSError):
                pass
        self.root = tk.Tk(className=APP_CLASS)
        self.root.withdraw()
        T.watch(self.root)      # follows the theme and glitch switches live
        self.root.report_callback_exception = self._on_tk_error
        self.scale = detect_scale(self.root)
        try:
            self.root.tk.call('tk', 'scaling', self.scale * 96 / 72)
        except tk.TclError:
            pass
        self.mono = pick_mono(self.root)
        self._fonts: Dict[Tuple[int, bool], tkfont.Font] = {}
        self.icon = load_image(self.root, f'{APP_SLUG}-256.png',
                               f'/usr/share/icons/hicolor/256x256/apps/{APP_ID}.png')
        if self.icon is not None:
            self.root.iconphoto(True, self.icon)
        self.settings = core.load_json('config.json')
        self.glitch = Glitch(self.root, enabled=not core.reduced_motion()
                             and self.settings.get("glitch", True) is not False)
        self.show_again = core.show_at_login()
        try:
            self.catalog = catalog_mod.load()
        except catalog_mod.CatalogError as exc:
            log.error("catalog: %s", exc)
            self.catalog = catalog_mod.Catalog([])
        self.optional = switch.optional_apps()    # optional Spark apps whose source is here
        self.installed: set = set()
        self.installer = flatpak.Installer(on_change=self.install_changed)
        self.rows: Dict[str, Any] = {}           # app id -> AppRow, for install progress
        self.chosen: Dict[str, Any] = {}         # ticked and not queued yet, in tick order
        self._inbox: 'queue.Queue[Tuple[Callable, tuple]]' = queue.Queue()
        self._busy = 0
        self._pump_id: Optional[str] = None
        self._status_id: Optional[str] = None
        self.pages: Dict[str, Any] = {}
        self.page: Optional[str] = None
        # The steps shown, in order: no Windows and erase steps once Windows is gone
        self.order: Tuple[str, ...] = PAGES if windows.installed() else tuple(
            p for p in PAGES if p not in ('windows', 'erase'))
        self.closing = False
        self.ask = not os.environ.get('SPARK_WELCOME_TEST')   # tests skip the Close question
        self._build()
        self.go(start_page if start_page in PAGES else 'welcome')
        self.root.deiconify()
        self.glitch.add(self.title, self.mark, self.strip)
        games = [e.games for e in self.catalog.all() if e.games]
        self.bg(lambda: flatpak.installed_ids() | switch.optional_installed(self.optional)
                | flatpak.games_installed(games), self._got_installed)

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
        self.set_status(t('status.error'), 'pink')
        self.glitch.now(self.title, strong=True)
        if os.environ.get('SPARK_WELCOME_TEST'):
            raise exc_value
        messagebox.showerror(APP_NAME, t('error.unexpected', error=exc_value), parent=self.root)

    # window
    def _build(self):
        root, px, bg = self.root, self.px, 'bg'   # bg is a palette key
        root.title(APP_NAME)
        style(root, bg=bg)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.minsize(px(760), px(520))

        head = style(tk.Frame(root), bg=bg)
        head.pack(fill="x", padx=px(14), pady=(px(10), px(8)))
        self.mark = Mark(head, px(34), bg)
        self.mark.pack(side="left")
        col = style(tk.Frame(head), bg=bg)
        col.pack(side="left", padx=(px(10), 0))
        self.title = GlitchText(col, APP_NAME.upper(), self.tkfont(14), bg)
        self.title.pack(anchor="w")
        self.status = style(tk.Label(col, text=f"● {t('status.ready')}", font=self.font(7)),
                            bg=bg, fg='accent')
        self.status.pack(anchor="w", padx=(px(6), 0))
        style(tk.Label(head, text=f"V{VERSION}", font=self.font(7), padx=px(6), pady=px(2),
                       highlightthickness=1),
              bg='panel', fg='muted', highlightbackground='line').pack(
                  side="right", anchor="n", pady=(px(4), 0))
        self.strip = Strip(root, height=px(2))
        self.strip.pack(fill="x")

        # bottom bar: install progress on the left, the list of ticked apps, Back and Next
        foot = style(tk.Frame(root, highlightthickness=1), bg='panel', highlightbackground='line')
        foot.pack(side="bottom", fill="x")
        inner = style(tk.Frame(foot), bg='panel')
        inner.pack(fill="x", padx=px(14), pady=px(10))
        self.next_btn = WolkButton(inner, t('nav.next'), self.next, self.font(9), "primary")
        self.next_btn.pack(side="right")
        self.back_btn = WolkButton(inner, t('nav.back'), self.back, self.font(9))
        self.back_btn.pack(side="right", padx=(0, px(8)))
        self.list_box = style(tk.Frame(inner), bg='panel')      # packed only while the list has some
        self.install_now_btn = WolkButton(self.list_box, t('list.install_now'),
                                          self.install_chosen, self.font(9), "primary")
        self.install_now_btn.pack(side="right")
        self.list_label = style(tk.Label(self.list_box, text="",
                                   font=self.font(8)), bg='panel', fg='accent')
        self.list_label.pack(side="right", padx=(0, px(8)))
        work = style(tk.Frame(inner), bg='panel')
        work.pack(side="left", fill="x", expand=True, padx=(0, px(16)))
        self.work_label = style(tk.Label(work, text="", font=self.font(8),
                                   anchor="w"), bg='panel', fg='muted')
        self.work_label.pack(fill="x")
        self.work_bar = Strip(work, height=px(3))
        style(self.work_bar, bg='panel')      # after Strip's own hook, so it wins on a switch

        body = style(tk.Frame(root), bg=bg)
        body.pack(fill="both", expand=True)
        side = style(tk.Frame(body, width=px(210), highlightthickness=1),
                     bg='panel', highlightbackground='line')
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        style(tk.Label(side, text=t('nav.steps'), font=self.font(7),
                 anchor="w"), bg='panel', fg='dim').pack(fill="x", padx=px(14), pady=(px(14), px(6)))
        self.steps: Dict[str, Tuple[tk.Frame, tk.Label]] = {}
        for i, name in enumerate(self.order, 1):
            row = style(tk.Frame(side, cursor="hand2"), bg='panel')
            row.pack(fill="x")
            bar = style(tk.Frame(row, width=px(3)), bg='panel')
            bar.pack(side="left", fill="y")
            label = style(tk.Label(row, text=f"{i:02d}  {t(f'nav.{name}')}", font=self.font(9),
                                   anchor="w", padx=px(11), pady=px(7), cursor="hand2"),
                          bg='panel', fg='muted')
            label.pack(side="left", fill="x", expand=True)
            for w in (row, label):
                w.bind("<ButtonRelease-1>", lambda _e, n=name: self.go(n))
            self.steps[name] = (bar, label)
        style(tk.Label(side, text=t('nav.note'), font=self.font(8, False),
                 justify="left", anchor="w", wraplength=px(180)), bg='panel', fg='dim').pack(
                     side="bottom", fill="x", padx=px(14), pady=px(14))
        self.content = style(tk.Frame(body), bg=bg)
        self.content.pack(side="left", fill="both", expand=True)

        root.bind_all("<MouseWheel>", self._wheel)
        root.bind_all("<Button-4>", self._wheel)
        root.bind_all("<Button-5>", self._wheel)
        root.bind("<Control-q>", lambda _e: self.close())
        root.bind("<Alt-Left>", lambda _e: self.back())
        root.bind("<Alt-Right>", lambda _e: self.next())
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = min(px(1040), int(sw * 0.85)), min(px(740), int(sh * 0.85))
        root.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 3)}")

    def _wheel(self, event):
        page = self.pages.get(self.page or '')
        if page is None:
            return
        if getattr(event, 'num', None) in (4, 5):
            units = -3 if event.num == 4 else 3
        else:
            delta = event.delta if abs(event.delta) >= 120 else event.delta * 120
            units = -int(delta / 120) * 3
        page.scroll(units)

    # status line in the header
    def set_status(self, text: str, colour: str = 'accent', hold_ms: int = 3000):
        """colour is a palette key."""
        style(self.status, fg=colour)
        self.status.config(text=f"● {text}")
        if self._status_id:
            self.root.after_cancel(self._status_id)
        self._status_id = self.root.after(hold_ms, self._status_idle)

    def _status_idle(self):
        self._status_id = None
        style(self.status, fg='accent')
        self.status.config(text=f"● {t('status.ready')}")

    def event(self, error: bool = False):
        """Something happened: the heading and the page's panel tear."""
        page = self.pages.get(self.page or '')
        targets = [self.title] + ([page.heading] if page is not None and page.heading else [])
        self.glitch.now(*targets, strong=error)

    # navigation
    def go(self, name: str):
        from . import pages as pages_mod
        if name not in PAGES or name == self.page:
            return
        if self.page in self.pages:
            self.pages[self.page].pack_forget()
        if name not in self.pages:
            self.pages[name] = pages_mod.PAGE_CLASSES[name](self.content, self)
        page = self.pages[name]
        page.pack(fill="both", expand=True)
        self.page = name
        for step, (bar, label) in self.steps.items():
            on = step == name
            style(bar, bg='accent' if on else 'panel')
            style(label, fg='accent' if on else 'muted', bg='panel2' if on else 'panel')
        self.back_btn.set_enabled(self._step(name, -1) is not None)
        self.next_btn.set_text(t('nav.close') if name == 'done' else
                               t('nav.next_to', step=t(f'nav.{self._step(name, 1)}')))
        self._show_list()
        page.shown()
        if page.heading is not None:
            self.glitch.now(page.heading)
        if name == 'done':
            core.mark_done(self.show_again)

    def next(self):
        if self.page == 'done':
            self.close()
            return
        self.go(self._step(self.page or 'welcome', 1) or 'done')

    def back(self):
        before = self._step(self.page or 'welcome', -1)
        if before:
            self.go(before)

    def _step(self, name: str, way: int) -> Optional[str]:
        """The shown step after (way=1) or before (way=-1) this page, which may itself be a
        hidden one opened with --page."""
        at = PAGES.index(name)
        steps = [p for p in self.order if (PAGES.index(p) - at) * way > 0]
        return (steps[0] if way > 0 else steps[-1]) if steps else None

    # background work: fn runs in a thread; done(result) and post()ed calls run in Tk
    def bg(self, fn: Callable[..., Any], done: Optional[Callable[[Any], None]] = None,
           *args) -> threading.Thread:
        self._busy += 1

        def work():
            try:
                result = fn(*args)
            except Exception as exc:         # noqa: BLE001 - reported, never lost
                log.exception("background job failed")
                result = exc
            self._inbox.put((self._finished, (done, result)))

        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        self._ensure_pump()
        return thread

    def post(self, fn: Callable, *args) -> None:
        """From any thread: run fn(*args) in the Tk thread."""
        self._inbox.put((fn, args))

    def _finished(self, done, result):
        self._busy -= 1
        if done is not None and not self.closing:
            done(result)

    def _ensure_pump(self):
        if self._pump_id is None and not self.closing:
            self._pump_id = self.root.after(80, self._pump)

    def _pump(self):
        """Runs only while something is working, so an idle window uses no CPU."""
        self._pump_id = None
        while True:
            try:
                fn, args = self._inbox.get_nowait()
            except queue.Empty:
                break
            if not self.closing:
                fn(*args)
        if self.closing:
            return
        self.installer.poll()
        self._show_install_progress()
        if self._busy > 0 or self.installer.busy() or not self._inbox.empty():
            self._ensure_pump()

    # installing
    def _got_installed(self, result):
        if isinstance(result, set):
            self.installed = result
            for app_id, row in self.rows.items():
                if app_id in result:
                    row.set_installed()
            self._unchoose(result)

    # the one list: what's ticked on any page and not queued yet
    def choose(self, entry: Any, on: bool) -> None:
        if on:
            self.chosen.setdefault(entry.id, entry)
        else:
            self.chosen.pop(entry.id, None)
        self._show_list()

    def install_chosen(self) -> None:
        if self.chosen:
            self.install(list(self.chosen.values()))

    def footer_text(self) -> str:
        return t('list.count', n=len(self.chosen)) if self.chosen else ''

    def _unchoose(self, app_ids) -> None:
        gone = [i for i in app_ids if i in self.chosen]
        for app_id in gone:
            del self.chosen[app_id]
        if gone:
            self._show_list()

    def _show_list(self) -> None:
        text = self.footer_text()
        self.list_label.config(text=text)
        if text and self.page != 'done':
            if not self.list_box.winfo_manager():
                self.list_box.pack(side="right", padx=(0, self.px(16)), before=self.back_btn)
        elif self.list_box.winfo_manager():
            self.list_box.pack_forget()
        self._refresh_done()

    def _refresh_done(self) -> None:
        done = self.pages.get('done')
        if done is not None and self.page == 'done':
            done.refresh()

    def entry(self, app_id: str) -> Optional[Any]:
        """An app Spark Welcome can install: from apps.json, or an optional Spark app."""
        return self.catalog.find(app_id) or next((e for e in self.optional if e.id == app_id),
                                                 None)

    def install(self, entries: List[Any]) -> None:
        for entry in entries:
            self.installer.add(entry.id, entry.label(LANG), getattr(entry, "web", ""),
                               getattr(entry, "run", ""), getattr(entry, "source", ""),
                               getattr(entry, "games", ""))
            row = self.rows.get(entry.id)
            if row is not None:
                row.tick.set(False)
        log.info("queued %s", ', '.join(e.id for e in entries))
        self._unchoose([e.id for e in entries])
        self.event()
        self._ensure_pump()

    def retry(self, app_id: str) -> None:
        self.installer.retry(app_id)
        self._ensure_pump()

    def install_changed(self, job: flatpak.Job) -> None:
        row = self.rows.get(job.app_id)
        if row is not None:
            row.set_job(job)
        if job.state in (flatpak.QUEUED, flatpak.WORKING, flatpak.DONE):
            self._unchoose([job.app_id])
        self._refresh_done()
        if job.state == flatpak.DONE:
            self.installed.add(job.app_id)
            self.set_status(t('status.installed', name=job.name.upper()))
        elif job.state == flatpak.FAILED:
            self.set_status(t('status.failed', name=job.name.upper()), 'pink', 6000)
            self.event(error=True)

    def _show_install_progress(self):
        job = self.installer.current()
        finished, total = self.installer.counts()
        if job is not None:
            pct = f" {job.percent}%" if job.percent is not None else ''
            style(self.work_label, fg='accent')
            self.work_label.config(text=t('work.installing', name=job.name, pct=pct,
                                          n=finished + 1, total=total))
            if not self.work_bar.winfo_ismapped():
                self.work_bar.pack(fill="x", pady=(self.px(4), 0))
            self.work_bar.draw(fraction=(job.percent or 0) / 100)
        elif self.installer.busy():
            style(self.work_label, fg='accent')
            self.work_label.config(text=t('work.starting'))
        elif total:
            failed = sum(1 for j in self.installer.jobs.values() if j.state == flatpak.FAILED)
            style(self.work_label, fg='pink' if failed else 'muted')
            self.work_label.config(text=t('work.done_failed', failed=failed, total=total)
                                   if failed else t('work.done', total=total))
            if self.work_bar.winfo_ismapped():
                self.work_bar.pack_forget()

    # actions the pages' buttons share
    def action(self, key: str) -> None:
        ok = False
        if key == 'store':
            ok = core.open_store()
        elif key == 'settings':
            ok = core.open_settings()
        elif key.startswith('open:'):              # a SparkOS app, by its command
            ok = core.launch([key[5:]])
        elif key == 'anticheat':
            ok = core.open_url(catalog_mod.ANTICHEAT_URL)
        elif key == 'test_sound':
            cmd = checks.test_sound_cmd()
            ok = core.launch(cmd) if cmd else False
        elif key == 'secureboot_enroll':
            cmd = checks.secureboot_enroll_cmd()
            ok = core.launch(cmd) if cmd else False
        elif key in checks.SETTINGS_PAGES:
            ok = core.open_settings(checks.SETTINGS_PAGES[key])
        if ok:
            self.set_status(t('status.opened'))
            self.event()
        else:
            self.set_status(t('status.cant_open'), 'pink', 6000)
            self.event(error=True)

    def set_show_again(self, value: bool) -> None:
        self.show_again = value
        core.mark_done(value)

    # closing
    def close_question(self) -> str:
        """What Close asks: '' nothing, 'list' ticked and not installed, 'busy' installs
        running, 'both'."""
        ticked, busy = bool(self.chosen), self.installer.busy()
        return 'both' if ticked and busy else 'list' if ticked else 'busy' if busy else ''

    def close(self):
        if self.closing:
            return
        question = self.close_question() if self.ask else ''
        stops = ''
        if question in ('busy', 'both'):            # a running Jagex job is Spark Games' own
            jagex = any(j.games and j.state == flatpak.WORKING
                        for j in list(self.installer.jobs.values()))
            stops = ' ' + t('close.stops_jagex' if jagex else 'close.stops')
        if question in ('list', 'both'):
            names = ', '.join(e.label(LANG) for e in self.chosen.values())
            answer = messagebox.askbuttons(
                APP_NAME, t('close.list', names=names) + stops,
                [(t('close.cancel'), None, False), (t('close.close'), False, False),
                 (t('close.install'), True, True)], parent=self.root)
            if answer is None:
                return
            if answer:
                self.install_chosen()
                return
        elif question == 'busy':
            if not messagebox.askyesno(APP_NAME, t('close.installing') + stops,
                                       parent=self.root):
                return
        self.closing = True
        for page in self.pages.values():
            stop = getattr(page, 'stop', None)
            if stop:
                stop()
        self.installer.stop()
        core.mark_done(self.show_again)
        core.save_json('config.json', self.settings)
        log.info("--- shutting down ---")
        try:                                    # no glitch frame may fire after this
            for pending in self.root.tk.splitlist(self.root.tk.call('after', 'info')):
                self.root.after_cancel(pending)
        except tk.TclError:
            pass
        self.root.destroy()

    def run(self):
        self.root.mainloop()


# ─── Self-test: no display, no network, nothing installed ─────

AUTOSTART_PLACES = ('/etc/xdg/autostart',)


def self_test() -> int:
    failures: List[str] = []
    print(f"{APP_NAME} {VERSION} self-test")
    try:
        cat = catalog_mod.load()
        print(f"catalog: ok ({len(cat.launchers)} launchers, "
              f"{sum(len(c.apps) for c in cat.categories)} apps in {len(cat.categories)} "
              "categories)")
    except catalog_mod.CatalogError as exc:
        print(f"catalog: FAILED ({exc})")
        failures.append("catalog")
    try:
        import tkinter  # noqa: F401
        print(f"tk: ok ({tk.TkVersion})")
    except ImportError as exc:
        print(f"tk: FAILED ({exc})")
        failures.append("tk")
    for tool in ('flatpak', 'udisksctl', 'lsblk'):
        path = shutil.which(tool)
        print(f"{tool}: {path or 'MISSING'}")
        if not path:
            failures.append(tool)
    optional = ('xdg-user-dir', 'xdg-open', 'vulkaninfo', 'wpctl', 'pw-play', 'lpstat',
                'scanimage', 'nmcli', 'bluetoothctl', 'rpm-ostree', 'spark-settings')
    print("optional: " + "  ".join(f"{name}:{'yes' if shutil.which(name) else 'no'}"
                                   for name in optional))
    places = [core.autostart_file()] + [os.path.join(d, f'{APP_ID}.desktop')
                                        for d in AUTOSTART_PLACES]
    found = next((p for p in places if os.path.isfile(p)), None)
    print(f"autostart: {found or 'MISSING (looked in ' + ', '.join(places) + ')'}")
    if not found:
        failures.append("autostart entry")
    if found:
        try:
            with open(found, encoding='utf-8') as f:
                text = f.read()
            if '--first-login' not in text:
                print("autostart: FAILED (doesn't pass --first-login)")
                failures.append("autostart --first-login")
        except OSError as exc:
            print(f"autostart: FAILED ({exc})")
            failures.append("autostart readable")
    print(f"first login: {core.skip_first_login() or 'would open the window'}")
    if failures:
        print("FAILED: " + ", ".join(failures))
        return 1
    print("self-test passed")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog=APP_SLUG, description=f"{APP_NAME}: first-login "
                                     "setup for SparkOS.")
    parser.add_argument('--first-login', action='store_true',
                        help="open only if this is the first login (the autostart entry)")
    parser.add_argument('--page', choices=PAGES, default='welcome', help="start on this page")
    parser.add_argument('--self-test', action='store_true',
                        help="check the app list and the programs it needs; no display needed")
    parser.add_argument('--version', action='version', version=f"{APP_NAME} {VERSION}")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.first_login and core.skip_first_login():
        return 0
    core.setup_logging()
    try:
        app = App(args.page)
    except tk.TclError as exc:
        print(f"{APP_NAME} needs a display: {exc}", file=sys.stderr)
        return 1
    app.run()
    return 0
