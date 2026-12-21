"""The Failed page: what stopped, the tail of each Anaconda log (read-only, scrollable, size-capped),
the file names, and three actions. Save copies the logs to a USB drive the user picks; Restart
reboots; Close ends the installer. It is terminal: no Back, no Next.

The message is kept as a key (App.failure_key) when there is one, so it follows a language switch.
"""

import os
import shutil
import subprocess

from gi.repository import GLib, Gtk

try:
    from .. import a11y
except ImportError:
    import a11y
from .. import strings
from ..app import Page
from .done import restart

LOG_TAIL_BYTES = 16 * 1024      # the end of each log the page shows: the rest is in Save's copy


def read_tail(path, limit=LOG_TAIL_BYTES) -> str:
    """The last `limit` bytes of a log as text, starting at a whole line. Raises OSError when the
    file cannot be read (missing, or not readable by the window's user)."""
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        size = f.tell()
        f.seek(max(0, size - limit))
        text = f.read(limit).decode("utf-8", "replace")
    if size > limit and "\n" in text:
        text = text.split("\n", 1)[1]
    return text


def save_logs(paths, folder) -> list:
    """Copies each log file into `folder` as spark-install-<name>. Returns the names written.
    Raises OSError when a copy fails (the folder is missing, read-only, or a log can't be read)."""
    names = []
    for path in paths:
        name = "spark-install-" + os.path.basename(path)
        shutil.copyfile(path, os.path.join(folder, name))
        names.append(name)
    return names


class Failed(Page):
    title_key = "failed_title"
    terminal = True

    def __init__(self, run=None):
        super().__init__()
        self._app = None
        self._run = run or subprocess.run
        self._paths = []
        self._saved = None           # (key, fields) of the last save, or None
        self.text = Gtk.Label(xalign=0, wrap=True)
        self.text.add_css_class("body")
        strings.show(self.text.set_text, "failed_text")
        self.message = Gtk.Label(xalign=0, wrap=True)
        self.message.add_css_class("warn")
        strings.follow(self.message.set_text, self._message_text, slot=("failed", "message"))
        self.logs_title = Gtk.Label(xalign=0)
        self.logs_title.add_css_class("micro")
        strings.show(self.logs_title.set_text, "failed_logs")
        self.log_view = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR,
                                     monospace=True)
        self.log_view.add_css_class("dim")
        self.log_scroll = Gtk.ScrolledWindow(min_content_height=200, vexpand=True)
        self.log_scroll.set_child(self.log_view)
        self.paths = Gtk.Label(xalign=0, wrap=True, selectable=True)
        self.paths.add_css_class("dim")
        self.unreadable = Gtk.Label(xalign=0, wrap=True)
        self.unreadable.add_css_class("warn")
        self.unreadable.set_visible(False)
        self._unreadable = ([], False)  # (names that could not be read, none could be)
        strings.follow(self.unreadable.set_text, self._unreadable_text, slot=("failed", "unreadable"))
        self.saved = Gtk.Label(xalign=0, wrap=True)
        self.saved.add_css_class("body")
        self.saved.set_visible(False)
        self.save_button = Gtk.Button()
        strings.show(self.save_button.set_label, "failed_save")
        strings.show(lambda text: a11y.name(self.save_button, text), "failed_save")
        self.save_button.connect("clicked", lambda *_: self._save())
        self.restart_button = Gtk.Button()
        strings.show(self.restart_button.set_label, "failed_restart")
        strings.show(lambda text: a11y.name(self.restart_button, text), "failed_restart")
        self.restart_button.connect("clicked", lambda *_: self._restart())
        self.close_button = Gtk.Button()
        strings.show(self.close_button.set_label, "failed_close")
        self.close_button.add_css_class("suggested")
        strings.show(lambda text: a11y.name(self.close_button, text), "failed_close")
        self.close_button.connect("clicked", lambda *_: self._close())
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        for button in (self.save_button, self.restart_button, self.close_button):
            actions.append(button)
        for widget in (self.text, self.message, self.logs_title, self.log_scroll, self.unreadable,
                       self.paths, self.saved, actions):
            self.append(widget)

    def _message_text(self) -> str:
        app = self._app
        if app is None or app.failure is None:
            return ""
        key = getattr(app, "failure_key", None)
        return strings.t(key) if key else app.failure[0]

    def enter(self, app) -> None:
        self._app = app
        failure = app.failure or ("", [])
        self._paths = list(failure[1])
        self.message.set_text(self._message_text())
        self.paths.set_text("\n".join(self._paths) or "-")
        self._read_logs()
        self._show_saved()

    def log_text(self) -> str:
        buffer = self.log_view.get_buffer()
        return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)

    def _read_logs(self) -> None:
        parts, missing = [], []
        for path in self._paths:
            try:
                parts.append(f"== {os.path.basename(path)} ==\n{read_tail(path)}")
            except OSError:
                missing.append(os.path.basename(path))
        self.log_view.get_buffer().set_text("\n\n".join(parts))
        self._unreadable = (missing, not parts)
        self.unreadable.set_visible(bool(missing) or not parts)
        self.unreadable.set_text(self._unreadable_text())

    def _unreadable_text(self) -> str:
        names, none_readable = self._unreadable
        if none_readable:
            return strings.t("failed_logs_unreadable")
        return " ".join(strings.t("failed_log_unreadable", name=name) for name in names)

    def _save(self) -> None:
        if not self._paths:
            self._say("failed_no_logs")
            return
        dialog = Gtk.FileDialog()
        strings.show(dialog.set_title, "failed_save_pick")
        dialog.select_folder(self._app.window if self._app else None, None, self._picked)

    def _picked(self, dialog, result) -> None:
        try:
            folder = dialog.select_folder_finish(result)
        except GLib.Error:
            return                      # the user closed the dialog
        path = folder.get_path()
        if path is None:                # a remote or device location: nothing to copy to
            self._say("failed_save_failed")
            return
        try:
            save_logs(self._paths, path)
        except OSError:
            self._say("failed_save_failed")
        else:
            self._say("failed_saved")

    def _say(self, key, **fields) -> None:
        self._saved = (key, fields)
        self._show_saved()

    def _show_saved(self) -> None:
        if self._saved is None:
            self.saved.set_visible(False)
            return
        key, fields = self._saved
        self.saved.set_visible(True)
        strings.follow(self.saved.set_text, lambda: strings.t(key, **fields), slot=("failed", "saved"))

    def _restart(self) -> None:
        if not restart(self._run):
            self._say("restart_failed")

    def _close(self) -> None:
        if self._app is not None:
            self._app.quit()
