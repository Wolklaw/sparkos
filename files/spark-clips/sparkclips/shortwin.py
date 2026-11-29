"""The short window: the moments in order on the left, the one you are on to its right (its
part of the clip, framing and caption, with a phone-shaped preview), then the cards and the
sound. Make the short hands a plan to short.make_short on the app's thread.

It is not modal: the library stays usable, and Add puts the clip selected there at the end."""

import os
import threading
import tkinter as tk
from typing import Any, Dict, List, Optional

from . import clipfile, library, short, vertical
from .core import duration_text
from .text import t
from .widgets import T, Segmented, Toggle, WolkButton

MIN_MOMENT = short.MIN_MOMENT
PREVIEW_W = 180


def _time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"


def moment_for(clip: library.Clip) -> Optional[Dict[str, Any]]:
    """A new moment for a clip: all of it, cropped in the middle. None if it can't be read."""
    info = clipfile.probe(clip.path)
    length = float(info.get('duration') or 0)
    if not info.get('video') or length < MIN_MOMENT:
        return None
    return {'file': clip.path, 'name': clip.name, 'length': length, 'from': 0.0,
            'to': round(length, 1), 'mode': 'crop', 'position': 0.5, 'caption': '',
            'mic': False, 'tracks': int(info.get('audio') or 0)}


def plan_of(moments: List[Dict[str, Any]], cards: Dict[str, str], music: str,
            game: float, music_level: float) -> Dict[str, Any]:
    """What the window holds, as the plan short.make_short takes."""
    keep = ('file', 'from', 'to', 'mode', 'position', 'caption', 'mic')
    return {'moments': [{k: m[k] for k in keep} for m in moments],
            'title': cards.get('title', ''), 'subtitle': cards.get('subtitle', ''),
            'end': cards.get('end', ''), 'music': music,
            'game_level': game, 'music_level': music_level}


def total_seconds(plan: Dict[str, Any]) -> float:
    cards = (short.TITLE_SECONDS if plan['title'].strip() else 0) + \
        (short.END_SECONDS if plan['end'].strip() else 0)
    return cards + sum(max(0.0, m['to'] - m['from']) for m in plan['moments'])


