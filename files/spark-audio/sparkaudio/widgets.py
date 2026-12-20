"""The Wolklaw look for Tk: BotWatch's app palette, mono type, sharp corners, and one recurring
fault, the magenta and cyan channels slipping out of register.

Most of it is shared: files/spark-common/shared_widgets.py (vendor.sh copies it in as
shared_widgets.py). What is here is only what this app has of its own."""

import random
from typing import Any, Callable, List, Optional, Tuple
import tkinter as tk
import tkinter.font as tkfont
from .shared_widgets import (  # noqa: F401
    T, MONO_FAMILIES, pick_mono, mix, Glitch, GlitchText, WolkButton, Segmented, Strip,
    GlitchPanel, Toggle, MarkBase, bg_key, follow, style,
)


def Frame(parent: tk.Misc, key: str = 'bg', **kw) -> tk.Frame:
    """A frame whose background is the palette key `key`; it follows the theme."""
    return style(tk.Frame(parent, **kw), bg=key)



