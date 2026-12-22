"""Test helper for verifying live theme/glitch switching in Tk apps (not vendored)."""

import os
import sys
from typing import List, Set
import tkinter as tk

try:
    from . import palettes, shared_widgets
except ImportError:
    import palettes
    import shared_widgets

# Legacy dark hexes from before palettes.py unification, flagged if left hard-coded.
_LEGACY_COLOURS = {'#1f6a66', '#6f9f98', '#3b6460', '#1a0a12', '#4b1c34', '#2a0f1c'}

_WIDGET_COLOUR_OPTS = (
    'bg', 'fg', 'insertbackground', 'selectbackground', 'selectforeground',
    'activebackground', 'activeforeground', 'disabledforeground',
    'highlightbackground', 'highlightcolor', 'troughcolor',
    'readonlybackground', 'selectcolor',
)

_CANVAS_ITEM_OPTS = (
    'fill', 'outline', 'activefill', 'activeoutline', 'disabledfill', 'disabledoutline',
)


def _all_palette_colours() -> Set[str]:
    vals: Set[str] = set()
    for p in (palettes.DARK, palettes.LIGHT, palettes.DARK_HC, palettes.LIGHT_HC):
        for v in p.values():
            if isinstance(v, str) and v.startswith('#'):
                vals.add(v.lower())
    return vals


def _stale_set(theme: str, glitch: bool, high_contrast: bool = False) -> Set[str]:
    """Colours that belong to some other palette (or channel-slip when glitch is off)."""
    current = palettes.pick(theme, high_contrast, glitch)
    allowed = {v.lower() for v in current.values() if isinstance(v, str) and v.startswith('#')}
    stale = (_all_palette_colours() | _LEGACY_COLOURS) - allowed
    if not glitch or high_contrast:
        stale.add(palettes.DARK['CH_A'].lower())
        stale.add(palettes.DARK['CH_B'].lower())
    return stale


def _is_default(conf, val: str) -> bool:
    """True when the option still holds Tk's own default (configure()[3]); it was never styled."""
    try:
        return str(conf[3]).lower() == val
    except (IndexError, TypeError):
        return False


def switch(root: tk.Misc, theme: str, glitch: bool, high_contrast: bool = False) -> None:
    """Switch the live palette (including any vendored shared_widgets in sys.modules) and update."""
    for mod in list(sys.modules.values()):
        t_obj = getattr(mod, 'T', None)
        if t_obj is not None and hasattr(t_obj, 'set_for_test'):
            t_obj.set_for_test(theme, high_contrast, glitch)
    shared_widgets.T.set_for_test(theme, high_contrast, glitch)
    root.update()


def stale_colours(root: tk.Misc, theme: str, glitch: bool,
                  high_contrast: bool = False) -> List[str]:
    """Walk every widget and Toplevel under `root` and every canvas item, reporting
    '<widget path> <option>=<colour>' for colours from another palette (or channel slip
    when glitch is off or high contrast is on)."""
    stale = _stale_set(theme, glitch, high_contrast)
    found: List[str] = []

    def walk(widget: tk.Misc) -> None:
        try:
            if not widget.winfo_exists():
                return
        except tk.TclError:
            return
        wpath = str(widget)
        for opt in _WIDGET_COLOUR_OPTS:
            try:
                conf = widget.configure(opt)
                val = str(widget.cget(opt)).lower()
            except tk.TclError:
                continue
            if _is_default(conf, val):
                continue
            if val in stale:
                found.append(f'{wpath} {opt}={val}')
        if isinstance(widget, tk.Canvas):
            try:
                items = widget.find_all()
            except tk.TclError:
                items = ()
            for item in items:
                for opt in _CANVAS_ITEM_OPTS:
                    try:
                        conf = widget.itemconfigure(item, opt)
                        val = str(widget.itemcget(item, opt)).lower()
                    except tk.TclError:
                        continue
                    if _is_default(conf, val):
                        continue
                    if val in stale:
                        found.append(f'{wpath} item#{item} {opt}={val}')
        try:
            children = widget.winfo_children()
        except tk.TclError:
            children = ()
        for child in children:
            walk(child)

    walk(root)
    return found


def shoot(root: tk.Misc, path: str) -> None:
    """Capture a screenshot of `root` to `path` when SPARK_SHOT_DIR is set; no-op otherwise."""
    shot_dir = os.environ.get('SPARK_SHOT_DIR', '').strip()
    if not shot_dir:
        return
    from PIL import ImageGrab
    root.update()
    x = root.winfo_rootx()
    y = root.winfo_rooty()
    w = root.winfo_width()
    h = root.winfo_height()
    target = path if os.path.isabs(path) else os.path.join(shot_dir, path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(target)
