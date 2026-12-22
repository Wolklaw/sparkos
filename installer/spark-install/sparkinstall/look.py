"""The installer's look: the theme and glitch switches, written where the live session reads them,
and the window CSS built from the shared palette. No GTK here: the CSS builder is pure, and
app.py hands it to a11y.Live.

The choice is saved twice: in the live user's ~/.config/spark/appearance.json (a11y.Live reloads it,
so the window restyles at once) and in /run/spark-install/appearance.json, which the backend writes
when the window calls set_look and Task 7's %post hand-off copies into the installed system. Only
`theme` and `glitch` are written; the other keys (text size, high contrast, motion) stay as they were.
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


def _check(theme, glitch) -> None:
    if theme not in THEMES:
        raise ValueError(f"unknown theme {theme!r}")
    if not isinstance(glitch, bool):
        raise ValueError("glitch must be true or false")


def set_choice(theme: str, glitch: bool, client, environ=None, done=None) -> None:
    """Asks the backend to write the run copy (set_look). Only when it has, the live user file
    is written too, so a refused look leaves both files as they were. done(ok, message) once."""
    _check(theme, glitch)
    done = done or (lambda ok, message: None)

    def sent(ok, result):
        if not ok:
            done(False, result)
            return
        _merge(a11y.appearance_path(environ), {"theme": theme, "glitch": glitch})
        done(True, None)
    client.call("set_look", theme, glitch, done=sent)


def write_run(theme: str, glitch: bool, run_path: str = RUN_PATH) -> None:
    """Backend (root) side of set_look: the run copy that Task 7's %post hands to the system.
    Mode 0644; the path is the backend's own, never the client's."""
    _check(theme, glitch)
    _merge(run_path, {"theme": theme, "glitch": glitch}, mode=0o644)


def _merge(path: str, values: dict, mode: int = 0o600) -> None:
    """Writes `values` into the JSON object at `path`, keeping the keys it has, atomically.
    A file that exists but can't be read is an error, not an empty file: nothing is overwritten.
    A file that is not JSON holds nothing to keep, so it is replaced."""
    data = {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        pass
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.update(values)
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".appearance-", suffix=".tmp")
    try:
        os.fchmod(fd, mode)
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
