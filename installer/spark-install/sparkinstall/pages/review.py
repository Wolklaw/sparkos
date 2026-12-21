"""Review: every change the install will make, in words, the destructive ones first and under their
own heading. The page asks Anaconda again on entry (the disks may have changed since the Disk
page), and Install goes through App.install(), which checks the disks once more before it starts.
Next is hidden: Install is the way on."""

from gi.repository import Gtk

try:
    from .. import a11y
except ImportError:
    import a11y
from .. import storage as S
from .. import strings
from ..app import Page


class Review(Page):
    title_key = "review_title"

    def __init__(self, disk, progress):
        super().__init__()
        self._disk = disk            # the Disk page: its plan and its check of the disks
        self._progress = progress    # the page the install moves to once the backend accepts it
        self._app = None
        self._plan = None
        self._message_key = None
        self.rows = []               # (destructive, label), in the order drawn

        self.intro = Gtk.Label(xalign=0, wrap=True)
        self.intro.add_css_class("body")
        strings.show(self.intro.set_text, "review_intro")
        self.lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.message = Gtk.Label(xalign=0, wrap=True)
        self.message.add_css_class("warn")
        self.message.set_visible(False)
        self._groups = []
        self.install = Gtk.Button()
        strings.show(self.install.set_label, "review_install")
        self.install.add_css_class("suggested")
        self.install.set_halign(Gtk.Align.START)
        strings.show(lambda text: a11y.name(self.install, text), "review_install")
        self.install.connect("clicked", lambda *_: self._install())

        for widget in (self.intro, self.lines, self.message, self.install):
            self.append(widget)
        # the sentences are written again on a language switch
        strings.follow(lambda _none: self._draw(), lambda: None, slot=("review", "language"))

    def blocked(self) -> bool:
        return True

    def group_titles(self) -> list:
        return [label.get_text() for label in self._groups]

    # --- the page -----------------------------------------------------------------------------

    def enter(self, app) -> None:
        self._app = app
        self._check()

    def _check(self) -> None:
        """Scans the disks again. Changed disks send the user back to Disk; a valid choice is drawn."""
        app = self._app

        def checked(verdict):
            if app is None or app.current is not self:
                return
            if verdict == "changed":
                app.go(app.pages.index(self._disk))
                return
            if verdict == "failed":
                self._disk.say_notice("review_check_failed")
                app.go(app.pages.index(self._disk))
                return
            self._plan = self._disk.plan if verdict == "same" else None
            if self._plan is None:
                app.go(app.pages.index(self._disk))
                return
            else:
                self._say(None)
            self._draw()
        self._disk._verify(checked)

    def _draw(self) -> None:
        while (child := self.lines.get_first_child()) is not None:
            self.lines.remove(child)
        self.rows, self._groups = [], []
        if self._plan is not None:
            lines = S.review_lines(self._plan, self._disk._disks, lang=strings.current())
            for destructive, text in lines:
                title = strings.t("review_group_destructive" if destructive else "review_group_safe")
                if not self._groups or self._groups[-1].get_text() != title:
                    heading = Gtk.Label(xalign=0)
                    heading.add_css_class("micro")
                    heading.set_text(title)
                    self._groups.append(heading)
                    self.lines.append(heading)
                label = Gtk.Label(xalign=0, wrap=True)
                label.add_css_class("warn" if destructive else "body")
                label.set_text(text)
                self.rows.append((destructive, label))
                self.lines.append(label)
        self.install.set_sensitive(self._can_install())

    def _can_install(self) -> bool:
        return self._plan is not None and self._disk.can_next()

    def _say(self, key) -> None:
        """Shows a sentence under the lines (None hides it); it follows a language switch."""
        self._message_key = key
        self.message.set_visible(key is not None)
        if key is not None:
            strings.follow(self.message.set_text, lambda: strings.t(self._message_key),
                           slot=("review", "message"))

    # --- installing -----------------------------------------------------------------------------

    def _install(self) -> None:
        if self._app is None or not self._can_install():
            self._say("review_not_ready")
            return
        self._app.install(done=self._started)

    def _started(self, ok, result) -> None:
        app = self._app
        if app is None:
            return
        if not ok:
            if app.current is self:
                self._say("install_refused")
            return
        if app.current is self:
            app.go(app.pages.index(self._progress))
