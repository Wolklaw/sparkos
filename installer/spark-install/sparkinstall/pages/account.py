"""Account: the first account, an administrator. The window checks the rules the installer can
state itself (a name, a Linux user name that is not reserved, a password of at least 8 characters
that is typed twice). Anaconda gets the plain password and hashes it; it is never logged."""

import re

from gi.repository import Gtk

try:
    from .. import a11y
except ImportError:
    import a11y
from .. import strings
from ..app import Page

MIN_PASSWORD = 8
MAX_NAME = 128
USER = re.compile(r"[a-z][a-z0-9_-]{0,31}")
RESERVED = {"root", "daemon", "bin", "sys", "sync", "games", "man", "lp", "mail", "news", "uucp",
            "proxy", "www-data", "backup", "list", "irc", "gnats", "nobody", "sshd", "polkitd",
            "dbus", "tss", "liveuser", "nfsnobody", "adm", "operator", "shutdown", "halt", "ftp",
            "gdm"}


def account_errors(full_name: str, user: str, password: str, confirm: str) -> list:
    """The string keys of every rule the fields break; [] when the account can be made."""
    errors = []
    name = full_name.strip()
    if not name or len(name) > MAX_NAME or any(ord(c) < 32 for c in name):
        errors.append("account_err_name")
    if not USER.fullmatch(user):
        errors.append("account_err_user")
    elif user in RESERVED or user.startswith("systemd-"):
        errors.append("account_err_reserved")
    if len(password) < MIN_PASSWORD:
        errors.append("account_err_short")
    if password != confirm:
        errors.append("account_err_mismatch")
    return errors


class Account(Page):
    title_key = "account_title"

    def __init__(self):
        super().__init__()
        self._app = None
        self._guessed = ""          # the user name the last guess put in the field
        self._user_edited = False   # the user typed a name: stop guessing
        self._sending = False
        self._accepted = False

        self.intro = Gtk.Label(xalign=0, wrap=True)
        self.intro.add_css_class("body")
        strings.show(self.intro.set_text, "account_intro")
        self.full_name = self._entry("account_name", visible=True)
        self.user = self._entry("account_user", visible=True)
        self.user_hint = Gtk.Label(xalign=0)
        self.user_hint.add_css_class("dim")
        strings.show(self.user_hint.set_text, "account_user_hint")
        self.password = self._entry("account_password", visible=False)
        self.confirm = self._entry("account_confirm", visible=False)
        self.message = Gtk.Label(xalign=0, wrap=True)
        self.message.add_css_class("warn")
        self.message.set_visible(False)

        self.full_name.connect("changed", self._name_changed)
        self.user.connect("changed", self._user_changed)
        for field in (self.password, self.confirm):
            field.connect("changed", lambda *_: self._edited())

        for widget in (self.intro, self._title("account_name"), self.full_name,
                       self._title("account_user"), self.user, self.user_hint,
                       self._title("account_password"), self.password,
                       self._title("account_confirm"), self.confirm, self.message):
            self.append(widget)

    def _title(self, key) -> Gtk.Label:
        label = Gtk.Label(xalign=0)
        label.add_css_class("micro")
        strings.show(label.set_text, key)
        return label

    def _entry(self, key, visible) -> Gtk.Entry:
        entry = Gtk.Entry()
        entry.set_visibility(visible)
        strings.show(lambda text: a11y.name(entry, text), key)
        return entry

    # --- the page -----------------------------------------------------------------------------

    def enter(self, app) -> None:
        self._app = app

    def can_next(self) -> bool:
        return not self._errors()

    def leave(self, app) -> bool:
        """Next sends the account to the backend; the page moves on only when the backend took it
        (then it calls app.next() itself)."""
        if self._accepted:
            self._accepted = False
            return True
        errors = self._errors()
        if errors:
            self._show(errors[0])
            return False
        if not self._sending:
            self._sending = True
            name, user = self.full_name.get_text().strip(), self.user.get_text()
            app.client.call("set_user", name, user, self.password.get_text(),
                            done=lambda ok, result: self._user_set(app, ok, result))
        return False

    def _user_set(self, app, ok, result) -> None:
        self._sending = False
        if ok:
            self._accepted = True
            app.next()
            return
        strings.follow(self.message.set_text,
                       lambda: f"{strings.t('account_refused')} {result}", slot=("account", "message"))
        self.message.set_visible(True)

    # --- field handlers -----------------------------------------------------------------------

    def _errors(self) -> list:
        return account_errors(self.full_name.get_text(), self.user.get_text(),
                              self.password.get_text(), self.confirm.get_text())

    def _show(self, key) -> None:
        fields = {"min": MIN_PASSWORD} if key == "account_err_short" else {}
        strings.follow(self.message.set_text, lambda: strings.t(key, **fields),
                       slot=("account", "message"))
        self.message.set_visible(True)

    def _edited(self) -> None:
        self.message.set_visible(False)
        errors = self._errors()
        if errors and self._app is not None and self.password.get_text():
            if "account_err_mismatch" in errors or "account_err_short" in errors:
                self._show(errors[0])
        if self._app is not None:
            self._app.refresh()

    def _name_changed(self, *_) -> None:
        name = self.full_name.get_text().strip()
        if name and not self._user_edited and self._app is not None:
            self._app.client.call("guess_username", name, done=self._guessed_user)
        self._edited()

    def _guessed_user(self, ok, result) -> None:
        if ok and isinstance(result, str) and not self._user_edited:
            self._guessed = result
            self.user.set_text(result)

    def _user_changed(self, *_) -> None:
        if self.user.get_text() != self._guessed:
            self._user_edited = True
        self._edited()
