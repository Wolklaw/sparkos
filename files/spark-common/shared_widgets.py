"""The Wolklaw look for Tk: BotWatch's app palette, mono type, sharp corners, and one
recurring fault, the magenta and cyan channels slipping out of register.

This is the one copy of the widgets every Spark app shares. vendor.sh copies it into each app's
package as shared_widgets.py (git-ignored there), so each app still ships on its own. An app's
own widgets.py imports from it, adds its Mark (a MarkBase subclass with the glyph) and whatever
else only it uses, and may override IconButton._shape_extra for icons only it draws."""

import json
import os
import random
import sys
import traceback
from typing import Any, Callable, Dict, List, Optional, Tuple

import tkinter as tk
import tkinter.font as tkfont

try:
    from . import palettes
except ImportError:
    import palettes


SYSTEM_PATH = '/etc/spark/appearance.json'
_BAD = object()
_SURFACE_KEYS = ('bg', 'panel', 'panel2', 'hover', 'out_bg', 'tile')
_TEXT_KEYS = ('text', 'muted', 'dim', 'accent', 'pink', 'gold', 'sky', 'lilac', 'on_accent')
_LEGACY_KEYS = {'#1f6a66': 'line2', '#6f9f98': 'muted', '#3b6460': 'dim'}


def _appearance_path(environ=None) -> str:
    env = os.environ if environ is None else environ
    base = env.get('XDG_CONFIG_HOME') or os.path.join(os.path.expanduser('~'), '.config')
    return os.path.join(base, 'spark', 'appearance.json')


def _system_path(environ=None) -> str:
    env = os.environ if environ is None else environ
    return env.get('SPARK_APPEARANCE_SYSTEM') or SYSTEM_PATH


def _read_json(path: str):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return _BAD


def _parse(data, base: Tuple[str, bool, bool]) -> Tuple[str, bool, bool]:
    if not isinstance(data, dict):
        return base
    theme_raw = data.get('theme')
    theme = theme_raw if theme_raw in ('dark', 'light') else base[0]
    hc_raw = data.get('high_contrast')
    high_contrast = hc_raw if isinstance(hc_raw, bool) else base[1]
    gl_raw = data.get('glitch')
    glitch = gl_raw if isinstance(gl_raw, bool) else base[2]
    return (theme, high_contrast, glitch)


def _load(environ=None) -> Tuple[str, bool, bool]:
    """Read (theme, high_contrast, glitch) from user file over system default."""
    default = ('dark', False, True)
    sys_data = _read_json(_system_path(environ))
    base = default if sys_data is _BAD else _parse(sys_data, default)
    user_data = _read_json(_appearance_path(environ))
    if user_data is _BAD:
        return base
    return _parse(user_data, base)


def _load_strict(environ=None) -> Optional[Tuple[str, bool, bool]]:
    """Like _load(), but returns None when an existing file cannot be parsed as JSON."""
    default = ('dark', False, True)
    sys_data = _read_json(_system_path(environ))
    if sys_data is _BAD:
        return None
    user_data = _read_json(_appearance_path(environ))
    if user_data is _BAD:
        return None
    return _parse(user_data, _parse(sys_data, default))


def _stat_sig(path: str) -> Optional[Tuple[int, int]]:
    try:
        st = os.stat(path)
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


