"""The installer window: a fullscreen GTK 4 window with one page on screen at a time, a Back and
Next footer, and the look kept live through a11y.Live.

Pages are Gtk.Box subclasses (Page). The window asks them whether Next may go on (`can_next`),
and tells them when they are shown (`enter`) or left (`leave`, which may say no). A failure goes to
the Failed page: the backend or Anaconda going away, or an install that stopped with an error.
"""

import time

from gi.repository import GLib, Gtk

try:
    from . import a11y
except ImportError:
    import a11y
from . import look, strings

INSTALL_STALL_S = 30 * 60   # an install with no progress or done for this long has stalled
WATCH_EVERY_S = 30          # how often the watchdog looks


class Page(Gtk.Box):
    """One page of the installer. Pages override what they need."""

    title_key = ""
    terminal = False            # the Failed page: no Back, no Next
    stage = None                # "progress" or "done" for the install's pages: where a reconnect goes

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.set_margin_start(24)
        self.set_margin_end(24)
        self.set_margin_top(12)
        self.set_margin_bottom(12)

    def can_next(self) -> bool:
        return True

    def blocked(self) -> bool:
        """True when the page says the install cannot go on at all: Next is hidden, Back stays."""
        return False

    def enter(self, app) -> None:
        """The page is on screen now."""

    def leave(self, app) -> bool:
        """Return False to keep the page on screen (Back or Next is refused)."""
        return True


