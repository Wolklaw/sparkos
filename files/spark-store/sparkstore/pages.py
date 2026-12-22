"""The Home and Search pages, and the app cards both use."""

from typing import TYPE_CHECKING, List, Optional

import tkinter as tk

from . import sparkapps
from .appstream import App
from .catalog import CATEGORIES, ROWS
from .text import t
from .ui import Card, chip, scrollable
from .widgets import T, GlitchText, WolkButton, bg_key, style

if TYPE_CHECKING:
    from .app import Store


def clear(frame: tk.Misc) -> None:
    for child in frame.winfo_children():
        child.destroy()


def section(store: 'Store', parent: tk.Misc, title: str, note: str = '') -> GlitchText:
    """A section heading; its channels tear when the page opens (store.headings)."""
    px = store.px
    head = style(tk.Frame(parent), bg='bg')
    head.pack(fill="x", padx=px(16), pady=(px(16), px(6)))
    text = GlitchText(head, title.upper(), store.tkfont(11), 'bg', split=1)
    text.pack(side="left")
    store.headings.append(text)
    if note:
        style(tk.Label(head, text=note, font=store.font(8, False), anchor="w"),
              bg='bg', fg='muted').pack(side="left", padx=(px(8), 0), pady=(px(3), 0))
    return text


def wrap_on_resize(container: tk.Misc, labels: List[tk.Label], pad: int,
                   slack: int = 0) -> None:
    """Wrap the labels' text at the container's width. With slack, text that already wraps
    a little early is left alone (each change lays out the page again)."""
    def fit(event):
        width = max(80, event.width - pad)
        for label in labels:
            if not label.winfo_exists():
                continue
            now = int(label.cget("wraplength") or 0)
            if now != width and not (0 < now <= width <= now + slack):
                label.config(wraplength=width)
    container.bind("<Configure>", fit, add="+")


def card_wrap(store: 'Store', columns: int, icon: int) -> int:
    """How wide a card's text will be, worked out before the cards exist, so the page is
    laid out once instead of once per card."""
    px = store.px
    width = store.body.winfo_width()
    if width < px(300):
        width = store.root.winfo_width()
    if width < px(300):
        width = px(1120)
    width -= px(28) + px(18)                    # page margins and the scrollbar
    column = width // columns - px(4)
    return max(px(120), column - icon - px(20) - px(10) - px(8))


def app_card(store: 'Store', parent: tk.Misc, app: App, compact: bool = False,
             wrap: int = 0) -> Card:
    """One app: icon, name, who makes it, summary, and chips."""
    px = store.px
    card = Card(parent, command=lambda: store.open_app(app))
    inner = card.inner
    bg = bg_key(inner)
    icon = style(tk.Label(inner, bd=0), bg=bg)
    icon.pack(side="left", anchor="n", padx=(px(10), px(10)), pady=px(10))
    size = px(40) if compact else px(48)
    if app.kind == 'spark':
        spark = store.spark_by_id.get(app.id)
        store.icons.put(icon, app.id, sparkapps.icon_path(spark) if spark else None, size)
    else:
        store.icons.put(icon, app.id, store.catalog.icon_path(app, size), size)
    col = style(tk.Frame(inner), bg=bg)
    col.pack(side="left", fill="both", expand=True, pady=px(8), padx=(0, px(10)))
    name = style(tk.Label(col, text=app.name, font=store.font(10), anchor="w",
                    justify="left", wraplength=wrap), fg='text', bg=bg)
    name.pack(fill="x")
    who = app.developer or app.id
    dev = style(tk.Label(col, text=who, font=store.font(8, False), anchor="w",
                   justify="left", wraplength=wrap), fg='muted', bg=bg)
    dev.pack(fill="x")
    labels = [name, dev]
    if app.summary:
        summary = style(tk.Label(col, text=app.summary, font=store.font(9, False), anchor="w",
                                 justify="left", wraplength=wrap),
                        fg='text', bg=bg)
        summary.pack(fill="x", pady=(px(3), 0))
        labels.append(summary)
    chips = style(tk.Frame(col), bg=bg)
    made = [chip(chips, text, store.font(7), colour, filled, px)
            for text, colour, filled in store.chips_for(app)]
    rows = [style(tk.Frame(chips),
                  bg=bg) for _ in made]       # made now, so card.wire() reaches them
    shape: List[int] = []

    def flow(width: int) -> None:
        """Chips side by side, onto a new line when the card is too narrow for them."""
        lines: List[List[tk.Misc]] = []
        used = 0
        for c in made:
            need = c.winfo_reqwidth() + px(4)
            if not lines or (used and used + need > width):
                lines.append([])
                used = 0
            lines[-1].append(c)
            used += need
        if [len(line) for line in lines] == shape:
            return
        shape[:] = [len(line) for line in lines]
        for row in rows:
            row.pack_forget()
        for i, line in enumerate(lines):
            rows[i].pack(fill="x", pady=(0 if i == 0 else px(3), 0))
            for c in line:
                c.pack(in_=rows[i], side="left", padx=(0, px(4)))
    if made:
        flow(wrap or 10 ** 6)
        chips.pack(fill="x", pady=(px(5), 0))
        col.bind("<Configure>", lambda e: flow(max(px(80), e.width - px(4))), add="+")
    wrap_on_resize(col, labels, px(4), slack=px(40))
    card.wire()
    return card