class Palette:
    """Live Tk palette backed by palettes.pick() and ~/.config/spark/appearance.json."""

    def __init__(self, environ=None):
        theme, high_contrast, glitch = _load(environ)
        self._theme = theme
        self._high_contrast = high_contrast
        self._glitch = glitch
        self._data: Dict[str, str] = self._build(theme, high_contrast, glitch)
        self._callbacks: List[Callable[[], None]] = []
        self._watch_root: Optional[tk.Misc] = None
        self._watch_after: Optional[str] = None

    @staticmethod
    def _build(theme: str, high_contrast: bool, glitch: bool) -> Dict[str, str]:
        data = {k.lower(): v for k, v in palettes.pick(theme, high_contrast, glitch).items()}
        # Tk rejects 'transparent', so Tk code always gets the real channel colours; whether
        # to draw them is T.glitch (False with glitch off or high contrast).
        data['ch_a'] = palettes.DARK['CH_A']
        data['ch_b'] = palettes.DARK['CH_B']
        return data

    def __getitem__(self, key: str) -> str:
        return self._data[key.lower()]

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and key.lower() in self._data

    def __iter__(self):
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    def keys(self):
        return self._data.keys()

    def values(self):
        return self._data.values()

    def items(self):
        return self._data.items()

    def get(self, key: str, default=None):
        return self._data.get(key.lower(), default)

    @property
    def theme(self) -> str:
        return self._theme

    @property
    def high_contrast(self) -> bool:
        return self._high_contrast

    @property
    def glitch(self) -> bool:
        return bool(self._glitch and not self._high_contrast)

    def key_for(self, colour: Optional[str], prefer: Tuple[str, ...] = ()) -> Optional[str]:
        """Reverse-lookup a hex colour to its palette key (checking `prefer` keys first)."""
        if not isinstance(colour, str) or not colour:
            return None
        needle = colour.lower()
        if needle in self._data and not needle.startswith('#'):
            return needle
        for k in prefer:
            if k in self._data and self._data[k].lower() == needle:
                return k
        for k, v in self._data.items():
            if v.lower() == needle:
                return k
        return _LEGACY_KEYS.get(needle)

    def on_change(self, callback: Callable[[], None]) -> Callable[[], None]:
        if callback not in self._callbacks:
            self._callbacks.append(callback)
        return callback

    def off_change(self, callback: Callable[[], None]) -> None:
        try:
            self._callbacks.remove(callback)
        except ValueError:
            pass

    def colour(self, value: str) -> str:
        """A palette key name resolves to its current colour; anything else is returned as is."""
        if isinstance(value, str) and not value.startswith('#') and value.lower() in self._data:
            return self._data[value.lower()]
        return value

    @staticmethod
    def _gone(exc: tk.TclError) -> bool:
        msg = str(exc)
        return 'invalid command name' in msg or 'bad window path name' in msg

    def _notify(self) -> None:
        for cb in list(self._callbacks):
            try:
                cb()
            except tk.TclError as exc:
                if self._gone(exc):
                    self.off_change(cb)  # its widget was destroyed
                else:
                    print(f'spark palette: callback {cb!r} failed: {exc}', file=sys.stderr)
            except Exception:
                print(f'spark palette: callback {cb!r} raised:', file=sys.stderr)
                traceback.print_exc()

    def _apply(self, theme: str, high_contrast: bool, glitch: bool, force: bool = False) -> bool:
        norm_theme = 'light' if theme == 'light' else 'dark'
        hc = bool(high_contrast)
        gl = bool(glitch)
        if not force and (norm_theme, hc, gl) == (self._theme, self._high_contrast, self._glitch):
            return False
        self._theme, self._high_contrast, self._glitch = norm_theme, hc, gl
        self._data = self._build(norm_theme, hc, gl)
        self._notify()
        return True

    def set_for_test(self, theme: str, high_contrast: bool, glitch: bool) -> None:
        """Swap palette immediately and notify listeners without touching files."""
        self._apply(theme, high_contrast, glitch, force=True)

    def _stop_watch(self) -> None:
        if self._watch_root is not None and self._watch_after is not None:
            try:
                self._watch_root.after_cancel(self._watch_after)
            except tk.TclError:
                pass
        self._watch_root = None
        self._watch_after = None

    def watch(self, root: tk.Misc, environ=None) -> None:
        """Poll user and system appearance.json every 250 ms and restyle on changes."""
        self._stop_watch()
        self._watch_root = root
        state = {'sig': (_stat_sig(_appearance_path(environ)), _stat_sig(_system_path(environ)))}
        initial = _load_strict(environ)
        if initial is not None:
            self._apply(*initial)

        def poll():
            if self._watch_root is not root:
                return
            try:
                if not root.winfo_exists():
                    self._stop_watch()
                    return
            except tk.TclError:
                self._stop_watch()
                return
            try:
                sig = (_stat_sig(_appearance_path(environ)), _stat_sig(_system_path(environ)))
                if sig != state['sig']:
                    loaded = _load_strict(environ)
                    if loaded is not None:
                        state['sig'] = sig
                        self._apply(*loaded)
            except Exception:
                traceback.print_exc()
            finally:
                try:
                    if self._watch_root is root:
                        self._watch_after = root.after(250, poll)
                except tk.TclError:
                    self._stop_watch()

        try:
            self._watch_after = root.after(250, poll)
            root.bind('<Destroy>', lambda e: self._stop_watch() if e.widget is root else None,
                      add='+')
        except tk.TclError:
            self._stop_watch()


T = Palette()


def _later(widget: tk.Misc, ms: int, fn: Callable[[], None]) -> None:
    """widget.after() that is cancelled when the widget is destroyed, so no timer outlives
    its window (a late callback would print "invalid command name")."""
    ids = getattr(widget, '_spark_afters', None)
    if ids is None:
        ids = set()
        setattr(widget, '_spark_afters', ids)

        def cancel(e):
            if e.widget is widget:
                for i in list(ids):
                    try:
                        # the timers live on the root, so cancel there (also frees the command)
                        widget._root().after_cancel(i)
                    except tk.TclError:
                        pass
                ids.clear()

        widget.bind('<Destroy>', cancel, add='+')

    def run():
        ids.discard(token[0])
        fn()

    token = [None]
    try:
        token[0] = widget._root().after(ms, run)
        ids.add(token[0])
    except tk.TclError:
        pass


def _register_widget(widget: tk.Misc, callback: Callable[[], None]) -> None:
    T.on_change(callback)
    try:
        widget.bind('<Destroy>', lambda e: T.off_change(callback) if e.widget is widget else None,
                    add='+')
    except tk.TclError:
        pass


def follow(widget: tk.Misc, callback: Callable[[], None]) -> Callable[[], None]:
    """Run `callback` now and after every palette change, until `widget` is destroyed. For
    drawing and derived colours (a mix of two keys) that style() cannot express; the callback
    reads T at call time."""
    _register_widget(widget, callback)
    callback()
    return callback


def style(widget: tk.Misc, **keys: str):
    """Configure `widget` with option->palette-key pairs now and on every palette change.
    Registration is dropped when the widget is destroyed. Returns the widget, so a
    constructor can be wrapped: style(tk.Label(parent, text=t), bg='panel', fg='text')."""
    stored: Optional[Dict[str, str]] = getattr(widget, '_spark_style_keys', None)
    is_new = stored is None
    if stored is None:
        stored = {}
        setattr(widget, '_spark_style_keys', stored)
    for opt, key in keys.items():
        stored[opt] = key.lower()

    if is_new:
        def apply():
            try:
                if not widget.winfo_exists():
                    T.off_change(apply)
                    return
                widget.configure(**{opt: T[key] for opt, key in stored.items()})
            except tk.TclError:
                T.off_change(apply)

        setattr(widget, '_spark_style_cb', apply)
        _register_widget(widget, apply)
    getattr(widget, '_spark_style_cb')()
    return widget


