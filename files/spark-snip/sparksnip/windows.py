"""The result window, the recording bar, and the frame drawn around a recording."""

import os
from datetime import datetime
from typing import TYPE_CHECKING, Callable, List, Optional, Tuple

import tkinter as tk
from PIL import Image, ImageTk

from . import APP_NAME
from .core import (CONF_WARN, Box, Monitor, OCRResult, clock, human_size, keep_latest,
                   language_label, log, open_folder, screenshots_dir, short_path)
from .lang import local_units
from .text import t
from .widgets import T, GlitchPanel, GlitchText, Mark, Strip, WolkButton, follow, style

if TYPE_CHECKING:
    from .app import App

POPUP_SECONDS = 12
Action = Tuple[str, Callable[[], None], str, bool]          # label, command, variant, enabled


class ResultWindow(tk.Toplevel):
    """Shows what was captured and what happened to it, with the next useful actions.

    Once something is on the clipboard it closes itself after POPUP_SECONDS. The countdown
    pauses while the pointer is over the window and stops for good once you click or type.
    """

    TICK_MS = 50

    def __init__(self, app: "App", image: Optional[Image.Image], near: Monitor,
                 on_close: Callable[[], None]):
        super().__init__(app.root)
        self.app, self.image, self.on_close = app, image, on_close
        self.withdraw()
        self.title(APP_NAME)
        style(self, bg='bg')
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _e: self.close())
        self.bind("<e>", lambda _e: self.edit())
        self.bind("<ButtonPress>", self._interacted, add="+")
        self.bind("<Key>", self._interacted, add="+")
        if app.icon is not None:
            self.iconphoto(False, app.icon)
        try:
            self.attributes('-topmost', True)
        except tk.TclError:
            pass

        px, bg = app.px, 'bg'
        self.width = px(520)
        self.copied_text = ""
        self.video_path = ""
        self.timer = "off"                  # off, running or stopped
        self.elapsed = 0.0
        self.closed = False
        self._scan: Optional[str] = None
        self._photo = None
        self._thumb_box = (0, 0, 0, 0)
        self._scan_lines: List[int] = []
        self._reading: Optional[int] = None
        self.editor = None
        self.near = near

        self.strip = Strip(self, height=px(2))
        self.strip.pack(side="bottom", fill="x")
        self.strip.draw(fraction=0)
        style(tk.Frame(self, width=self.width, height=0), bg=bg).pack()    # fixes the width

        head = style(tk.Frame(self), bg=bg)
        head.pack(fill="x", padx=px(18), pady=(px(16), px(6)))
        self.mark = Mark(head, px(34), bg)
        self.mark.pack(side="left", anchor="n", pady=(px(2), 0))
        col = style(tk.Frame(head), bg=bg)
        col.pack(side="left", fill="x", padx=(px(12), 0))
        self.dot = style(tk.Label(col, text="● " + t('pop.working'), font=app.font(7)), bg=bg, fg='gold')
        self.dot.pack(anchor="w")
        self.headline = GlitchText(col, t('pop.moment'), app.tkfont(15), bg)
        self.headline.pack(anchor="w")

        self.sub = style(tk.Label(self, text="", font=app.font(9, bold=False),
                            anchor="w", justify="left", wraplength=self.width - px(40)), bg=bg, fg='muted')
        self.sub.pack(fill="x", padx=px(18))

        self.panel = GlitchPanel(self, 'out_bg')
        self.panel.pack(fill="x", padx=px(16), pady=(px(12), px(8)))
        self.thumb = style(tk.Canvas(self.panel.inner, highlightthickness=0, bd=0), bg='out_bg')
        self.text = style(tk.Text(self.panel.inner, font=app.font(10, False), relief="flat", bd=0, wrap="word",
                            width=1, height=3, padx=px(12), pady=px(10),
                            highlightthickness=0, undo=True), bg='out_bg', fg='text', insertbackground='accent', selectbackground='accent', selectforeground='on_accent')
        follow(self.thumb, self._paint_thumb)
        self.text.bind("<KeyRelease>", self._on_edit)

        self.meta = style(tk.Label(self, text="", font=app.font(7), anchor="w"), bg=bg, fg='dim')
        self.meta.pack(fill="x", padx=px(18))
        self.row = style(tk.Frame(self), bg=bg)
        self.row.pack(fill="x", padx=px(15), pady=(px(12), px(6)))
        self.status = style(tk.Label(self, text="", font=app.font(7), anchor="w",
                               justify="left", wraplength=self.width - px(40)), bg=bg, fg='muted')
        self.status.pack(fill="x", padx=px(18), pady=(px(4), px(14)))

        if image is not None:
            self._show_thumb()
        else:
            self.panel.pack_forget()
        self.set_actions([])
        app.glitch.add(self.mark, self.headline)
        self._place(near)
        self.deiconify()
        self.lift()
        self.app.root.after(10, lambda: self.closed or self.focus_force())
        self.app.root.after(self.TICK_MS, self._tick)

    # layout
    def _place(self, near: Monitor):
        self.update_idletasks()
        height = self.winfo_reqheight()
        left = near.x + max(0, (near.w - self.width) // 2)
        top = near.y + max(0, int(near.h * 0.42) - height // 2)
        self.geometry(f"+{left}+{top}")

    def set_actions(self, actions: List[Action]):
        for child in self.row.winfo_children():
            child.destroy()
        small, px = self.app.font(8), self.app.px
        for label, command, variant, enabled in actions:
            button = WolkButton(self.row, label, command, small, variant=variant, padx=px(10))
            button.pack(side="left")
            button.set_enabled(enabled)
        done = WolkButton(self.row, "Done", self.close, small, variant="primary", padx=px(14))
        done.pack(side="right")

    def _show_thumb(self, scanning: bool = False):
        px = self.app.px
        self.text.pack_forget()
        self.thumb.pack(fill="x")
        avail_w = self.width - px(36)
        img = self.image
        ratio = min(avail_w / img.width, px(170) / img.height, 2.0)
        tw, th = max(1, int(img.width * ratio)), max(1, int(img.height * ratio))
        self._photo = ImageTk.PhotoImage(img.resize((tw, th), Image.Resampling.LANCZOS),
                                         master=self)
        height = max(th + px(20), px(56))
        self.thumb.configure(width=avail_w, height=height)
        self._stop_scan()                  # its lines go with the canvas items
        self.thumb.delete("all")
        self._scan_lines, self._reading = [], None
        self.thumb.create_image(avail_w // 2, height // 2, image=self._photo)
        self._thumb_box = ((avail_w - tw) // 2, (height - th) // 2,
                           (avail_w + tw) // 2, (height + th) // 2)
        if not scanning:
            return
        if self.app.glitch.enabled and T.glitch:
            x0, _, x1, _ = self._thumb_box
            self._scan_lines = [self.thumb.create_line(x0, 0, x1, 0, width=w)
                                for w in (1, 1, 2)]
            self._paint_thumb()
            self._scan_step(self._thumb_box[1], 1)
        else:
            self._reading = self.thumb.create_text(avail_w // 2, height // 2,
                                                   text=t('pop.reading'), font=self.app.font(9))
            self._paint_thumb()

    def _paint_thumb(self):
        """The scan line with its two ghosts (none with glitch off) or the reading note, in
        the current palette. The picture on the canvas is content."""
        a, b, main = self._scan_lines or (None, None, None)
        slip = T.glitch
        for item, colour in ((a, T["ch_a"]), (b, T["ch_b"])):
            if item is not None:
                self.thumb.itemconfigure(item, fill=colour if slip else T["accent"],
                                         state="normal" if slip else "hidden")
        if main is not None:
            self.thumb.itemconfigure(main, fill=T["accent"])
        if self._reading is not None:
            self.thumb.itemconfigure(self._reading, fill=T["accent"])

    def _scan_step(self, y: float, direction: int):
        if self.closed or not self.winfo_exists() or not self._scan_lines:
            return
        x0, top, x1, bottom = self._thumb_box
        y += direction * max(2, (bottom - top) / 40)
        if y >= bottom or y <= top:
            direction = -direction
            y = max(top, min(bottom, y))
        a, b, main = self._scan_lines
        self.thumb.coords(a, x0, y - 3, x1, y - 3)
        self.thumb.coords(b, x0, y + 3, x1, y + 3)
        self.thumb.coords(main, x0, y, x1, y)
        self._scan = self.app.root.after(24, lambda: self._scan_step(y, direction))

    def _stop_scan(self):
        if self._scan is not None:
            try:
                self.app.root.after_cancel(self._scan)
            except (tk.TclError, ValueError):
                pass
            self._scan = None

    def _state(self, dot: str, colour: str, headline: str, sub: str):
        self.dot.config(text=f"● {dot}")
        style(self.dot, fg=colour)
        self.headline.set_text(headline)
        self.sub.config(text=sub)

    def say(self, message: str, colour: str = 'muted'):
        self.status.config(text=message)
        style(self.status, fg=colour)

    def _start_countdown(self):
        self.timer, self.elapsed = "running", 0.0
        self.strip.draw(fraction=1)

    def _image_actions(self, read_text: bool) -> List[Action]:
        can = self.app.clipboard.can_copy_binary()
        actions: List[Action] = []
        if read_text:
            actions.append((t('act.read'), self.read_text, "ghost", True))
        else:
            actions.append((t('act.copy_text'), self.copy_text, "ghost", True))
        actions += [(t('act.copy_image'), self.copy_image, "ghost", can),
                    (t('act.save_image'), self.save_image, "ghost", True)]
        return actions

    # states
    def reading(self):
        self._state(t('dot.reading'), 'gold', t('head.reading'), t('sub.reading'))
        if self.image is not None:
            self._show_thumb(scanning=True)
        self.set_actions([])

    def show_text(self, result: OCRResult, copy_error: Optional[str]):
        self._stop_scan()
        self.thumb.pack_forget()
        self.text.delete("1.0", "end")
        self.text.insert("1.0", result.text)
        self.text.edit_reset()
        lines = result.text.count("\n") + 1
        self.text.configure(height=max(2, min(9, lines + 1)))
        self.text.pack(fill="x")
        self.set_actions(self._image_actions(read_text=False))
        words = len(result.text.split())
        sure = t('meta.sure', pct=local_units(f"{result.confidence:.0f}%"))
        count = t('meta.word') if words == 1 else t('meta.words', n=words)
        self.meta.config(text=f"{count}  ·  {sure}  ·  "
                              f"{language_label(self.app.ocr.lang).upper()}")
        if copy_error:
            self._state(t('dot.not_copied'), 'pink', t('head.not_copied'),
                        t('sub.text_refused', error=copy_error))
            self.app.glitch.now(self.headline, self.panel, strong=True)
            return
        self.copied_text = result.text
        if result.confidence < CONF_WARN:
            self._state(t('dot.check'), 'gold', t('head.check'),
                        t('sub.check', pct=local_units(f"{result.confidence:.0f}%")))
        else:
            self._state(t('dot.copied'), 'accent', t('head.text_copied'), t('sub.clipboard'))
        self.app.glitch.now(self.headline, self.panel, self.mark)
        self._start_countdown()

    def show_image(self, copy_error: Optional[str]):
        self._show_thumb()
        actions = self._image_actions(read_text=True)
        actions.insert(1, (t('act.edit'), self.edit, "ghost", True))
        self.set_actions(actions)
        self.meta.config(text=f"{self.image.width} × {self.image.height} PX  ·  PNG")
        if copy_error:
            self._state(t('dot.not_copied'), 'pink', t('head.not_copied'),
                        t('sub.image_refused', error=copy_error))
            self.app.glitch.now(self.headline, self.panel, strong=True)
            return
        self._state(t('dot.copied'), 'accent', t('head.shot_copied'), t('sub.clipboard'))
        self.app.glitch.now(self.headline, self.panel, self.mark)
        self._start_countdown()

    def show_empty(self):
        self._stop_scan()
        if self.image is not None:
            self._show_thumb()
        self.set_actions(self._image_actions(read_text=False)[1:])
        self._state(t('dot.no_text'), 'pink', t('head.no_text'), t('sub.no_text'))
        self.app.glitch.now(self.headline, self.panel, strong=True)

    def show_error(self, title: str, message: str):
        self._stop_scan()
        if self.image is not None:
            self._show_thumb()
            self.set_actions([(t('act.save_image'), self.save_image, "ghost", True)])
        else:
            self.set_actions([])
        self._state(t('dot.error'), 'pink', title, message)
        self.app.glitch.now(self.headline, self.panel, strong=True)

    def show_video(self, path: str, duration: float, size: Tuple[int, int], codec: str,
                   audio: str):
        self.video_path = path
        if self.image is not None:
            self._show_thumb()
        try:
            weight = human_size(os.path.getsize(path))
        except OSError:
            weight = "?"
        self.meta.config(text=f"{clock(duration)}  ·  {weight}  ·  {size[0]} × {size[1]}  ·  "
                              f"{codec}  ·  {audio}")
        self._state(t('dot.saved'), 'accent', t('head.video_saved'), short_path(path))
        can = self.app.clipboard.can_copy_binary()
        self.set_actions([(t('act.open_folder'), self.open_video_folder, "ghost", True),
                          (t('act.copy_file'), self.copy_video, "ghost", can)])
        self.app.glitch.now(self.headline, self.panel, self.mark)
        self._start_countdown()

    # actions
    def read_text(self):
        self.app.read_text(self.image, self)

    def copy_text(self):
        text = self.text.get("1.0", "end-1c")
        error = self.app.clipboard.copy_text(text)
        if error:
            self.say(t('say.copy_failed', error=error), 'pink')
            self.app.glitch.now(self.panel, strong=True)
            return
        self.copied_text = text
        self.say(t('say.text_copied'), 'accent')
        self.app.glitch.now(self.panel)

    def copy_image(self):
        error = self.app.clipboard.copy_image(self.image)
        if error:
            self.say(t('say.image_failed', error=error), 'pink')
            self.app.glitch.now(self.panel, strong=True)
            return
        self.copied_text = ""
        self.say(t('say.image_copied'), 'accent')
        self.app.glitch.now(self.panel)

    def edit(self):
        """Open the annotate window on this screenshot; this window hides until it is done."""
        if self.editor is not None or self.closed or self.image is None or self.app.busy:
            return
        from .editor import EditorWindow
        self.timer = "stopped"
        self.strip.draw(fraction=0)
        self.withdraw()
        try:
            self.editor = EditorWindow(self.app, self.image, self.near, self._edited,
                                       self._edit_cancelled)
        except tk.TclError:
            log.exception("could not open the annotate window")
            self.editor = None
            self.deiconify()
            self.say(t('fail.editor'), 'pink')
            return
        self.app.editor = self.editor

    def _back_from_editor(self):
        self.editor = None
        self.app.editor = None
        if not self.closed:
            self.deiconify()
            self.lift()
            self.focus_force()

    def _edit_cancelled(self):
        self._back_from_editor()

    def _edited(self, image: Image.Image, action: str):
        """The annotated picture becomes this screenshot: the clipboard, Spark Link's latest.png
        and, for Save, a file."""
        self.image = image
        error = keep_latest(image)
        if error:
            log.warning("could not keep the annotated screenshot for Spark Link: %s", error)
        self._back_from_editor()
        self.show_image(self.app.clipboard.copy_image(image))
        if action == "save":
            self.save_image()
        else:
            self.say(t('say.edit_done'), 'accent')

    def save_image(self):
        folder = screenshots_dir()
        path = os.path.join(folder, datetime.now().strftime("SparkSnip_%Y-%m-%d_%H-%M-%S.png"))
        try:
            os.makedirs(folder, exist_ok=True)
            self.image.save(path)
        except (OSError, ValueError) as exc:
            log.exception("could not save the image")
            self.say(t('say.save_failed', error=exc), 'pink')
            self.app.glitch.now(self.panel, strong=True)
            return
        log.info("saved %s", path)
        self.say(t('say.saved_to', path=short_path(path)), 'accent')
        self.app.glitch.now(self.panel)

    def open_video_folder(self):
        error = open_folder(os.path.dirname(self.video_path))
        if error:
            self.say(t('say.folder_failed', error=error), 'pink')
        else:
            self.say(t('say.folder_opened'), 'accent')

    def copy_video(self):
        error = self.app.clipboard.copy_file(self.video_path)
        if error:
            self.say(t('say.copy_failed', error=error), 'pink')
            self.app.glitch.now(self.panel, strong=True)
            return
        self.say(t('say.file_copied'), 'accent')
        self.app.glitch.now(self.panel)

    def _on_edit(self, _event=None):
        if self.copied_text and self.text.get("1.0", "end-1c") != self.copied_text:
            self.say(t('say.edited'), 'gold')

    # countdown
    def _interacted(self, _event=None):
        if self.timer == "running":
            self.timer = "stopped"
            self.strip.draw(fraction=0)

    def _pointer_inside(self) -> bool:
        x, y = self.winfo_pointerxy()
        return (self.winfo_rootx() <= x < self.winfo_rootx() + self.winfo_width()
                and self.winfo_rooty() <= y < self.winfo_rooty() + self.winfo_height())

    def _tick(self):
        try:
            if self.closed or not self.winfo_exists():
                return
            if self.timer == "running":
                if not self._pointer_inside():
                    self.elapsed += self.TICK_MS / 1000
                if self.elapsed >= POPUP_SECONDS:
                    self.close()
                    return
                self.strip.draw(fraction=1 - self.elapsed / POPUP_SECONDS)
            self.app.root.after(self.TICK_MS, self._tick)
        except tk.TclError:
            pass

    def close(self):
        if self.closed:
            return
        self.closed = True
        self._stop_scan()
        if self.editor is not None:                 # replaced by a newer screenshot, say
            editor, self.editor, self.app.editor = self.editor, None, None
            editor._close()
        try:
            self.destroy()
        except tk.TclError:
            pass
        self.on_close()


class RecordFrame:
    """Four thin windows drawn just outside the recorded area, so they stay out of the video."""

    THICK = 2

    def __init__(self, root: tk.Misc, region: Box, monitor: Optional[Monitor] = None):
        x0, y0, x1, y1 = region
        t = self.THICK
        self.windows = []
        mx0 = monitor.x if monitor else -10**9
        my0 = monitor.y if monitor else -10**9
        mx1 = (monitor.x + monitor.w) if monitor else 10**9
        my1 = (monitor.y + monitor.h) if monitor else 10**9
        for x, y, w, h, key in ((x0 - t, y0 - t, x1 - x0 + 2 * t, t, "ch_a"),
                                (x0 - t, y1, x1 - x0 + 2 * t, t, "ch_b"),
                                (x0 - t, y0, t, y1 - y0, "ch_a"),
                                (x1, y0, t, y1 - y0, "ch_b")):
            cx0, cy0 = max(mx0, x), max(my0, y)
            cx1, cy1 = min(mx1, x + w), min(my1, y + h)
            if cx1 <= cx0 or cy1 <= cy0:
                continue
            win = tk.Toplevel(root)
            win.overrideredirect(True)
            # the two channels with glitch on, the accent alone with it off
            follow(win, lambda win=win, key=key: win.configure(
                bg=T[key] if T.glitch else T["accent"]))
            win.geometry(f"{cx1 - cx0}x{cy1 - cy0}+{cx0}+{cy0}")
            try:
                win.attributes('-topmost', True)
            except tk.TclError:
                pass
            self.windows.append(win)

    def close(self):
        for win in self.windows:
            try:
                win.destroy()
            except tk.TclError:
                pass


class RecordBar(tk.Toplevel):
    """● REC 00:12 · SOUND · MIC OFF [STOP], placed just outside the recorded area."""

    def __init__(self, app: "App", region: Box, monitor: Monitor, audio: str,
                 on_stop: Callable[[], None]):
        super().__init__(app.root)
        self.app = app
        self.withdraw()
        self.overrideredirect(True)
        style(self, bg='line2')
        try:
            self.attributes('-topmost', True)
        except tk.TclError:
            pass
        px, bg = app.px, 'panel'
        body = style(tk.Frame(self, padx=px(10), pady=px(6)), bg=bg)
        body.pack(fill="both", expand=True, padx=1, pady=1)
        self.dot = style(tk.Label(body, text="● " + t('bar.waiting'), font=app.font(9)), bg=bg, fg='gold')
        self.dot.pack(side="left")
        self.clock = style(tk.Label(body, text="", font=app.font(9)), bg=bg, fg='text')
        self.clock.pack(side="left", padx=(px(10), 0))
        self.info = style(tk.Label(body, text=audio, font=app.font(7)), bg=bg, fg='dim')
        self.info.pack(side="left", padx=(px(12), px(12)))
        self.button = WolkButton(body, t('bar.cancel'), on_stop, app.font(8), variant="danger",
                                 padx=px(10), pady=px(3))
        self.button.pack(side="left")
        self._blink = True
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        x0, y0, x1, y1 = region
        gap = px(10)
        x = max(monitor.x + gap, min(x1 - w, monitor.x + monitor.w - w - gap))
        if y0 - h - gap >= monitor.y:
            y = y0 - h - gap                       # above the area
        elif y1 + h + gap <= monitor.y + monitor.h:
            y = y1 + gap                           # below it
        else:
            y = monitor.y + gap                    # full screen: top right, and in the video
        self.geometry(f"+{x}+{y}")
        self.deiconify()

    def waiting(self):
        self.dot.config(text="● " + t('bar.choose'))
        style(self.dot, fg='gold')

    def recording(self, seconds: float):
        if self.button.label.cget("text") != t('bar.stop').upper():
            self.button.set_text(t('bar.stop'))
        self._blink = not self._blink if self.app.glitch.enabled else True
        self.dot.config(text="● " + t('bar.rec'))
        style(self.dot, fg='pink' if self._blink else 'dim')
        self.clock.config(text=clock(seconds))

    def finishing(self):
        self.dot.config(text="● " + t('bar.saving'))
        style(self.dot, fg='gold')
        self.button.set_enabled(False)

    def close(self):
        try:
            self.destroy()
        except tk.TclError:
            pass