class App:
    def __init__(self, client, pages, failed, environ=None, stall_s=INSTALL_STALL_S,
                 watch_every_s=WATCH_EVERY_S, clock=time.monotonic, quit_loop=None):
        self.client = client
        self._quit_loop = quit_loop  # ends the main loop (the launcher's GLib.MainLoop.quit)
        self._installing = False     # an install the backend accepted, not yet done or failed
        self.direction = 0           # +1 for Next, -1 for Back, while a move is under way
        self.install_guard = None    # fn(proceed): asked before the install call; proceed(bool)
        self.stall_s = stall_s
        self.watch_every_s = watch_every_s
        self.clock = clock
        self._last_event = 0.0      # when the install last reported (progress, or started)
        self._watch_id = None
        self.pages = list(pages)
        self.failed = failed
        self.index = -1
        self.current = None
        self.failure = None          # (message, log paths) once the Failed page is shown
        self.failure_key = None      # the strings key of the message, when there is one
        self.finished = False        # an install reported success: a later close is not a failure
        self.lost_backend = False    # the backend could not be reached or went away (a crash)
        self.log_paths = []
        self.last_progress = None    # the last progress event, for a Progress page shown late

        self.live = a11y.Live(look.css, environ=environ)

        self.window = Gtk.Window()
        self.window.add_css_class("spark-install")
        strings.show(self.window.set_title, "window_title")
        strings.show(lambda text: a11y.name(self.window, text), "window_title")
        self.window.fullscreen()
        self.window.connect("close-request", self._close_requested)

        self.heading = Gtk.Label(xalign=0)
        self.heading.add_css_class("heading")
        self.notice = Gtk.Label(xalign=0, wrap=True)
        self.notice.add_css_class("warn")
        strings.show(self.notice.set_text, "install_running")
        self.notice.set_visible(False)
        self.stack = Gtk.Stack(vexpand=True)
        self._names = {}
        for i, page in enumerate(self.pages):
            self._add(page, f"page-{i}")
        self._add(self.failed, "failed")

        self.back_button = Gtk.Button()
        strings.show(self.back_button.set_label, "back")
        strings.show(lambda text: a11y.name(self.back_button, text), "back")
        self.next_button = Gtk.Button()
        strings.show(self.next_button.set_label, "next")
        self.next_button.add_css_class("suggested")
        strings.show(lambda text: a11y.name(self.next_button, text), "next")
        self.back_button.connect("clicked", lambda *_: self.back())
        self.next_button.connect("clicked", lambda *_: self.next())

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        footer.set_margin_start(24)
        footer.set_margin_end(24)
        footer.set_margin_bottom(12)
        footer.append(self.back_button)
        spacer = Gtk.Box(hexpand=True)
        footer.append(spacer)
        footer.append(self.next_button)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.set_margin_top(12)
        root.append(self.heading)
        root.append(self.notice)
        root.append(self.stack)
        root.append(footer)
        self.window.set_child(root)

        client.on_event("gone", self._gone)
        client.on_event("done", self._done)
        client.on_event("progress", self._progress)
        client.on_event("state", self._state)
        client.call("log_paths", done=self._got_logs)
        if self.pages:
            self.go(0)

    def _add(self, page, name) -> None:
        self._names[id(page)] = name
        # A page taller than the window (the Disk page with a shrink slider and a summary) scrolls
        # inside the stack: Back and Next stay on screen (50960184841: gui-036 had them cut off).
        scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                    propagate_natural_height=False)
        scroll.set_child(page)
        self.stack.add_named(scroll, name)

    # --- moving between pages -----------------------------------------------------------------

    def go(self, index: int) -> bool:
        """Shows the page at `index`, unless the page on screen refuses to leave."""
        if self.current is not None and not self.current.leave(self):
            return False
        self.index = index
        self._show(self.pages[index])
        return True

    def next(self) -> None:
        if self.current is None or self.current.terminal or not self.current.can_next():
            return
        if self.index + 1 < len(self.pages):
            self.direction = 1
            self.go(self.index + 1)

    def back(self) -> None:
        if self.current is None or self.current.terminal or self.index <= 0:
            return
        self.direction = -1
        self.go(self.index - 1)

    def refresh(self) -> None:
        """A page calls this when what Next depends on has changed."""
        self._sync()

    def _show(self, page) -> None:
        self.current = page
        self.stack.set_visible_child_name(self._names[id(page)])
        page.enter(self)
        self._sync()

    def _sync(self) -> None:
        page = self.current
        terminal = page is None or page.terminal
        blocked = not terminal and page.blocked()
        title = page.title_key if page and page.title_key else ""
        strings.follow(self.heading.set_text, lambda: strings.t(title) if title else "",
                       slot=("app", "heading"))
        self.back_button.set_visible(not terminal and self.index > 0)
        self.next_button.set_visible(not terminal and not blocked)
        can_go_on = (not terminal and not blocked and page.can_next()
                     and self.index + 1 < len(self.pages))
        self.next_button.set_sensitive(can_go_on)

    # --- quitting -------------------------------------------------------------------------------

    def quit(self) -> None:
        """Ends the main loop. The backend is not told: it quits by itself once it has no window
        and no install (server.py)."""
        if self._quit_loop is not None:
            self._quit_loop()

    def _close_requested(self, _window) -> bool:
        """The close button and the window manager. During an install the window stays open (the
        install runs in the backend, and a closed window would leave the user blind to it); without
        one the loop ends and the window closes."""
        if self._installing:
            self.notice.set_visible(True)
            return True
        self.quit()
        return False

    def _settle(self) -> None:
        """An install has ended one way or the other."""
        self._installing = False
        self.notice.set_visible(False)

    # --- failures -----------------------------------------------------------------------------

    def fail(self, message: str, log_paths=None, key=None) -> None:
        """Shows the Failed page. The first failure stands; later ones are ignored. With a key, the
        Failed page draws the message in the current language and again after a switch."""
        if self.failure is not None:
            return
        logs = self.log_paths if log_paths is None else log_paths
        self.failure = (message, list(logs))
        self.failure_key = key
        self._show(self.failed)

    # --- the install ----------------------------------------------------------------------------

    def install(self, done=None) -> None:
        """Starts the install, once install_guard (if any) says the disks still match the choice.
        From the moment the backend accepts it, a stall shows the Failed page."""
        def start():
            def started(ok, result):
                # The backend may have reported the install's end before this reply (a failure
                # that comes at once): then there is nothing to settle here. A refusal is settled.
                if not ok:
                    self._cancel_watch()
                    self._settle()
                if done is not None:
                    done(ok, result)
            self._installing = True     # set before the call: a done event can come first
            self._watch()
            self.client.call("install", done=started)

        def checked(proceed):
            if proceed:
                start()
            elif done is not None:
                done(False, strings.t("disk_changed"))
        if self.install_guard is None:
            start()
        else:
            self.install_guard(checked)

    def _watch(self) -> None:
        self._last_event = self.clock()
        self._cancel_watch()
        self._watch_id = GLib.timeout_add(max(1, int(self.watch_every_s * 1000)), self._check_stall)

    def _cancel_watch(self) -> None:
        if self._watch_id is not None:
            GLib.source_remove(self._watch_id)
            self._watch_id = None

    def _check_stall(self) -> bool:
        if self.failure is not None or self.finished:
            self._watch_id = None
            return False
        if self.clock() - self._last_event >= self.stall_s:
            self._watch_id = None
            self.fail(strings.t("install_stalled"), key="install_stalled")
            self._settle()
            return False
        return True

    def _progress(self, event) -> None:
        self._last_event = self.clock()
        self.last_progress = event

    def _state(self, event) -> None:
        """The backend's state, sent when this window connects (or reconnects after a crash): an
        install that runs goes straight to Progress, one that ended goes to Done or Failed."""
        phase = event.get("phase")
        if phase == "installing":
            progress = event.get("progress")
            self.last_progress = progress if isinstance(progress, dict) else None
            self._installing = True
            self._watch()
            self._show_stage("progress")
        elif phase == "done":
            self.finished = True
            self._show_stage("done")
        elif phase == "failed":
            self.fail(strings.t("install_failed"), key="install_failed")

    def _show_stage(self, stage) -> None:
        page = next((p for p in self.pages if p.stage == stage), None)
        if page is None or page is self.current:
            return
        self.index = self.pages.index(page)
        self._show(page)

    def _got_logs(self, ok, result) -> None:
        if ok and isinstance(result, list):
            self.log_paths = [str(p) for p in result]
            if self.failure is not None and not self.failure[1]:
                # a failure reported before the logs came in (a reconnect): show them now
                self.failure = (self.failure[0], list(self.log_paths))
                if self.current is self.failed:
                    self.failed.enter(self)

    def _gone(self, _event) -> None:
        if not self.finished:
            self.lost_backend = True
            self.fail(strings.t("lost_backend"), key="lost_backend")
        self._settle()

    def _done(self, event) -> None:
        self._cancel_watch()
        if event.get("ok"):
            self.finished = True
        else:
            self.fail(strings.t("install_failed"), key="install_failed")
        self._settle()
