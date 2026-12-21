"""The Failed page: what stopped, the log paths, and a Close button that ends the installer.

Task 7 adds the rest (save the log to a USB drive, restart). It is terminal: no Back, no Next.
"""

from gi.repository import Gtk

try:
    from .. import a11y
except ImportError:
    import a11y
from .. import strings
from ..app import Page


class Failed(Page):
    title_key = "failed_title"
    terminal = True

    def __init__(self):
        super().__init__()
        self._app = None
        self.text = Gtk.Label(xalign=0, wrap=True)
        self.text.add_css_class("body")
        strings.show(self.text.set_text, "failed_text")
        self.message = Gtk.Label(xalign=0, wrap=True)
        self.message.add_css_class("warn")
        self.logs_title = Gtk.Label(xalign=0)
        self.logs_title.add_css_class("micro")
        strings.show(self.logs_title.set_text, "failed_logs")
        self.logs = Gtk.Label(xalign=0, wrap=True, selectable=True)
        self.logs.add_css_class("dim")
        self.close_button = Gtk.Button()
        strings.show(self.close_button.set_label, "failed_close")
        self.close_button.add_css_class("suggested")
        self.close_button.set_halign(Gtk.Align.START)
        strings.show(lambda text: a11y.name(self.close_button, text), "failed_close")
        self.close_button.connect("clicked", lambda *_: self._close())
        for widget in (self.text, self.message, self.logs_title, self.logs, self.close_button):
            self.append(widget)

    def enter(self, app) -> None:
        self._app = app
        failure = app.failure or ("", [])
        self.message.set_text(failure[0])
        self.logs.set_text("\n".join(failure[1]) or "-")

    def _close(self) -> None:
        if self._app is not None:
            self._app.quit()
