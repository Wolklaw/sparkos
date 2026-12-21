"""The installer's look: the theme and glitch switches, written where the live session reads them,
and the window CSS built from the shared palette. No GTK here: the CSS builder is pure, and
app.py hands it to a11y.Live.

The choice is saved twice: in the live user's ~/.config/spark/appearance.json (a11y.Live reloads it,
so the window restyles at once) and in /run/spark-install/appearance.json, which Task 7's %post
hand-off copies into the installed system. Only `theme` and `glitch` are written; the other keys
(text size, high contrast, motion) stay as they were.
"""

import json
import os
import tempfile

try:
    from . import a11y
except ImportError:
    import a11y

RUN_PATH = "/run/spark-install/appearance.json"
THEMES = ("dark", "light")


def choice(environ=None) -> tuple:
    """(theme, glitch) as the installer shows them now."""
    settings = a11y.load(environ)
    return settings.theme, settings.glitch


def set_choice(theme: str, glitch: bool, environ=None, run_path: str = RUN_PATH) -> None:
    if theme not in THEMES:
        raise ValueError(f"unknown theme {theme!r}")
    if not isinstance(glitch, bool):
        raise ValueError("glitch must be true or false")
    for path in (a11y.appearance_path(environ), run_path):
        _merge(path, {"theme": theme, "glitch": glitch})


def _merge(path: str, values: dict) -> None:
    """Writes `values` into the JSON object at `path`, keeping the keys it has, atomically."""
    data = {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.update(values)
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".appearance-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def css(settings=None) -> str:
    """The window's CSS: the BotWatch palette, mono type, 3px corners, uppercase micro-labels.
    The channel slip (magenta and cyan) is the only decoration, and only when glitch is on."""
    settings = settings or a11y.Settings()
    c = a11y.palette(settings)
    on = c["CH_A"] != "transparent"
    slip_text = f"text-shadow: 1px 0 0 {c['CH_A']}, -1px 0 0 {c['CH_B']};" if on else ""
    slip_focus = f"box-shadow: 2px 0 0 {c['CH_A']}, -2px 0 0 {c['CH_B']};" if on else ""
    text = f"""
window.spark-install {{
  background: {c['BG']}; color: {c['TEXT']}; font-family: monospace;
}}
.spark-install label.micro {{
  font-size: 8pt; font-weight: 700; letter-spacing: 1px; color: {c['MUTED']};
  text-transform: uppercase;
}}
.spark-install label.heading {{
  font-size: 14pt; font-weight: 700; letter-spacing: 2px; color: {c['ACCENT']};
  {slip_text}
}}
.spark-install label.body {{ font-size: 10pt; color: {c['TEXT']}; }}
.spark-install label.dim {{ font-size: 9pt; color: {c['DIM']}; }}
.spark-install label.warn {{ font-size: 10pt; color: {c['PINK']}; }}
.spark-install button {{
  background: {c['PANEL']}; color: {c['TEXT']}; border: 1px solid {c['LINE2']};
  border-radius: 3px; min-height: 30px; padding: 4px 14px; box-shadow: none;
}}
.spark-install button:hover {{ background: {c['HOVER']}; }}
.spark-install button:focus {{ border-color: {c['ACCENT']}; {slip_focus} }}
.spark-install button.suggested {{
  background: {c['ACCENT']}; color: {c['ON_ACCENT']}; border-color: {c['ACCENT']};
}}
.spark-install button.suggested:hover {{ background: {c['ACCENT_HOV']}; }}
.spark-install button:disabled {{ color: {c['DIM']}; border-color: {c['LINE']}; }}
.spark-install entry {{
  background: {c['PANEL']}; color: {c['TEXT']}; border: 1px solid {c['LINE2']};
  border-radius: 3px; box-shadow: none;
}}
.spark-install entry:focus {{ border-color: {c['ACCENT']}; {slip_focus} }}
.spark-install .panel {{
  background: {c['PANEL']}; border: 1px solid {c['LINE']}; border-radius: 3px; padding: 12px;
}}
"""
    return a11y.scale_css(text, settings.scale)
