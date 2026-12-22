"""Welcome: the system language, what the graphics check picked, Edit partitions (GParted), and
the start checks. UEFI and memory block the install (Next hidden, a Shut down button); BitLocker
only warns, as the old %pre did."""

import json
import subprocess

from gi.repository import GLib, Gtk

import lang as _lang
try:
    from .. import a11y
except ImportError:
    import a11y
from .. import checks, strings
from ..app import Page

PICK_PATH = "/run/sparkos-installer/pick.json"
LSBLK = ["lsblk", "--json", "-o", "NAME,FSTYPE"]


class SystemProbe:
    """The real start checks, and the poweroff."""

    def uefi(self):
        return checks.uefi()

    def memory_ok(self):
        return checks.memory_ok()

    def bitlocker(self):
        out = subprocess.run(LSBLK, capture_output=True, text=True, timeout=30, check=True).stdout
        return checks.bitlocker_parts(out)

    def poweroff(self):
        subprocess.Popen(["systemctl", "poweroff"])


def read_pick(path=PICK_PATH) -> dict:
    """What sparkos-pick-image wrote; no file, or a bad one, is no pick."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


class Welcome(Page):
    title_key = "welcome_title"

    def __init__(self, probe=None, pick_path=PICK_PATH, spawn=None, watch=None):
        super().__init__()
        self._probe = probe or SystemProbe()
        self._pick_path = pick_path
        self._spawn = spawn or subprocess.Popen
        self._watch = watch or GLib.child_watch_add
        self._app = None
        self._blocked = False
        self._filled = False
        self._loading = False
        self.language_ids = []

        self._problem_keys = []     # the start-check sentences (keys) shown in the blocker
        self._bitlocker_keys = []   # the BitLocker block (keys) when it is shown

        self.intro = _label("welcome_intro", "body")
        self.installer_title = _label("welcome_installer_language", "micro")
        self.installer_language = Gtk.DropDown.new_from_strings(["English", "Français"])
        self.installer_language.set_selected(1 if strings.current() == "fr" else 0)
        _named(self.installer_language, "welcome_installer_language")
        self.installer_language.connect("notify::selected", self._installer_chosen)
        self.language_title = _label("welcome_language", "micro")
        self.language = Gtk.DropDown()
        _named(self.language, "welcome_language")
        self.language.connect("notify::selected", self._language_chosen)
        self.graphics_title = _label("welcome_graphics", "micro")
        self.reason = _label("", "body")
        self.blocker = _label("", "warn")
        self.shutdown = Gtk.Button()
        strings.show(self.shutdown.set_label, "welcome_shut_down")
        _named(self.shutdown, "welcome_shut_down")
        self.shutdown.connect("clicked", lambda *_: self._probe.poweroff())
        self.bitlocker = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.bitlocker.add_css_class("panel")
        self.bitlocker.set_visible(False)
        self.bitlocker_text = _label("", "warn")
        self.bitlocker.append(self.bitlocker_text)
        self.message = _label("", "warn")
        self.message.set_visible(False)
        self.gparted_text = _label("welcome_gparted_text", "dim")
        self.gparted = Gtk.Button()
        strings.show(self.gparted.set_label, "welcome_gparted")
        _named(self.gparted, "welcome_gparted")
        self.gparted.connect("clicked", lambda *_: self._edit_partitions())

        for widget in (self.intro, self.installer_title, self.installer_language,
                       self.language_title, self.language, self.graphics_title,
                       self.reason, self.blocker, self.shutdown, self.bitlocker, self.message,
                       self.gparted_text, self.gparted):
            self.append(widget)

    # --- the page -----------------------------------------------------------------------------

    def blocked(self) -> bool:
        return self._blocked

    def enter(self, app) -> None:
        self._app = app
        pick = read_pick(self._pick_path)
        self.reason.set_text(str(pick.get("reason") or ""))
        self.reason.set_visible(bool(pick.get("reason")))
        self.graphics_title.set_visible(bool(pick.get("reason")))

        problems = []
        if not self._probe.uefi():
            problems.append("welcome_no_uefi")
        if not self._probe.memory_ok():
            problems.append("welcome_low_memory")
        self._blocked = bool(problems)
        self._problem_keys = problems
        self._show_blocker()
        self.blocker.set_visible(self._blocked)
        self._show_bitlocker()
        self.shutdown.set_visible(self._blocked or self.bitlocker.get_visible())
        if not self._filled:
            app.client.call("languages", done=self._got_languages)

    def can_next(self) -> bool:
        return not self._blocked

    def _show_blocker(self) -> None:
        strings.follow(self.blocker.set_text,
                       lambda: "\n".join(strings.t(k) for k in self._problem_keys),
                       slot=("welcome", "blocker"))

    def _show_bitlocker(self) -> None:
        try:
            found = self._probe.bitlocker()
        except Exception:  # noqa: BLE001 - a failed check is not "no BitLocker"
            self._bitlocker_keys = ["welcome_bitlocker_unknown"]
            self._show_bitlocker_text()
            self.bitlocker.set_visible(True)
            return
        if not found:
            self.bitlocker.set_visible(False)
            return
        self._bitlocker_keys = ["welcome_bitlocker_title", "welcome_bitlocker_lead",
                                "welcome_bitlocker_a", "welcome_bitlocker_b", "welcome_bitlocker_c"]
        self._show_bitlocker_text()
        self.bitlocker.set_visible(True)

    def _show_bitlocker_text(self) -> None:
        strings.follow(self.bitlocker_text.set_text,
                       lambda: "\n".join(strings.t(k) for k in self._bitlocker_keys),
                       slot=("welcome", "bitlocker"))

    # --- the installer's own language -----------------------------------------------------------

    def _installer_chosen(self, dropdown, _param) -> None:
        """Switches the installer's text (not the system language) and re-renders every page."""
        code = "fr" if dropdown.get_selected() == 1 else "en"
        if code == strings.current():
            return
        strings.set_language(code)
        strings.retranslate()

    # --- system language ----------------------------------------------------------------------

    def _got_languages(self, ok, result) -> None:
        if not ok or not isinstance(result, list):
            return
        items = [d for d in result if isinstance(d, dict) and d.get("language-id")]
        items.sort(key=lambda d: str(d.get("english-name", "")))
        self.language_ids = [d["language-id"] for d in items]
        labels = [_language_label(d) for d in items]
        wanted = _lang.ui_language()
        self._loading = True
        self.language.set_model(Gtk.StringList.new(labels))
        if wanted in self.language_ids:
            self.language.set_selected(self.language_ids.index(wanted))
        self._loading = False
        self._filled = True

    def _language_chosen(self, dropdown, _param) -> None:
        index = dropdown.get_selected()
        if self._loading or self._app is None or not 0 <= index < len(self.language_ids):
            return
        language = self.language_ids[index]

        def got_locales(ok, result):
            if not ok or not isinstance(result, list) or not result:
                self._say("welcome_language_failed")
                return
            locale = result[0].get("locale-id") if isinstance(result[0], dict) else None
            if not locale:
                self._say("welcome_language_failed")
                return
            self._app.client.call("set_language", locale, done=self._language_set)
        self._app.client.call("locales", language, done=got_locales)

    def _language_set(self, ok, _result) -> None:
        if not ok:
            self._say("welcome_language_failed")

    # --- Edit partitions ----------------------------------------------------------------------

    def _edit_partitions(self) -> None:
        proc = self._spawn(["pkexec", "gparted"])
        self._watch(proc.pid, self._gparted_closed)

    def _gparted_closed(self, _pid, _status) -> None:
        if self._app is None:
            return
        self._app.client.call("scan", done=self._scanned)

    def _scanned(self, ok, _result) -> None:
        if not ok:
            self._say("welcome_scan_failed")

    def _say(self, key) -> None:
        strings.follow(self.message.set_text, lambda: strings.t(key), slot=("welcome", "message"))
        self.message.set_visible(True)


def _label(key, css) -> Gtk.Label:
    label = Gtk.Label(xalign=0, wrap=True)
    label.add_css_class(css)
    if key:
        strings.show(label.set_text, key)
    return label


def _named(widget, key) -> None:
    """The accessible name of a control, kept in the current language."""
    strings.show(lambda text: a11y.name(widget, text), key)


def _language_label(d) -> str:
    english = str(d.get("english-name") or d.get("language-id"))
    native = str(d.get("native-name") or "")
    return english if not native or native == english else f"{english} ({native})"
