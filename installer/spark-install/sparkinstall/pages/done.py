"""Done: the install finished. The one action is Restart, and the text says to take the USB stick out
first. Terminal: no Back, no Next."""

import subprocess

from gi.repository import Gtk

try:
    from .. import a11y
except ImportError:
    import a11y
from .. import strings
from ..app import Page


def restart(run=subprocess.run) -> bool:
    """Asks systemd to reboot the computer (the live session is allowed to, through logind).
    True when the command ran and said so."""
    try:
        result = run(["systemctl", "reboot"], check=False)
    except OSError:
        return False
    return result.returncode == 0


class Done(Page):
    title_key = "done_title"
    terminal = True
    stage = "done"

    def __init__(self, run=None):
        super().__init__()
        self._run = run or subprocess.run
        self.text = Gtk.Label(xalign=0, wrap=True)
        self.text.add_css_class("body")
        strings.show(self.text.set_text, "done_text")
        self.message = Gtk.Label(xalign=0, wrap=True)
        self.message.add_css_class("warn")
        self.message.set_visible(False)
        self.restart_button = Gtk.Button()
        strings.show(self.restart_button.set_label, "done_restart")
        self.restart_button.add_css_class("suggested")
        self.restart_button.set_halign(Gtk.Align.START)
        strings.show(lambda text: a11y.name(self.restart_button, text), "done_restart")
        self.restart_button.connect("clicked", lambda *_: self._restart())
        for widget in (self.text, self.message, self.restart_button):
            self.append(widget)

    def _restart(self) -> None:
        if not restart(self._run):
            self.message.set_visible(True)
            strings.follow(self.message.set_text, lambda: strings.t("restart_failed"),
                           slot=("done", "message"))
