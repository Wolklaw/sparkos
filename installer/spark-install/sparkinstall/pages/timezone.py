"""Time zone: a searchable list of every zone Anaconda knows. No map, no geolocation."""

from gi.repository import Gtk

try:
    from .. import a11y
except ImportError:
    import a11y
from .. import strings
from ..app import Page


def _norm(text: str) -> str:
    return " ".join(text.lower().replace("_", " ").split())


class Timezone(Page):
    title_key = "timezone_title"

    def __init__(self):
        super().__init__()
        self._app = None
        self._names = []
        self._shown = []

        self.intro = Gtk.Label(xalign=0, wrap=True)
        self.intro.add_css_class("body")
        strings.show(self.intro.set_text, "timezone_intro")
        self.search = Gtk.Entry()
        strings.show(self.search.set_placeholder_text, "timezone_search")
        strings.show(lambda text: a11y.name(self.search, text), "timezone_search")
        self.search.connect("changed", lambda *_: self._refresh())
        self.list = Gtk.ListBox()
        self.list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.list.connect("row-activated", self._activated)
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.set_child(self.list)
        self.none = Gtk.Label(xalign=0)
        self.none.add_css_class("dim")
        strings.show(self.none.set_text, "timezone_none")
        self.none.set_visible(False)
        self.message = Gtk.Label(xalign=0, wrap=True)
        self.message.add_css_class("warn")
        self.message.set_visible(False)

        for widget in (self.intro, self.search, scroll, self.none, self.message):
            self.append(widget)

    def enter(self, app) -> None:
        self._app = app
        if not self._names:
            app.client.call("timezones", done=self._got_zones)

    def _got_zones(self, ok, result) -> None:
        if not ok or not isinstance(result, dict):
            self._say("timezone_refused")
            return
        names = []
        for region, cities in result.items():
            for city in cities or []:
                names.append(f"{region}/{city}")
        self._names = sorted(names)
        self._refresh()

    def matches(self, query: str) -> list:
        """Zones whose name holds every word of `query` as a whole run, ignoring case and '_'."""
        q = _norm(query)
        return [name for name in self._names if q in _norm(name)]

    def _refresh(self) -> None:
        child = self.list.get_first_child()
        while child is not None:
            self.list.remove(child)
            child = self.list.get_first_child()
        self._shown = self.matches(self.search.get_text())
        for name in self._shown:
            self.list.append(Gtk.Label(label=name, xalign=0))
        self.none.set_visible(not self._shown)

    def _activated(self, _listbox, row) -> None:
        index = row.get_index()
        if 0 <= index < len(self._shown):
            self.choose(self._shown[index])

    def choose(self, zone: str) -> None:
        if self._app is None:
            return
        self._app.client.call("set_timezone", zone,
                              done=lambda ok, result: self._saved(zone, ok))

    def _saved(self, zone, ok) -> None:
        if not ok:
            self._say("timezone_refused")
            return
        strings.follow(self.message.set_text, lambda: strings.t("timezone_chosen", zone=zone),
                       slot=("timezone", "message"))
        self.message.set_visible(True)

    def _say(self, key) -> None:
        strings.follow(self.message.set_text, lambda: strings.t(key), slot=("timezone", "message"))
        self.message.set_visible(True)
