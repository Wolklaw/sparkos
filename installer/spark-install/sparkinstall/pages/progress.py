"""Installing: the step Anaconda is on, named in its own words, and no Back or Next. A success moves
on to Done. A failure is App's to show (the Failed page), so this page only waits for it."""

from gi.repository import Gtk

from .. import strings
from ..app import Page


class Progress(Page):
    title_key = "progress_title"
    terminal = True     # no Back, no Next: the install cannot be stepped back from
    stage = "progress"

    def __init__(self, done):
        super().__init__()
        self.done_page = done
        self._app = None
        self._listening = False
        self._step = None           # (step, steps) from the last progress event
        self.step_label = Gtk.Label(xalign=0)
        self.step_label.add_css_class("micro")
        strings.follow(self.step_label.set_text, self._step_text, slot=("progress", "step"))
        self.message_label = Gtk.Label(xalign=0, wrap=True)
        self.message_label.add_css_class("body")
        self.wait_label = Gtk.Label(xalign=0, wrap=True)
        self.wait_label.add_css_class("warn")
        strings.show(self.wait_label.set_text, "progress_wait")
        for widget in (self.step_label, self.message_label, self.wait_label):
            self.append(widget)

    def enter(self, app) -> None:
        self._app = app
        if not self._listening:
            self._listening = True
            app.client.on_event("progress", self._progress)
            app.client.on_event("done", self._done)
        last = getattr(app, "last_progress", None)
        if last:                    # shown after the install began (a reconnect): the last step
            self._progress(last)
        # the install may have ended before this page was shown
        if getattr(app, "finished", False):
            app.go(app.pages.index(self.done_page))

    def _step_text(self) -> str:
        if self._step is None or self._step[1] <= 0:
            return strings.t("progress_starting")
        return strings.t("progress_step", step=self._step[0], steps=self._step[1])

    def _progress(self, event) -> None:
        self._step = (int(event.get("step") or 0), int(event.get("steps") or 0))
        self.step_label.set_text(self._step_text())
        self.message_label.set_text(str(event.get("message") or ""))

    def _done(self, event) -> None:
        app = self._app
        if app is None or app.current is not self or not event.get("ok"):
            return
        app.go(app.pages.index(self.done_page))
