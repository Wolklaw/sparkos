"""Look: the theme and the glitch slip, applied to the installer at once (a11y.Live reloads the
live user's file) and carried to the new system by the backend's run copy (set_look)."""

from gi.repository import Gtk

try:
    from .. import a11y
except ImportError:
    import a11y
from .. import look as look_choice, strings
from ..app import Page


class LookPage(Page):
    title_key = "look_title"

    def __init__(self, environ=None):
        super().__init__()
        self._environ = environ
        self._app = None
        self._loading = True
        theme, glitch = look_choice.choice(environ)

        self.intro = Gtk.Label(xalign=0, wrap=True)
        self.intro.add_css_class("body")
        strings.show(self.intro.set_text, "look_intro")
        self.theme_title = Gtk.Label(xalign=0)
        self.theme_title.add_css_class("micro")
        strings.show(self.theme_title.set_text, "look_theme")
        self.theme = Gtk.DropDown()
        strings.follow(lambda _none: self._theme_names(), lambda: None, slot=("look", "themes"))
        self.theme.set_selected(look_choice.THEMES.index(theme))
        strings.show(lambda text: a11y.name(self.theme, text), "look_theme")
        self.theme.connect("notify::selected", self._changed)
        self.glitch_title = Gtk.Label(xalign=0)
        self.glitch_title.add_css_class("micro")
        strings.show(self.glitch_title.set_text, "look_glitch")
        self.glitch = Gtk.Switch()
        self.glitch.set_active(glitch)
        self.glitch.set_halign(Gtk.Align.START)
        strings.show(lambda text: a11y.name(self.glitch, text), "look_glitch")
        self.glitch.connect("notify::active", self._changed)
        self.glitch_text = Gtk.Label(xalign=0, wrap=True)
        self.glitch_text.add_css_class("dim")
        strings.show(self.glitch_text.set_text, "look_glitch_text")
        self.message = Gtk.Label(xalign=0, wrap=True)
        self.message.add_css_class("warn")
        self.message.set_visible(False)
        self._loading = False

        for widget in (self.intro, self.theme_title, self.theme, self.glitch_title, self.glitch,
                       self.glitch_text, self.message):
            self.append(widget)

    def enter(self, app) -> None:
        self._app = app

    def _theme_names(self) -> None:
        """The theme names in the current language. Rebuilding the list must not save a choice."""
        chosen, was_loading = self.theme.get_selected(), self._loading
        self._loading = True
        try:
            self.theme.set_model(Gtk.StringList.new([strings.t("look_dark"), strings.t("look_light")]))
            self.theme.set_selected(chosen)
        finally:
            self._loading = was_loading

    def _changed(self, *_) -> None:
        if self._loading or self._app is None:
            return
        theme = look_choice.THEMES[self.theme.get_selected()]
        look_choice.set_choice(theme, self.glitch.get_active(), self._app.client,
                               environ=self._environ, done=self._saved)

    def _saved(self, ok, _message) -> None:
        self.message.set_visible(not ok)
        if not ok:
            strings.show(self.message.set_text, "look_failed")