class ShortWindow:
    def __init__(self, app, clips: List[library.Clip]):
        self.app = app
        px = self.px = app.px
        self.moments: List[Dict[str, Any]] = []
        self.frames: Dict[str, Any] = {}           # file -> a PIL frame for the preview
        self.index = -1
        self.loading = False
        self.music = ''
        self.photo = None
        self.paint_job = None

        win = self.win = tk.Toplevel(app.root)
        app.short_window = win
        app.short_add = self.add
        win.title(t('short.title'))
        win.configure(bg=T["bg"])
        win.transient(app.root)
        win.bind("<Destroy>", self._gone, add="+")
        body = tk.Frame(win, bg=T["bg"])
        body.pack(fill="both", expand=True, padx=px(16), pady=px(14))

        # the phone
        self.phone = tk.Label(body, bg=T["tile"], width=px(PREVIEW_W), height=px(320), bd=0,
                              highlightthickness=1, highlightbackground=T["line2"])
        self.phone.grid(row=0, column=0, rowspan=2, sticky="n", padx=(0, px(16)))

        # the moments, in order
        left = tk.Frame(body, bg=T["bg"])
        left.grid(row=0, column=1, sticky="nsew", padx=(0, px(16)))
        self.label(left, t('short.moments'))
        self.listbox = tk.Listbox(left, height=9, width=30, activestyle="none", exportselection=False,
                                  bg=T["panel"], fg=T["text"], selectbackground=T["hover"],
                                  selectforeground=T["accent"], highlightthickness=1,
                                  highlightbackground=T["line"], highlightcolor=T["accent"],
                                  relief="flat", bd=0, font=app.f_small)
        self.listbox.pack(fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", self._listed)
        row = tk.Frame(left, bg=T["bg"])
        row.pack(fill="x", pady=(px(6), 0))
        for key, command in (('up', lambda: self.move(-1)), ('down', lambda: self.move(1)),
                             ('remove', self.remove)):
            WolkButton(row, t('short.' + key), command, app.f_label, padx=px(6),
                       pady=px(2)).pack(side="left", padx=(0, px(4)))
        self.add_button = WolkButton(left, t('short.add'), self._add_selected, app.f_label,
                                     padx=px(6), pady=px(2))
        self.add_button.pack(anchor="w", pady=(px(6), 0))
        tk.Label(left, text=t('short.add_note'), bg=T["bg"], fg=T["muted"], font=app.f_small,
                 anchor="w", justify="left", wraplength=px(240)).pack(fill="x", pady=(px(4), 0))

        # the moment you are on
        edit = self.edit = tk.Frame(body, bg=T["bg"])
        edit.grid(row=0, column=2, sticky="nsew")
        self.name = tk.Label(edit, text="", bg=T["bg"], fg=T["text"], font=app.f_title,
                             anchor="w", wraplength=px(340), justify="left")
        self.name.pack(fill="x", pady=(0, px(4)))
        self.label(edit, t('vertical.framing'))
        self.framing = Segmented(edit, [(t('vertical.crop'), 'crop'), (t('vertical.fit'), 'fit')],
                                 'crop', self._mode, app.f_label)
        self.framing.pack(anchor="w")
        self.where = tk.Frame(edit, bg=T["bg"])
        self.where.pack(fill="x")
        self.position = tk.DoubleVar(value=0.5)
        self.label(self.where, t('vertical.position'))
        self.scale(self.where, self.position, 1.0, 0.01, self._changed)
        self.times = tk.Frame(edit, bg=T["bg"])
        self.times.pack(fill="x")
        self.start, self.end = tk.DoubleVar(value=0.0), tk.DoubleVar(value=1.0)
        self.label(self.times, t('trim.start'))
        self.start_bar = self.scale(self.times, self.start, 1.0, 0.1, self._changed)
        self.label(self.times, t('trim.end'))
        self.end_bar = self.scale(self.times, self.end, 1.0, 0.1, self._changed)
        self.span = tk.Label(self.times, text="", bg=T["bg"], fg=T["accent"], font=app.f_body,
                             anchor="w")
        self.span.pack(fill="x", pady=(px(4), 0))
        self.label(self.times, t('short.caption'))
        self.caption = tk.StringVar()
        self.entry(self.times, self.caption, 34)
        self.caption.trace_add('write', lambda *_: self._changed())
        self.mic = Toggle(self.times, t('vertical.mic'), False, lambda _v: self._changed(),
                          app.f_label)

        # cards and sound
        lower = tk.Frame(body, bg=T["bg"])
        lower.grid(row=1, column=1, columnspan=2, sticky="nsew", pady=(px(10), 0))
        lower.columnconfigure(0, weight=1)
        lower.columnconfigure(1, weight=1)
        cards = tk.Frame(lower, bg=T["bg"])
        cards.grid(row=0, column=0, sticky="nsew", padx=(0, px(16)))
        self.cards = {k: tk.StringVar() for k in ('title', 'subtitle', 'end')}
        for key, text in (('title', 'short.card_title'), ('subtitle', 'short.card_sub'),
                          ('end', 'short.card_end')):
            self.label(cards, t(text))
            self.entry(cards, self.cards[key], 30)
            self.cards[key].trace_add('write', lambda *_: self._summary())
        tk.Label(cards, text=t('short.cards_note'), bg=T["bg"], fg=T["muted"], font=app.f_small,
                 anchor="w").pack(fill="x", pady=(px(4), 0))
        sound = tk.Frame(lower, bg=T["bg"])
        sound.grid(row=0, column=1, sticky="nsew")
        self.label(sound, t('short.music'))
        self.music_label = tk.Label(sound, text=t('short.no_music'), bg=T["bg"], fg=T["muted"],
                                    font=app.f_small, anchor="w", justify="left",
                                    wraplength=px(300))
        self.music_label.pack(fill="x")
        row = tk.Frame(sound, bg=T["bg"])
        row.pack(fill="x", pady=(px(4), 0))
        WolkButton(row, t('short.choose'), self._choose, app.f_label, padx=px(6),
                   pady=px(2)).pack(side="left")
        WolkButton(row, t('short.clear'), lambda: self._music(''), app.f_label, padx=px(6),
                   pady=px(2)).pack(side="left", padx=(px(4), 0))
        self.game_level, self.music_level = tk.DoubleVar(value=0.7), tk.DoubleVar(value=0.8)
        self.label(sound, t('short.game_level'))
        self.scale(sound, self.game_level, 1.0, 0.05, None, px(260))
        self.label(sound, t('short.music_level'))
        self.scale(sound, self.music_level, 1.0, 0.05, None, px(260))

        foot = tk.Frame(win, bg=T["bg"])
        foot.pack(fill="x", padx=px(16), pady=(0, px(14)))
        self.total = tk.Label(foot, text="", bg=T["bg"], fg=T["accent"], font=app.f_body,
                              anchor="w")
        self.total.pack(fill="x")
        tk.Label(foot, text=t('short.note'), bg=T["bg"], fg=T["muted"], font=app.f_small,
                 anchor="w", justify="left", wraplength=px(760)).pack(fill="x",
                                                                      pady=(px(4), px(10)))
        row = tk.Frame(foot, bg=T["bg"])
        row.pack(fill="x")
        self.save_button = WolkButton(row, t('short.save'), self.go, app.f_label,
                                      variant="primary")
        self.save_button.pack(side="left")
        WolkButton(row, t('button.cancel'), win.destroy, app.f_label).pack(side="left",
                                                                           padx=(px(8), 0))
        for clip in clips:
            self.add(clip)
        self.show(0 if self.moments else -1)

    # ── little builders ──

    def label(self, parent: tk.Misc, text: str) -> None:
        tk.Label(parent, text=text.upper(), bg=T["bg"], fg=T["muted"], font=self.app.f_label,
                 anchor="w").pack(fill="x", pady=(self.px(8), self.px(2)))

    def scale(self, parent: tk.Misc, var, top, step, command, length: Optional[int] = None):
        bar = tk.Scale(parent, variable=var, from_=0.0, to=top, resolution=step,
                       orient="horizontal", length=length or self.px(340), showvalue=False,
                       command=command, bg=T["bg"], fg=T["text"], troughcolor=T["panel2"],
                       activebackground=T["accent"], highlightthickness=0, bd=0,
                       sliderrelief="flat")
        bar.pack(anchor="w")
        return bar

    def entry(self, parent: tk.Misc, var: tk.StringVar, width: int) -> tk.Entry:
        box = tk.Entry(parent, textvariable=var, width=width, bg=T["panel"], fg=T["text"],
                       insertbackground=T["accent"], relief="flat", bd=self.px(4),
                       highlightthickness=1, highlightbackground=T["line"],
                       highlightcolor=T["accent"], font=self.app.f_body)
        box.pack(anchor="w", fill="x")
        return box

    # ── the moments ──

    def add(self, clip: library.Clip) -> bool:
        if len(self.moments) >= short.MAX_MOMENTS:
            self.app.fail('error.short_title', t('short.full', count=short.MAX_MOMENTS))
            return False
        moment = moment_for(clip)
        if moment is None:
            self.app.fail('error.short_title', t('error.trim_unreadable', name=clip.name))
            return False
        self.moments.append(moment)
        self._grab(moment)
        self.show(len(self.moments) - 1)
        return True

    def _add_selected(self) -> None:
        clip = self.app.current()
        if clip is not None:
            self.add(clip)

    def move(self, step: int) -> None:
        i, j = self.index, self.index + step
        if 0 <= i < len(self.moments) and 0 <= j < len(self.moments):
            self.moments[i], self.moments[j] = self.moments[j], self.moments[i]
            self.show(j)

    def remove(self) -> None:
        if 0 <= self.index < len(self.moments):
            del self.moments[self.index]
            self.show(min(self.index, len(self.moments) - 1))

    def _listed(self, _e=None) -> None:
        chosen = self.listbox.curselection()
        if chosen and chosen[0] != self.index:
            self.show(chosen[0])

    def _rows(self) -> None:
        self.listbox.delete(0, "end")
        for n, m in enumerate(self.moments, 1):
            words = m['caption'] or m['name']
            self.listbox.insert("end", f"{n:>2}  {duration_text(m['to'] - m['from']):>6}  {words}")
        if 0 <= self.index < len(self.moments):
            self.listbox.selection_set(self.index)
            self.listbox.see(self.index)

    def show(self, index: int) -> None:
        """Put moment `index` in the editor (-1: none)."""
        self.index = index
        self._rows()
        on = 0 <= index < len(self.moments)
        self.save_button.set_enabled(bool(self.moments))
        for child in (self.where, self.times):
            if not on:
                child.pack_forget()
        if not on:
            self.name.config(text="")
            self.phone.config(image="")
            self._summary()
            return
        m = self.moments[index]
        self.loading = True
        try:
            self.name.config(text=m['name'])
            top = round(m['length'], 1)
            self.start_bar.config(to=top)
            self.end_bar.config(to=top)
            self.start.set(m['from'])
            self.end.set(m['to'])
            self.position.set(m['position'])
            self.caption.set(m['caption'])
            self.framing.set(m['mode'])
            self.mic.set(m['mic'])
            if m['tracks'] >= 2:
                self.mic.pack(anchor="w", pady=(self.px(8), 0))
            else:
                self.mic.pack_forget()
            self._layout(m['mode'])
        finally:
            self.loading = False
        self._summary()
        self._paint_soon()

    def _layout(self, mode: str) -> None:
        self.where.pack_forget()
        self.times.pack_forget()
        if mode == 'crop':
            self.where.pack(fill="x")
        self.times.pack(fill="x")

    def _mode(self, value: str) -> None:
        if self.loading or not 0 <= self.index < len(self.moments):
            return
        self.moments[self.index]['mode'] = value
        self._layout(value)
        self._paint_soon()

    def _changed(self, _v=None) -> None:
        """A control moved: keep the moment in step with the editor."""
        if self.loading or not 0 <= self.index < len(self.moments):
            return
        m = self.moments[self.index]
        caption = short._text(self.caption.get())
        moved = caption != m['caption']
        m.update({'from': round(self.start.get(), 1), 'to': round(self.end.get(), 1),
                  'position': self.position.get(), 'caption': caption,
                  'mic': bool(getattr(self.mic, 'value', False))})
        self._summary()
        self._paint_soon()
        if moved or _v is not None:
            self._rows()

    def _summary(self) -> None:
        if not 0 <= self.index < len(self.moments):
            self.span.config(text="")
        else:
            m = self.moments[self.index]
            ok = m['to'] - m['from'] >= MIN_MOMENT
            self.span.config(text=t('trim.summary', start=_time(m['from']), end=_time(m['to']),
                                    length=duration_text(max(0.0, m['to'] - m['from']))),
                             fg=T["accent"] if ok else T["pink"])
        plan = self.plan()
        self.total.config(text=t('short.summary', count=len(self.moments),
                                 length=duration_text(total_seconds(plan))))

    # ── sound ──

    def _choose(self) -> None:
        self.app.choose_music(lambda path: path and self._music(path))

    def _music(self, path: str) -> None:
        if not self.win.winfo_exists():
            return
        self.music = path or ''
        self.music_label.config(text=os.path.basename(self.music) if self.music
                                else t('short.no_music'),
                                fg=T["text"] if self.music else T["muted"])

    # ── the preview ──

    def _grab(self, moment: Dict[str, Any]) -> None:
        """One frame of the clip for the preview, a third of the way in, off the window's
        thread; the same file is grabbed once."""
        path = moment['file']
        if path in self.frames:
            return
        self.frames[path] = None
        at = moment['length'] / 3
        shot = os.path.join(library.thumb_dir(), f'short-preview-{abs(hash(path))}.jpg')

        def work():
            frame = None
            if clipfile.thumbnail(path, shot, 640, at=at):
                try:
                    from PIL import Image
                    with Image.open(shot) as img:
                        frame = img.convert('RGB')
                except Exception:                  # noqa: BLE001
                    frame = None
                try:
                    os.remove(shot)
                except OSError:
                    pass

            def ready():
                if frame is not None and self.win.winfo_exists():
                    self.frames[path] = frame
                    self._paint_soon()
            self.app.inbox.put(ready)
        threading.Thread(target=work, daemon=True, name='clips-short-preview').start()

    def _paint_soon(self) -> None:
        if self.paint_job is not None:
            try:
                self.win.after_cancel(self.paint_job)
            except tk.TclError:
                pass
        self.paint_job = self.win.after(120, self._paint)

    def _paint(self) -> None:
        self.paint_job = None
        if not 0 <= self.index < len(self.moments) or not self.win.winfo_exists():
            return
        m = self.moments[self.index]
        frame = self.frames.get(m['file'])
        if frame is None:
            return
        try:
            from PIL import ImageTk
            shot = vertical.preview(frame, m['mode'], m['position'], width=self.px(PREVIEW_W))
            if m['caption']:
                over = short.caption_image(m['caption']).resize(shot.size)
                shot = shot.convert('RGBA')
                shot.alpha_composite(over)
                shot = shot.convert('RGB')
            self.photo = ImageTk.PhotoImage(shot, master=self.win)
            self.phone.config(image=self.photo, width=shot.width, height=shot.height)
        except Exception:                          # noqa: BLE001 - no ImageTk: no preview
            pass

    # ── making it ──

    def plan(self) -> Dict[str, Any]:
        return plan_of(self.moments, {k: v.get() for k, v in self.cards.items()}, self.music,
                       round(self.game_level.get(), 2), round(self.music_level.get(), 2))

    def go(self) -> None:
        if not self.moments or self.app.exporting:
            return
        short_ones = [n for n, m in enumerate(self.moments) if m['to'] - m['from'] < MIN_MOMENT]
        if short_ones:
            self.show(short_ones[0])
            self.app.event(strong=True)
            return
        plan = self.plan()
        self.win.destroy()
        self.app.do_short(plan)

    def _gone(self, event) -> None:
        if event.widget is self.win:
            self.app.short_window = None
            self.app.short_add = None
