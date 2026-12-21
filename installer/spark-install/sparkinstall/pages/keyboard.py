"""Keyboard: the layout list, a field to try it, and the live switch. Choosing a layout sets it for
the installer's session at once (set_layouts) and writes the compositor's keyboard line, so typing
matches the installed system from the first key."""

import os
import re
import signal

from gi.repository import Gtk

try:
    from .. import a11y
except ImportError:
    import a11y
from .. import strings
from ..app import Page

PID_FILE = "spark-compositor.pid"
KEYBOARD_LINE = re.compile(r"\s*keyboard(\s|$)")


def split_layout(layout_id: str) -> tuple:
    """'fr (bepo)' -> ('fr', 'bepo'); 'de' -> ('de', '')."""
    if layout_id.endswith(")") and " (" in layout_id:
        base, variant = layout_id[:-1].split(" (", 1)
        return base, variant
    return layout_id, ""


def default_conf_path() -> str:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "spark", "compositor", "compositor.conf")


def write_conf(path: str, layout: str, variant: str) -> None:
    """Replaces the keyboard line of compositor.conf and keeps every other line."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        lines = []
    kept = [line for line in lines if not KEYBOARD_LINE.match(line)]
    while kept and not kept[-1].strip():
        kept.pop()
    kept.append(f"keyboard layout={layout} variant={variant}")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(kept) + "\n")
    os.replace(tmp, path)


def reload_compositor(runtime_dir=None, kill=os.kill) -> bool:
    """SIGHUP the running compositor so it reads compositor.conf again. Only a compositor that wrote
    its own pid file is signalled (older builds die from SIGHUP). False when it could not be told."""
    rt = runtime_dir if runtime_dir is not None else os.environ.get("XDG_RUNTIME_DIR", "")
    try:
        with open(os.path.join(rt, PID_FILE), encoding="utf-8") as f:
            pid = int(f.read().strip())
        with open(f"/proc/{pid}/comm", encoding="utf-8") as f:
            comm = f.read().strip()
    except (OSError, ValueError):
        return False
    if comm not in ("spark-composito", "spark-compositor"):
        return False
    try:
        kill(pid, signal.SIGHUP)
    except OSError:
        return False
    return True


class Keyboard(Page):
    title_key = "keyboard_title"

    def __init__(self, conf_path=None, reload=None):
        super().__init__()
        self._conf_path = conf_path or default_conf_path()
        self._reload = reload or reload_compositor
        self._app = None
        self._filled = False
        self._loading = False
        self.layout_ids = []

        self.intro = Gtk.Label(xalign=0, wrap=True)
        self.intro.add_css_class("body")
        strings.show(self.intro.set_text, "keyboard_intro")
        self.layout_title = Gtk.Label(xalign=0)
        self.layout_title.add_css_class("micro")
        strings.show(self.layout_title.set_text, "keyboard_layout")
        self.layout = Gtk.DropDown()
        strings.show(lambda text: a11y.name(self.layout, text), "keyboard_layout")
        self.layout.connect("notify::selected", self._chosen)
        self.try_title = Gtk.Label(xalign=0)
        self.try_title.add_css_class("micro")
        strings.show(self.try_title.set_text, "keyboard_try")
        self.try_field = Gtk.Entry()
        strings.show(lambda text: a11y.name(self.try_field, text), "keyboard_try")
        self.message = Gtk.Label(xalign=0, wrap=True)
        self.message.add_css_class("warn")
        self.message.set_visible(False)

        for widget in (self.intro, self.layout_title, self.layout, self.try_title, self.try_field,
                       self.message):
            self.append(widget)

    def enter(self, app) -> None:
        self._app = app
        if not self._filled:
            app.client.call("keyboard_layouts", done=self._got_layouts)

    def _got_layouts(self, ok, result) -> None:
        if not ok or not isinstance(result, list):
            self._say("keyboard_refused")
            return
        items = [d for d in result if isinstance(d, dict) and d.get("layout-id")]
        items.sort(key=lambda d: str(d.get("description", "")))
        self.layout_ids = [d["layout-id"] for d in items]
        labels = [str(d.get("description") or d["layout-id"]) for d in items]
        self._loading = True
        self.layout.set_model(Gtk.StringList.new(labels))
        if "us" in self.layout_ids:
            self.layout.set_selected(self.layout_ids.index("us"))
        self._loading = False
        self._filled = True

    def _chosen(self, dropdown, _param) -> None:
        index = dropdown.get_selected()
        if self._loading or self._app is None or not 0 <= index < len(self.layout_ids):
            return
        layout_id = self.layout_ids[index]
        self._app.client.call("set_layouts", [layout_id],
                              done=lambda ok, result: self._layout_set(layout_id, ok, result))

    def _layout_set(self, layout_id, ok, _result) -> None:
        if not ok:
            self._say("keyboard_refused")
            return
        layout, variant = split_layout(layout_id)
        try:
            write_conf(self._conf_path, layout, variant)
        except OSError:
            self._reload()
            self._say("keyboard_write_failed")
            return
        self._reload()
        self.message.set_visible(False)

    def _say(self, key) -> None:
        strings.follow(self.message.set_text, lambda: strings.t(key), slot=("keyboard", "message"))
        self.message.set_visible(True)