def grid_cards(store: 'Store', parent: tk.Misc, apps: List[App], columns: int = 3,
               compact: bool = False) -> tk.Frame:
    px = store.px
    grid = style(tk.Frame(parent), bg='bg')
    grid.pack(fill="x", padx=px(14))
    for c in range(columns):
        grid.columnconfigure(c, weight=1, uniform="cards")
    wrap = card_wrap(store, columns, px(40) if compact else px(48))
    for i, app in enumerate(apps):
        card = app_card(store, grid, app, compact, wrap)
        card.grid(row=i // columns, column=i % columns, sticky="nsew", padx=px(2), pady=px(2))
    return grid


def notice(store: 'Store', parent: tk.Misc, title: str, text: str, colour: str,
           button: Optional[tuple] = None) -> Card:
    """A flat panel with a coloured title: the catalog is missing, an error, a warning."""
    px = store.px
    card = Card(parent, bg='panel')
    style(card.edge, bg=colour)
    card.pack(fill="x", padx=px(16), pady=(px(10), 0))
    inner = card.inner
    style(tk.Label(inner, text=title.upper(), font=store.font(8),
             anchor="w"), bg='panel', fg=colour).pack(fill="x", padx=px(12), pady=(px(8), 0))
    body = style(tk.Label(inner, text=text, font=store.font(9, False),
                    anchor="w", justify="left"), bg='panel', fg='text')
    body.pack(fill="x", padx=px(12), pady=(px(2), px(8)))
    wrap_on_resize(inner, [body], px(28))
    if button:
        label, command = button
        WolkButton(inner, label, command, store.font(8)).pack(anchor="w", padx=px(10),
                                                              pady=(0, px(10)))
    return card


class HomePage:
    def __init__(self, store: 'Store'):
        self.store = store
        self.frame, self.inner, self.canvas = scrollable(store.body, 'bg', store.px)
        self.built_for = None

    def refresh(self, force: bool = False):
        store = self.store
        key = (store.catalog.loaded, len(store.catalog.apps), store.catalog_busy,
               store.installed_stamp, store.spark_stamp, store.catalog.error)
        if key == self.built_for and not force:
            return
        self.built_for = key
        y = self.canvas.yview()[0]
        clear(self.inner)
        px = store.px
        spark_apps = [s.as_app() for s in store.spark]
        section(store, self.inner, t('home.spark'), t('home.spark_note'))
        if spark_apps:
            grid_cards(store, self.inner, spark_apps, compact=True)
        else:
            style(tk.Label(self.inner, text=t('home.spark_none'), font=store.font(9, False),
                           anchor="w"),
                  bg='bg', fg='muted').pack(fill="x", padx=px(16))
        cat = store.catalog
        if not cat.loaded or store.catalog_busy and not cat.apps:
            notice(store, self.inner, t('catalog.reading_title'), t('catalog.reading'),
                   'accent')
        elif not cat.apps:
            if cat.error:
                text = t('catalog.broken', error=cat.error)
            else:
                text = t('catalog.missing')
            notice(store, self.inner, t('catalog.missing_title'), text, 'gold',
                   (t('catalog.get'), store.refresh_catalog) if store.flatpak_ok else None)
        else:
            exclude = set()
            for key, _ids, _cats in ROWS:
                apps = cat.row(key, exclude=exclude)
                exclude.update(a.id for a in apps)
                if apps:
                    section(store, self.inner, t(f'row.{key}'))
                    grid_cards(store, self.inner, apps)
            section(store, self.inner, t('home.browse'), t('home.more', n=len(cat.apps)))
            browse = style(tk.Frame(self.inner), bg='bg')
            browse.pack(anchor="w", padx=px(14))
            for c in range(5):
                browse.columnconfigure(c, uniform="browse")
            for i, (key, _cats) in enumerate(CATEGORIES):
                WolkButton(browse, t(f'cat.{key}'), lambda k=key: store.go('category', k),
                           store.font(8), padx=12, pady=5).grid(
                    row=i // 5, column=i % 5, sticky="ew", padx=(0, px(6)), pady=(0, px(6)))
        style(tk.Frame(self.inner, height=px(20)), bg='bg').pack()
        if y:
            self.inner.after_idle(lambda: self.canvas.yview_moveto(y))


class SearchPage:
    LIMIT = 60

    def __init__(self, store: 'Store'):
        self.store = store
        self.frame, self.inner, self.canvas = scrollable(store.body, 'bg', store.px)
        self.query = None
        self.results: List[App] = []

    def show(self, query: str, force: bool = False):
        if query == self.query and not force:
            return
        self.query = query
        store, px = self.store, self.store.px
        spark_apps = [s.as_app() for s in store.spark]
        results, total = store.catalog.search(query, self.LIMIT, extra=spark_apps)
        self.results = results
        clear(self.inner)
        if total:
            note = t('search.count', n=total) if total <= self.LIMIT else \
                t('search.count_more', n=total, shown=self.LIMIT)
        else:
            note = ''
        section(store, self.inner, t('search.title', query=query.strip()), note)
        if not results:
            text = t('search.none') if store.catalog.apps else t('search.no_catalog')
            style(tk.Label(self.inner, text=text, font=store.font(9, False), anchor="w",
                           justify="left"),
                  bg='bg', fg='muted').pack(fill="x", padx=px(16))
        else:
            grid_cards(store, self.inner, results, columns=2)
        style(tk.Frame(self.inner, height=px(20)), bg='bg').pack()
        self.canvas.yview_moveto(0)

    def first(self) -> Optional[App]:
        return self.results[0] if self.results else None

    def show_category(self, key: str, limit: int = 0):
        """Every app in a category, LIMIT at a time (Show more adds the next ones)."""
        store, px = self.store, self.store.px
        limit = limit or self.LIMIT
        self.query = None
        apps = store.catalog.category(key)
        self.results = apps[:limit]
        clear(self.inner)
        section(store, self.inner, t(f'cat.{key}'), t('search.count', n=len(apps)))
        if not apps:
            style(tk.Label(self.inner, text=t('search.no_catalog') if not store.catalog.apps else
                     t('cat.empty'), font=store.font(9, False),
                     anchor="w"), bg='bg', fg='muted').pack(fill="x", padx=px(16))
        else:
            grid_cards(store, self.inner, self.results, columns=2)
        if len(apps) > limit:
            WolkButton(self.inner, t('cat.more', n=min(self.LIMIT, len(apps) - limit)),
                       lambda: self.show_category(key, limit + self.LIMIT), store.font(8)
                       ).pack(anchor="w", padx=px(16), pady=(px(10), 0))
            y = self.canvas.yview()[0]
        else:
            y = 0
        style(tk.Frame(self.inner, height=px(20)), bg='bg').pack()
        self.inner.after_idle(lambda: self.canvas.yview_moveto(y if limit > self.LIMIT else 0))