def _parent_bg_key(parent: tk.Misc) -> Optional[str]:
    stored = getattr(parent, '_spark_style_keys', None)
    if isinstance(stored, dict):
        for opt in ('bg', 'background'):
            if opt in stored:
                return stored[opt]
    try:
        return T.key_for(parent.cget('bg'), prefer=_SURFACE_KEYS)
    except tk.TclError:
        return None


def bg_key(widget: tk.Misc, default: str = 'bg') -> str:
    """The palette key behind `widget`'s background, for a child that sits on it:
    style(child, bg=bg_key(parent)). Read from what style() recorded, else mapped back from
    the colour (several keys share one colour under high contrast, so style the parent)."""
    return _parent_bg_key(widget) or default


def _bg_key_for(parent: tk.Misc, bg: str) -> Optional[str]:
    """The palette key behind `bg`. A key name (bg='panel') is preferred; a raw hex is
    mapped back (ambiguous under high contrast, where several keys share one colour)."""
    if isinstance(bg, str) and not bg.startswith('#') and bg.lower() in T:
        return bg.lower()
    pkey = _parent_bg_key(parent)
    if pkey and T[pkey].lower() == bg.lower():
        return pkey
    return T.key_for(bg, prefer=_SURFACE_KEYS)


MONO_FAMILIES = ("Cascadia Mono", "Cascadia Code", "JetBrains Mono", "Hack", "Noto Sans Mono",
                 "DejaVu Sans Mono", "Liberation Mono", "Consolas", "Courier New")


def pick_mono(root: tk.Misc) -> str:
    families = {name.lower(): name for name in tkfont.families(root)}
    for wanted in MONO_FAMILIES:
        if wanted.lower() in families:
            return families[wanted.lower()]
    return "TkFixedFont"


def mix(c1: str, c2: str, t: float) -> str:
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


class Glitch:
    """The house fault: a tear 450 ms after a window opens, again every 7-12 s, and on
    every event. Off when the desktop asks for no animation or glitch is off."""

    def __init__(self, root: tk.Misc, enabled: bool):
        self.root, self.enabled = root, enabled
        self.targets: List[Any] = []
        self._loop: Optional[str] = None

    def add(self, *targets) -> None:
        self.targets.extend(targets)
        if self.enabled and self._loop is None:
            self._loop = self.root.after(450, self._tick)

    def _tick(self) -> None:
        self.now()
        try:
            self._loop = self.root.after(random.randint(7000, 12000), self._tick)
        except tk.TclError:
            self._loop = None

    def stop(self) -> None:
        self.enabled = False
        if self._loop is not None:
            try:
                self.root.after_cancel(self._loop)
            except tk.TclError:
                pass
            self._loop = None

    def now(self, *targets, strong: bool = False) -> None:
        if not self.enabled or not T.glitch:
            return
        for target in (targets or tuple(self.targets)):
            try:
                if target.winfo_exists():
                    target.burst(strong)
                    continue
            except tk.TclError:
                pass
            if target in self.targets:
                self.targets.remove(target)


class MarkBase(tk.Canvas):
    """The house mark, split into channels. An app subclasses it as Mark, writes shape() (its
    glyph, in the 32-unit grid of its make_icons.py) and may set a docstring."""

    def __init__(self, parent: tk.Misc, size: int, bg: str):
        self._bg_key = _bg_key_for(parent, bg)
        bg = T.colour(bg)
        super().__init__(parent, width=size, height=size, bg=bg, highlightthickness=0, bd=0)
        self.size = size
        self.running = False
        self.bind("<Enter>", lambda _e: self.micro())
        _register_widget(self, self._restyle)
        self.draw()

    def _restyle(self):
        if not self.winfo_exists():
            T.off_change(self._restyle)
            return
        if self._bg_key:
            self.configure(bg=T[self._bg_key])
        if not T.glitch:
            self.running = False
        self.draw()

    def draw(self, a=(-1.0, 0.0), b=(1.0, 0.0), c=(0.0, 0.0), bars=()):
        # same 32-unit geometry as make_icons.py
        self.delete("all")
        s = self.size
        k = s / 32
        self.create_rectangle(0, 0, s - 1, s - 1, fill=T["tile"], outline=T["line2"])
        width = max(2, round(1.8 * k))

        def shape(offset, colour):
            self.shape(offset, colour, k, width)

        if T.glitch:
            shape(a, T["ch_a"])
            shape(b, T["ch_b"])
        shape(c if T.glitch else (0.0, 0.0), T["accent"])
        if T.glitch:
            for y0, h, colour in bars:
                self.create_rectangle(1, y0, s - 1, y0 + h, fill=colour, stipple="gray50", width=0)

    def shape(self, offset, colour, k, width):
        """Draw the glyph in one channel colour, shifted by offset (units of the 32 grid)."""
        raise NotImplementedError

    def micro(self):
        if not T.glitch:
            return
        if not self.running:
            self.draw(a=(-2.6, 0.4), b=(2.6, -0.4))
            _later(self, 130, lambda: None if (self.running or not self.winfo_exists()) else self.draw())

    def burst(self, strong: bool = False):
        if not T.glitch:
            if self.winfo_exists():
                self.running = False
                self.draw()
            return
        if self.running:
            return
        self.running = True
        frames = [((random.uniform(-5, -2), random.uniform(-1, 1)),
                   (random.uniform(2, 5), random.uniform(-1, 1)),
                   (random.uniform(-1.2, 1.2), 0.0),
                   [(random.randint(2, self.size - 4), random.randint(1, 3),
                     random.choice([T["ch_a"], T["ch_b"]])) for _ in range(random.randint(1, 3))])
                  for _ in range(8 if strong else 6)]

        def step(i=0):
            if not self.winfo_exists():
                return
            if not T.glitch:
                self.running = False
                self.draw()
                return
            if i < len(frames):
                self.draw(*frames[i])
                _later(self, 48, lambda: step(i + 1))
            else:
                self.draw()
                self.running = False

        step()


class GlitchText(tk.Canvas):
    """Text with the magenta/cyan ghosts always slightly out of register; tears on burst."""

    def __init__(self, parent: tk.Misc, text: str, font: tkfont.Font, bg: str,
                 fg: Optional[str] = None, split: int = 2):
        self._bg_key = _bg_key_for(parent, bg)
        bg = T.colour(bg)
        if fg is None:
            self._fg_key: Optional[str] = 'text'
            fg = T['text']
        else:
            self._fg_key = T.key_for(fg, prefer=_TEXT_KEYS)
            fg = T.colour(fg)
        self.font, self.text, self.fg, self.split = font, text, fg, split
        self.pad = 4 + split
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0)
        self.running = False
        _register_widget(self, self._restyle)
        self.set_text(text, fg)

    def _restyle(self):
        if not self.winfo_exists():
            T.off_change(self._restyle)
            return
        if self._bg_key:
            self.configure(bg=T[self._bg_key])
        if self._fg_key:
            self.fg = T[self._fg_key]
        if not T.glitch:
            self.running = False
        self.draw()

    def set_text(self, text: str, fg: Optional[str] = None):
        self.text = text
        if fg is not None:
            self._fg_key = T.key_for(fg, prefer=_TEXT_KEYS)
            fg = T.colour(fg)
            self.fg = fg
        self.w = self.font.measure(text) + 2 * self.pad + 6
        self.h = self.font.metrics("linespace") + 6
        self.configure(width=self.w, height=self.h)
        self.draw()

    def draw(self, jitter: float = 0.0, bars=(), dy: int = 0):
        self.delete("all")
        fg = T[self._fg_key] if self._fg_key else self.fg
        if T.glitch:
            d = self.split + abs(jitter)
            for colour, sign in ((T["ch_a"], -1), (T["ch_b"], 1)):
                self.create_text(self.pad + sign * d, self.h / 2 + dy, text=self.text, anchor="w",
                                 font=self.font, fill=colour)
            self.create_text(self.pad + jitter, self.h / 2 + dy, text=self.text, anchor="w",
                             font=self.font, fill=fg)
            for y0, hh, colour, x0, x1 in bars:
                self.create_rectangle(x0, y0, x1, y0 + hh, fill=colour, stipple="gray25", width=0)
        else:
            self.create_text(self.pad, self.h / 2, text=self.text, anchor="w",
                             font=self.font, fill=fg)

    def burst(self, strong: bool = False):
        if not T.glitch:
            if self.winfo_exists():
                self.running = False
                self.draw()
            return
        if self.running or not self.winfo_exists():
            return
        self.running = True
        count = 9 if strong else 6

        def step(i=0):
            if not self.winfo_exists():
                return
            if not T.glitch:
                self.running = False
                self.draw()
                return
            if i < count:
                bars = [(random.randint(2, max(3, self.h - 6)), random.randint(2, 5),
                         random.choice([T["ch_a"], T["ch_b"]]),
                         random.randint(0, self.w // 2), random.randint(self.w // 2, self.w))
                        for _ in range(random.randint(1, 3))]
                self.draw(jitter=random.uniform(-5, 5), bars=bars, dy=random.choice([0, 0, -1, 1]))
                _later(self, 45, lambda: step(i + 1))
            else:
                self.draw()
                self.running = False

        step()


def _button_style(variant: str) -> Tuple[str, str, str, str]:
    """Return (idle bg, fg, border, hover bg) for a WolkButton variant in the current palette."""
    if variant == "primary":
        return (T["accent"], T["on_accent"], T["accent"], T["accent_hov"])
    if variant == "ghost":
        return (T["panel2"], T["text"], T["line2"], T["hover"])
    if variant == "danger":
        if T.high_contrast:
            return (T["panel"], T["pink"], T["pink"], T["hover"])
        if T.theme == "light":
            return (mix(T["panel"], T["pink"], 0.06), T["pink"],
                    mix(T["panel"], T["pink"], 0.45), mix(T["panel"], T["pink"], 0.14))
        return (mix(T["panel"], T["pink"], 0.06), T["pink"],
                mix(T["panel"], T["pink"], 0.24), mix(T["panel"], T["pink"], 0.14))
    raise KeyError(variant)


class _ButtonStyles:
    """Live mapping for WolkButton.STYLES[variant]."""

    def __getitem__(self, variant: str) -> Tuple[str, str, str, str]:
        return _button_style(variant)

    def keys(self):
        return ("primary", "ghost", "danger")


class WolkButton(tk.Frame):
    """Sharp button; on hover and focus its edges split into the magenta/cyan channels."""

    STYLES = _ButtonStyles()

    def __init__(self, parent: tk.Misc, text: str, command: Callable[[], None], font,
                 variant: str = "ghost", padx: int = 14, pady: int = 6):
        self._pbg_key = _parent_bg_key(parent)
        self._fixed_pbg = parent.cget("bg")
        self.pbg = self._resolve_pbg()
        super().__init__(parent, bg=self.pbg)
        self.command, self.enabled, self.variant = command, True, variant
        self._hovered = False
        self.bg_idle, self.fg_idle, self.border_idle, self.bg_hover = _button_style(variant)
        self.lbar = tk.Frame(self, bg=self.pbg, width=3)
        self.rbar = tk.Frame(self, bg=self.pbg, width=3)
        self.lbar.pack(side="left", fill="y")
        self.rbar.pack(side="right", fill="y")
        self.box = tk.Frame(self, bg=self.border_idle, padx=1, pady=1)
        self.box.pack(side="left", fill="both", expand=True)
        self.label = tk.Label(self.box, text=text.upper(), bg=self.bg_idle, fg=self.fg_idle,
                              font=font, padx=padx, pady=pady, cursor="hand2", takefocus=1,
                              highlightthickness=0)
        self.label.pack(fill="both", expand=True)
        for widget in (self.label, self.box, self.lbar, self.rbar):
            widget.bind("<Enter>", self._enter)
            widget.bind("<Leave>", self._leave)
            widget.bind("<ButtonRelease-1>", self._click)
        self.label.bind("<FocusIn>", self._enter)
        self.label.bind("<FocusOut>", self._leave)
        self.label.bind("<Return>", self._click)
        self.label.bind("<space>", self._click)
        _register_widget(self, self._restyle)

    def _resolve_pbg(self) -> str:
        return T[self._pbg_key] if self._pbg_key else self._fixed_pbg

    def _apply_state(self):
        self.configure(bg=self.pbg)
        if self.enabled and self._hovered:
            self.lbar.config(bg=T["ch_a"] if T.glitch else self.pbg)
            self.rbar.config(bg=T["ch_b"] if T.glitch else self.pbg)
            self.box.config(bg=T["pink"] if self.variant == "danger" else T["accent"])
            self.label.config(bg=self.bg_hover, fg=self.fg_idle)
        else:
            self.lbar.config(bg=self.pbg)
            self.rbar.config(bg=self.pbg)
            self.box.config(bg=self.border_idle if self.enabled else T["line"])
            self.label.config(bg=self.bg_idle if self.enabled else T["panel"],
                              fg=self.fg_idle if self.enabled else T["dim"])

    def _restyle(self):
        if not self.winfo_exists():
            T.off_change(self._restyle)
            return
        self.pbg = self._resolve_pbg()
        self.bg_idle, self.fg_idle, self.border_idle, self.bg_hover = _button_style(self.variant)
        self._apply_state()

    def set_variant(self, variant: str):
        self.variant = variant
        self._restyle()

    def _enter(self, _e=None):
        if not self.enabled:
            return
        self._hovered = True
        self._apply_state()

    def _leave(self, _e=None):
        self._hovered = False
        self._apply_state()

    def _click(self, event=None):
        if event is not None and str(event.type) == 'ButtonRelease':
            # the release goes to the pressed widget even if the pointer has left it
            under = self.winfo_containing(event.x_root, event.y_root)
            if under not in (self.label, self.box, self.lbar, self.rbar):
                return
        if self.enabled and self.command:
            self.command()

    def set_text(self, text: str):
        self.label.config(text=text.upper())

    def set_enabled(self, on: bool):
        self.enabled = on
        if not on:
            self._hovered = False
        self.label.config(cursor="hand2" if on else "arrow", takefocus=1 if on else 0)
        self._apply_state()


class Segmented(tk.Frame):
    """Row of mutually exclusive mono pills (EN + FR | EN | FR)."""

    def __init__(self, parent: tk.Misc, options: List[Tuple[str, str]], value: str,
                 command: Callable[[str], None], font):
        super().__init__(parent, bg=T["line2"], padx=1, pady=1)
        self.value, self.command, self.labels = value, command, {}
        self._hovered: Optional[str] = None
        for i, (text, val) in enumerate(options):
            label = tk.Label(self, text=text, font=font, padx=10, pady=4, cursor="hand2")
            label.grid(row=0, column=i, padx=(0 if i == 0 else 1, 0))
            label.bind("<ButtonRelease-1>", lambda _e, v=val: self.set(v, fire=True))
            label.bind("<Enter>", lambda _e, v=val: self._hover(v, True))
            label.bind("<Leave>", lambda _e, v=val: self._hover(v, False))
            self.labels[val] = label
        _register_widget(self, self._restyle)
        self._paint()

    def _restyle(self):
        if not self.winfo_exists():
            T.off_change(self._restyle)
            return
        self.configure(bg=T["line2"])
        self._paint()

    def _hover(self, val: str, on: bool):
        self._hovered = val if on else (None if self._hovered == val else self._hovered)
        self._paint()

    def _paint(self):
        for val, label in self.labels.items():
            on = val == self.value
            if on:
                bg, fg = T["accent"], T["on_accent"]
            elif val == self._hovered:
                bg, fg = T["hover"], T["muted"]
            else:
                bg, fg = T["panel"], T["muted"]
            label.config(bg=bg, fg=fg)

    def set(self, val: str, fire: bool = False):
        self.value = val
        self._paint()
        if fire:
            self.command(val)


class Strip(tk.Canvas):
    """A 2px mint-to-pink line: the header rule, and the popup's countdown."""

    def __init__(self, parent: tk.Misc, height: int = 2):
        super().__init__(parent, height=height, bg=T["bg"], highlightthickness=0, bd=0)
        self.fraction, self.shift = 1.0, 0
        self.bind("<Configure>", lambda _e: self.draw())
        _register_widget(self, self._restyle)

    def _restyle(self):
        if not self.winfo_exists():
            T.off_change(self._restyle)
            return
        self.configure(bg=T["bg"])
        if not T.glitch:
            self.shift = 0
        self.draw()

    def draw(self, fraction: Optional[float] = None, shift: Optional[int] = None):
        if fraction is not None:
            self.fraction = fraction
        if shift is not None:
            self.shift = shift if T.glitch else 0
        self.delete("all")
        width = max(1, self.winfo_width())
        end = int(width * max(0.0, min(1.0, self.fraction)))
        height = int(self.cget("height"))
        effective_shift = self.shift if T.glitch else 0
        for x in range(0, end, 4):
            colour = mix(T["accent"], T["pink"], ((x + effective_shift) % width) / width)
            self.create_rectangle(x, 0, min(end, x + 4), height, fill=colour, width=0)

    def burst(self, strong: bool = False):
        if not T.glitch:
            if self.winfo_exists():
                self.draw(shift=0)
            return
        self.draw(shift=random.randint(0, 400))
        _later(self, 160, lambda: self.draw(shift=0) if self.winfo_exists() else None)


class GlitchPanel(tk.Frame):
    """A flat panel with a 1px edge that tears into the two channels on events."""

    def __init__(self, parent: tk.Misc, bg: str):
        self._pbg_key = _parent_bg_key(parent)
        self._fixed_pbg = parent.cget("bg")
        self._inner_bg_key = _bg_key_for(parent, bg)
        bg = T.colour(bg)
        self._fixed_inner_bg = bg
        self.pbg = self._resolve_pbg()
        super().__init__(parent, bg=self.pbg)
        self.lbar = tk.Frame(self, bg=self.pbg, width=2)
        self.rbar = tk.Frame(self, bg=self.pbg, width=2)
        self.lbar.pack(side="left", fill="y")
        self.rbar.pack(side="right", fill="y")
        self.edge = tk.Frame(self, bg=T["line"], padx=1, pady=1)
        self.edge.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.edge, bg=bg)
        self.inner.pack(fill="both", expand=True)
        self.running = False
        self.slipped = False
        _register_widget(self, self._restyle)

    def _resolve_pbg(self) -> str:
        return T[self._pbg_key] if self._pbg_key else self._fixed_pbg

    def _restyle(self):
        if not self.winfo_exists():
            T.off_change(self._restyle)
            return
        self.pbg = self._resolve_pbg()
        self.configure(bg=self.pbg)
        if self._inner_bg_key:
            self.inner.configure(bg=T[self._inner_bg_key])
        if not self.running or not T.glitch:
            self.running = False
            self._rest()

    def set_slip(self, on: bool):
        """Trouble: the edges stay out of register (magenta left, cyan right) until it's fixed.
        A calm panel has none."""
        self.slipped = on
        if not self.running:
            self._rest()

    def _rest(self):
        slip = self.slipped and T.glitch
        self.lbar.config(bg=T["ch_a"] if slip else self.pbg)
        self.rbar.config(bg=T["ch_b"] if slip else self.pbg)
        self.edge.config(bg=T["pink"] if self.slipped else T["line"])

    def burst(self, strong: bool = False):
        if not T.glitch:
            if self.winfo_exists():
                self.running = False
                self._rest()
            return
        if self.running or not self.winfo_exists():
            return
        self.running = True
        count = 8 if strong else 5

        def step(i=0):
            if not self.winfo_exists():
                return
            if not T.glitch:
                self.running = False
                self._rest()
                return
            if i < count:
                self.lbar.config(bg=random.choice([T["ch_a"], self.pbg, T["ch_a"]]))
                self.rbar.config(bg=random.choice([T["ch_b"], self.pbg, T["ch_b"]]))
                self.edge.config(bg=random.choice([T["ch_a"], T["ch_b"], T["line2"]]))
                _later(self, 45, lambda: step(i + 1))
            else:
                self.running = False
                self._rest()

        step()


class Toggle(tk.Label):
    """An on/off chip: [■ MIC] lit in the accent when on."""

    def __init__(self, parent: tk.Misc, text: str, value: bool,
                 command: Callable[[bool], None], font):
        super().__init__(parent, font=font, padx=8, pady=3, cursor="hand2",
                         highlightthickness=1, takefocus=1)
        self.text, self.value, self.command = text, value, command
        self._hovered = False
        self.bind("<ButtonRelease-1>", lambda _e: self.set(not self.value, fire=True))
        self.bind("<Return>", lambda _e: self.set(not self.value, fire=True))
        self.bind("<space>", lambda _e: self.set(not self.value, fire=True))
        self.bind("<Enter>", lambda _e: self._paint(hover=True))
        self.bind("<Leave>", lambda _e: self._paint(hover=False))
        _register_widget(self, self._restyle)
        self._paint()

    def _restyle(self):
        if not self.winfo_exists():
            T.off_change(self._restyle)
            return
        self._paint()

    def _paint(self, hover: Optional[bool] = None):
        if hover is not None:
            self._hovered = hover
        on = self.value
        self.config(text=("■ " if on else "□ ") + self.text.upper(),
                    bg=T["hover"] if self._hovered else T["panel"],
                    fg=T["accent"] if on else T["muted"],
                    highlightbackground=T["line2"] if on else T["line"],
                    highlightcolor=T["accent"])

    def set(self, value: bool, fire: bool = False):
        self.value = value
        self._paint()
        if fire:
            self.command(value)


class IconButton(tk.Canvas):
    """A square button with a drawn icon (fonts can't be trusted to have the glyphs). On hover
    and focus the icon splits into the two channels, like the house buttons' edges."""

    def __init__(self, parent: tk.Misc, icon: str, command: Callable[[], None], size: int,
                 tip: str = "", accent: bool = False):
        self._pbg_key = _parent_bg_key(parent)
        self._fixed_pbg = parent.cget("bg")
        self.pbg = self._resolve_pbg()
        super().__init__(parent, width=size, height=size, bg=self.pbg, highlightthickness=0,
                         bd=0, cursor="hand2", takefocus=1)
        self.icon, self.command, self.size, self.accent = icon, command, size, accent
        self.tip, self.enabled, self.hover = tip, True, False
        for seq, fn in (("<Enter>", self._enter), ("<Leave>", self._leave),
                        ("<FocusIn>", self._enter), ("<FocusOut>", self._leave),
                        ("<ButtonRelease-1>", self._click), ("<Return>", self._click),
                        ("<space>", self._click)):
            self.bind(seq, fn)
        _register_widget(self, self._restyle)
        self.draw()

    def _resolve_pbg(self) -> str:
        return T[self._pbg_key] if self._pbg_key else self._fixed_pbg

    def _restyle(self):
        if not self.winfo_exists():
            T.off_change(self._restyle)
            return
        self.pbg = self._resolve_pbg()
        self.configure(bg=self.pbg)
        self.draw()

    def set_icon(self, icon: str):
        if icon != self.icon:
            self.icon = icon
            self.draw()

    def set_enabled(self, on: bool):
        self.enabled = on
        self.configure(cursor="hand2" if on else "arrow", takefocus=1 if on else 0)
        self.draw()

    def _enter(self, _e=None):
        self.hover = self.enabled
        self.draw()

    def _leave(self, _e=None):
        self.hover = False
        self.draw()

    def _click(self, event=None):
        if event is not None and str(event.type) == 'ButtonRelease':
            if self.winfo_containing(event.x_root, event.y_root) is not self:
                return
        if self.enabled and self.command:
            self.command()
        return "break"

    def draw(self):
        self.delete("all")
        s = self.size
        if self.accent and self.enabled:
            self.create_rectangle(0, 0, s - 1, s - 1, fill=T["accent_hov"] if self.hover
                                  else T["accent"], outline="")
            main = T["on_accent"]
        else:
            self.create_rectangle(0, 0, s - 1, s - 1, fill=T["hover"] if self.hover else self.pbg,
                                  outline=T["line2"] if self.hover else "")
            main = T["text"] if self.enabled else T["dim"]
        if self.hover and T.glitch:
            self._shape(-2, T["ch_a"])
            self._shape(2, T["ch_b"])
        self._shape(0, main)

    def _shape(self, dx: float, colour: str):
        k = self.size / 24.0
        w = max(1.5, 1.8 * k)

        def P(*pts):
            return [v * k + (dx if i % 2 == 0 else 0) for i, v in enumerate(pts)]

        def line(*pts):
            self.create_line(*P(*pts), fill=colour, width=w, capstyle="projecting",
                             joinstyle="miter")

        def poly(*pts):
            self.create_polygon(*P(*pts), fill=colour, outline="")

        def rect(x0, y0, x1, y1, fill=True):
            if fill:
                self.create_rectangle(*P(x0, y0, x1, y1), fill=colour, outline="")
            else:
                self.create_rectangle(*P(x0, y0, x1, y1), outline=colour, width=w)

        icon = self.icon
        if icon == "play":
            poly(8, 5, 8, 19, 19, 12)
        elif icon == "pause":
            rect(7, 5, 10.5, 19)
            rect(13.5, 5, 17, 19)
        elif icon == "prev":
            rect(5, 6, 7.5, 18)
            poly(19, 6, 19, 18, 9, 12)
        elif icon == "next":
            rect(16.5, 6, 19, 18)
            poly(5, 6, 5, 18, 15, 12)
        elif icon in ("volume", "mute"):
            poly(4, 9, 8, 9, 13, 5, 13, 19, 8, 15, 4, 15)
            if icon == "volume":
                line(16, 9, 17, 12, 16, 15)
                line(19, 6.5, 21, 12, 19, 17.5)
            else:
                line(16, 9, 21, 15)
                line(21, 9, 16, 15)
        elif icon == "fullscreen":
            for x, y, ax, ay in ((5, 5, 1, 1), (19, 5, -1, 1), (5, 19, 1, -1), (19, 19, -1, -1)):
                line(x, y + 5 * ay, x, y, x + 5 * ax, y)
        elif icon == "windowed":
            for x, y, ax, ay in ((9, 9, -1, -1), (15, 9, 1, -1), (9, 15, -1, 1), (15, 15, 1, 1)):
                line(x, y + 5 * ay, x, y, x + 5 * ax, y)
        elif icon == "back":
            line(19, 12, 6, 12)
            line(11, 7, 6, 12, 11, 17)
        elif icon == "zoom_in":
            line(5, 12, 19, 12)
            line(12, 5, 12, 19)
        elif icon == "zoom_out":
            line(5, 12, 19, 12)
        elif icon == "fit":
            rect(5, 7, 19, 17, fill=False)
            line(8, 12, 16, 12)
        elif icon == "slideshow":
            rect(4, 6, 20, 18, fill=False)
            poly(10, 9, 10, 15, 15, 12)
        elif icon == "trash":
            line(5, 7, 19, 7)
            line(10, 7, 10, 4.5, 14, 4.5, 14, 7)
            line(7, 7, 8, 19.5, 16, 19.5, 17, 7)
        elif icon == "folder":
            line(4, 18, 4, 6, 10, 6, 12, 8.5, 20, 8.5, 20, 18, 4, 18)
        elif icon == "subtitles":
            rect(4, 6, 20, 18, fill=False)
            line(7, 13.5, 11, 13.5)
            line(13, 13.5, 17, 13.5)
        elif icon == "audio":
            line(9, 17, 9, 6, 18, 4.5, 18, 15)
            rect(5.5, 15, 9, 18.5)
            rect(14.5, 13, 18, 16.5)
        elif icon == "repeat":
            line(6, 13, 6, 8, 17, 8)
            poly(16, 5, 20, 8, 16, 11)
            line(18, 11, 18, 16, 7, 16)
            poly(8, 13, 4, 16, 8, 19)
        elif icon == "shuffle":
            line(4, 7, 9, 7, 15, 17, 19, 17)
            line(4, 17, 9, 17, 15, 7, 19, 7)
            poly(18, 4, 21.5, 7, 18, 10)
            poly(18, 14, 21.5, 17, 18, 20)
        else:
            self._shape_extra(icon, dx, colour, k, w, P, line, poly, rect)

    def _shape_extra(self, icon, dx, colour, k, w, P, line, poly, rect):
        """Icons an app draws for itself: Spark apps override this (see their widgets.py)."""
        pass


class Seek(tk.Canvas):
    """The seek and volume bar: a 1px track, the played part in the accent, a square knob.
    Click or drag anywhere on it; on_drag fires while moving, on_set on release."""

    def __init__(self, parent: tk.Misc, height: int, on_set: Callable[[float], None],
                 on_drag: Optional[Callable[[float], None]] = None, width: int = 100):
        self._pbg_key = _parent_bg_key(parent)
        self._fixed_pbg = parent.cget("bg")
        self.pbg = self._resolve_pbg()
        super().__init__(parent, height=height, width=width, bg=self.pbg, highlightthickness=0,
                         bd=0, cursor="hand2", takefocus=0)
        self.on_set, self.on_drag = on_set, on_drag
        self.value, self.dragging, self.hover, self.enabled = 0.0, False, False, True
        self.bind("<Configure>", lambda _e: self.draw())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._move)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Enter>", lambda _e: self._hover(True))
        self.bind("<Leave>", lambda _e: self._hover(False))
        _register_widget(self, self._restyle)

    def _resolve_pbg(self) -> str:
        return T[self._pbg_key] if self._pbg_key else self._fixed_pbg

    def _restyle(self):
        if not self.winfo_exists():
            T.off_change(self._restyle)
            return
        self.pbg = self._resolve_pbg()
        self.configure(bg=self.pbg)
        self.draw()

    def _hover(self, on: bool):
        self.hover = on
        self.draw()

    def _fraction(self, x: int) -> float:
        pad = int(self.cget("height")) // 2
        width = max(1, self.winfo_width() - 2 * pad)
        return max(0.0, min(1.0, (x - pad) / width))

    def _press(self, event):
        if not self.enabled:
            return
        self.dragging = True
        self._move(event)

    def _move(self, event):
        if not self.dragging:
            return
        self.value = self._fraction(event.x)
        self.draw()
        if self.on_drag:
            self.on_drag(self.value)

    def _release(self, event):
        if not self.dragging:
            return
        self.dragging = False
        self.value = self._fraction(event.x)
        self.draw()
        self.on_set(self.value)

    def set(self, value: float):
        if not self.dragging:
            self.value = max(0.0, min(1.0, value))
            self.draw()

    def set_enabled(self, on: bool):
        self.enabled = on
        self.configure(cursor="hand2" if on else "arrow")
        self.draw()

    def draw(self):
        self.delete("all")
        h = int(self.cget("height"))
        w = self.winfo_width()
        pad = h // 2
        mid = h // 2
        track = 4 if (self.hover or self.dragging) else 2
        x_end = pad + (w - 2 * pad) * self.value
        self.create_rectangle(pad, mid - track // 2, w - pad, mid + (track + 1) // 2,
                              fill=T["line2"], outline="")
        if not self.enabled:
            return
        self.create_rectangle(pad, mid - track // 2, x_end, mid + (track + 1) // 2,
                              fill=T["accent"], outline="")
        knob = max(3, h // 4)
        if (self.hover or self.dragging) and T.glitch:
            self.create_rectangle(x_end - knob - 2, mid - knob, x_end + knob - 2, mid + knob,
                                  fill=T["ch_a"], outline="")
            self.create_rectangle(x_end - knob + 2, mid - knob, x_end + knob + 2, mid + knob,
                                  fill=T["ch_b"], outline="")
        self.create_rectangle(x_end - knob, mid - knob, x_end + knob, mid + knob,
                              fill=T["text"], outline="")
