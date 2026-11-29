"""A vertical copy of a clip for TikTok, YouTube Shorts and Instagram Reels: 1080x1920 (9:16),
H.264 and AAC in MP4, at most 60 frames a second.

Two ways to frame a wide clip:
- 'crop': a 9:16 slice of the picture, moved left or right with `position` (0 = left edge,
  1 = right edge). Fills the phone screen, loses the sides.
- 'fit': the whole picture across the middle, on a blurred and darkened copy of itself that
  fills the rest. Nothing is lost; the picture is smaller.

Unlike trim, this re-encodes (the picture changes shape), so the cut is exact to the frame.
It runs GStreamer in this process; `progress` is called with 0..1 while it works."""

import os
from typing import Callable, Dict, List, Optional, Tuple

from . import clipfile, pipeline
from .core import log

OUT_W, OUT_H = 1080, 1920
MAX_FPS = 60
VIDEO_KBPS = 16000          # plenty for 1080x1920; the apps re-encode on upload anyway
AUDIO_BPS = 192000
MODES = ('crop', 'fit')
BLUR_W, BLUR_H = 108, 192   # the fill is scaled down to this, blurred, and scaled back up


class VerticalError(clipfile.ClipError):
    pass


def _even(v: float) -> int:
    return max(2, int(round(v / 2.0)) * 2)


def crop_box(width: int, height: int, position: float = 0.5) -> Tuple[int, int, int, int]:
    """(left, right, top, bottom) pixels to cut off so what is left is 9:16. A wide picture
    loses its sides (where depends on position), a tall one loses top and bottom equally."""
    position = min(1.0, max(0.0, position))
    if width * 16 > height * 9:
        keep = min(width, _even(height * 9 / 16))
        left = int(round((width - keep) * position))
        return left, width - keep - left, 0, 0
    keep = min(height, _even(width * 16 / 9))
    top = (height - keep) // 2
    return 0, 0, top, height - keep - top


def fit_height(width: int, height: int) -> int:
    """How tall the whole picture is when it is OUT_W wide (at most the full height)."""
    return min(OUT_H, _even(OUT_W * height / max(1, width)))


def free_name(folder: str, name: str) -> str:
    """'Name vertical.mp4', 'Name vertical 2.mp4', ...: never overwrites."""
    n = 1
    while True:
        suffix = ' vertical' if n == 1 else f' vertical {n}'
        path = os.path.join(folder, name + suffix + '.mp4')
        if not os.path.exists(path):
            return path
        n += 1


def encoder_tokens(element: str, fps: int) -> List[str]:
    """The H.264 encoder and its settings (two-second keyframes, no B-frames for the GPU one,
    which some apps' upload checks dislike)."""
    key = str(max(1, fps) * 2)
    if element == 'vah264enc':
        return [element, 'rate-control=vbr', f'bitrate={VIDEO_KBPS}', 'target-percentage=80',
                f'key-int-max={key}', 'b-frames=0']
    if element == 'openh264enc':
        return [element, f'bitrate={VIDEO_KBPS * 1000}', f'gop-size={key}', 'rate-control=bitrate',
                'complexity=high']
    if element == 'x264enc':
        return [element, 'speed-preset=medium', f'bitrate={VIDEO_KBPS}', f'key-int-max={key}']
    raise VerticalError(f"no settings for {element}")


def video_description(mode: str, width: int, height: int, position: float,
                      encoder: List[str], overlay: bool = False) -> str:
    """The video part of the pipeline, from raw frames (the `vin` queue) to the muxer, in
    gst-launch syntax. Kept as text so a test can read it. With overlay, a full-size picture
    (a short's caption) is laid over the result; its file is set on the `caption` element."""
    left, right, top, bottom = crop_box(width, height, position)
    crop = f'videocrop left={left} right={right} top={top} bottom={bottom}'
    out_caps = f'video/x-raw,width={OUT_W},height={OUT_H},pixel-aspect-ratio=1/1'
    head = f'queue name=vin ! videoconvert ! videorate max-rate={MAX_FPS} ! '
    # the VA encoders take NV12; openh264enc and x264enc only take I420
    pixels = 'NV12' if encoder[0].startswith('va') else 'I420'
    tail = (f' ! videoconvert ! video/x-raw,format={pixels} ! {" ".join(encoder)} '
            '! h264parse ! queue ! mux.video_0')
    if overlay:
        tail = ' ! videoconvert ! gdkpixbufoverlay name=caption' + tail
    if mode == 'crop':
        return head + f'{crop} ! videoscale add-borders=false ! {out_caps}' + tail
    if mode != 'fit':
        raise VerticalError(f"unknown mode {mode}")
    middle = fit_height(width, height)
    centre = crop_box(width, height, 0.5)
    fill = (f'videocrop left={centre[0]} right={centre[1]} top={centre[2]} bottom={centre[3]} '
            f'! videoscale add-borders=false ! video/x-raw,width={BLUR_W},height={BLUR_H},'
            'pixel-aspect-ratio=1/1 ! videoconvert ! gaussianblur sigma=3 ! videoconvert '
            '! videobalance brightness=-0.22 saturation=0.85 '
            f'! videoscale add-borders=false ! {out_caps}')
    if not pipeline.element_exists('gaussianblur'):
        fill = fill.replace('! videoconvert ! gaussianblur sigma=3 ! videoconvert ', '')
    return (head + 'tee name=split '
            f'split. ! queue ! {fill} ! comp.sink_0 '
            f'split. ! queue ! videoscale add-borders=false ! video/x-raw,width={OUT_W},'
            f'height={middle},pixel-aspect-ratio=1/1 ! comp.sink_1 '
            f'compositor name=comp background=black sink_0::zorder=0 sink_1::zorder=1 '
            f'sink_1::ypos={(OUT_H - middle) // 2} ! {out_caps}' + tail)


def audio_tokens() -> str:
    """The sound encoder and its parser in gst-launch syntax: AAC from libav or fdk-aac (the
    one this system has, the same pick as the replay service), else Opus. All take bits/s."""
    found = pipeline.pick_audio_encoder()
    element, parser = (found[0], found[1]) if found else ('avenc_aac', 'aacparse')
    return f'{element} bitrate={AUDIO_BPS} ! {parser}'


def audio_description() -> str:
    return ('audiomixer name=amix ! audioconvert ! audioresample '
            f'! audio/x-raw,rate=48000,channels=2 ! {audio_tokens()} ! queue ! mux.audio_0')


def overlay_pixbuf(path: str):
    """The caption picture as a GdkPixbuf made from its pixels (Pillow reads the PNG), so no
    gdk-pixbuf image loader is needed: those can be missing or sandboxed (glycin) and fail."""
    import gi
    gi.require_version('GdkPixbuf', '2.0')
    from gi.repository import GdkPixbuf, GLib
    from PIL import Image
    with Image.open(path) as img:
        rgba = img.convert('RGBA')
    w, h = rgba.size
    return GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(rgba.tobytes()),
                                           GdkPixbuf.Colorspace.RGB, True, 8, w, h, w * 4)


def pick_h264(forced: Optional[str] = None) -> str:
    """vah264enc on the GPU, else OpenH264, else x264. SPARK_CLIPS_ENCODER picks one (tests)."""
    forced = forced or os.environ.get('SPARK_CLIPS_ENCODER') or None
    for name in ('vah264enc', 'openh264enc', 'x264enc'):
        if forced and name != forced:
            continue
        if pipeline.element_exists(name):
            return name
    raise VerticalError("no H.264 encoder (install gstreamer1-plugins-bad or openh264)")


class _Job:
    def __init__(self, src: str, dst: str, info: Dict, mode: str, position: float, mic: bool,
                 encoder: str, overlay: Optional[str] = None):
        Gst = clipfile.Gst
        width, height = info['size']
        self.audio_wanted = min(info['audio'], 2 if mic else 1)
        tokens = encoder_tokens(encoder, MAX_FPS) + ['name=enc']
        desc = (video_description(mode, width, height, position, tokens, bool(overlay))
                + ' mp4mux name=mux faststart=true ! filesink name=out')
        if self.audio_wanted:
            desc += ' ' + audio_description()
        log.info("vertical: %s", desc)
        try:
            self.pipe = Gst.parse_launch(desc)
        except Exception as exc:                   # noqa: BLE001 - GLib.Error
            raise VerticalError(f"the pipeline could not be built: {exc}") from exc
        self.pipe.get_by_name('out').set_property('location', dst)
        if overlay:
            caption = self.pipe.get_by_name('caption')
            try:
                caption.set_property('pixbuf', overlay_pixbuf(overlay))
            except Exception as exc:               # noqa: BLE001 - no GdkPixbuf typelib, Pillow
                log.info("vertical: caption from pixels failed (%s), from the file", exc)
                caption.set_property('location', overlay)
        self.vin = self.pipe.get_by_name('vin')
        # The first frame (from 0 s) reaches the encoder before the seek; the seek's flush
        # throws its keyframe away, and openh264enc and x264enc then carry on with P-frames.
        # So the first frame after a flush is made a keyframe again.
        import gi
        gi.require_version('GstVideo', '1.0')
        from gi.repository import GstVideo
        self.GstVideo = GstVideo
        self.need_key = False
        self.pipe.get_by_name('enc').get_static_pad('sink').add_probe(
            Gst.PadProbeType.BUFFER | Gst.PadProbeType.EVENT_FLUSH, self._key_after_flush)
        self.amix = self.pipe.get_by_name('amix')
        dec = Gst.ElementFactory.make('uridecodebin')
        if dec is None:
            raise VerticalError("GStreamer has no uridecodebin")
        dec.set_property('uri', Gst.filename_to_uri(src))
        self.pipe.add(dec)
        self.dec = dec
        dec.connect('pad-added', self._pad_added)
        self.audio_seen = 0
        self.video_seen = False

    def _key_after_flush(self, pad, info):
        Gst = clipfile.Gst
        if info.type & Gst.PadProbeType.EVENT_FLUSH:
            if info.get_event().type == Gst.EventType.FLUSH_STOP:
                self.need_key = True
        elif self.need_key:
            self.need_key = False
            pad.send_event(self.GstVideo.video_event_new_downstream_force_key_unit(
                Gst.CLOCK_TIME_NONE, Gst.CLOCK_TIME_NONE, Gst.CLOCK_TIME_NONE, True, 0))
        return Gst.PadProbeReturn.OK

    def _pad_added(self, _dec, pad) -> None:
        Gst = clipfile.Gst
        caps = pad.get_current_caps() or pad.query_caps(None)
        name = caps.get_structure(0).get_name()
        if name.startswith('video/') and not self.video_seen:
            self.video_seen = True
            pad.link(self.vin.get_static_pad('sink'))
            return
        if name.startswith('audio/') and self.audio_seen < self.audio_wanted:
            self.audio_seen += 1
            chain = [Gst.ElementFactory.make(f) for f in ('queue', 'audioconvert', 'audioresample')]
            for e in chain:
                self.pipe.add(e)
            chain[0].link(chain[1])
            chain[1].link(chain[2])
            chain[2].get_static_pad('src').link(self.amix.request_pad_simple('sink_%u'))
            for e in chain:
                e.sync_state_with_parent()
            pad.link(chain[0].get_static_pad('sink'))
            return
        # a stream that isn't wanted (the microphone, a second video) still has to go somewhere
        sink = Gst.ElementFactory.make('fakesink')
        sink.set_property('sync', False)
        sink.set_property('async', False)
        self.pipe.add(sink)
        sink.sync_state_with_parent()
        pad.link(sink.get_static_pad('sink'))

    def run(self, start: float, end: float, progress: Optional[Callable[[float], None]],
            timeout: float, cancelled: Callable[[], bool]) -> None:
        Gst = clipfile.Gst
        S = clipfile.SECOND
        pipe, bus = self.pipe, self.pipe.get_bus()
        try:
            if pipe.set_state(Gst.State.PAUSED) == Gst.StateChangeReturn.FAILURE:
                raise VerticalError(self._why(bus.pop_filtered(Gst.MessageType.ERROR)))
            msg = bus.timed_pop_filtered(int(30 * S),
                                         Gst.MessageType.ASYNC_DONE | Gst.MessageType.ERROR)
            if msg is None or msg.type == Gst.MessageType.ERROR:
                raise VerticalError(self._why(msg))
            # seeking the decoder, not the pipeline: the muxer and the mixer would get a seek
            # in a format their (still empty) segments don't have
            if not self.dec.seek(1.0, Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE,
                             Gst.SeekType.SET, int(start * S), Gst.SeekType.SET, int(end * S)):
                raise VerticalError("the clip could not be cut there")
            pipe.set_state(Gst.State.PLAYING)
            waited = 0.0
            while True:
                msg = bus.timed_pop_filtered(int(0.25 * S),
                                             Gst.MessageType.EOS | Gst.MessageType.ERROR)
                if msg is not None:
                    if msg.type == Gst.MessageType.ERROR:
                        raise VerticalError(self._why(msg))
                    break
                waited += 0.25
                if cancelled():
                    raise VerticalError("cancelled")
                if waited > timeout:
                    raise VerticalError("timed out")
                if progress is not None:
                    ok, pos = self.dec.query_position(Gst.Format.TIME)
                    if ok and end > start:
                        progress(min(1.0, max(0.0, (pos / S - start) / (end - start))))
            if progress is not None:
                progress(1.0)
        finally:
            pipe.set_state(Gst.State.NULL)

    @staticmethod
    def _why(msg) -> str:
        if msg is None:
            return "timed out"
        err, _debug = msg.parse_error()
        return err.message


def make_vertical(src: str, dst: str, start: float = 0.0, end: Optional[float] = None,
                  mode: str = 'crop', position: float = 0.5, mic: bool = False,
                  progress: Optional[Callable[[float], None]] = None,
                  cancelled: Callable[[], bool] = lambda: False,
                  encoder: Optional[str] = None, timeout: float = 1800.0,
                  overlay: Optional[str] = None) -> None:
    """Write a 1080x1920 copy of src (from start to end seconds) to dst. With mic, a clip's
    second audio track (the microphone) is mixed in; without it only the first is kept.
    overlay is a 1080x1920 picture with transparency (a caption) laid over every frame."""
    problem = clipfile.init()
    if problem:
        raise VerticalError(problem)
    if mode not in MODES:
        raise VerticalError(f"unknown mode {mode}")
    info = clipfile.probe(src)
    if not info['video'] or not info['size'][0]:
        raise VerticalError("no video found")
    length = float(info['duration'] or 0)
    end = length if end is None or end <= 0 else min(end, length or end)
    if end - start < 0.2:
        raise VerticalError("the end is before the start")
    element = pick_h264(encoder)
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    tmp = dst + '.part'
    try:
        _Job(src, tmp, info, mode, position, mic, element, overlay).run(start, end, progress, timeout,
                                                               cancelled)
        if not os.path.isfile(tmp) or os.path.getsize(tmp) < 1000:
            raise VerticalError("the file came out empty")
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def preview(frame, mode: str, position: float, width: int = 180):
    """What the phone will show, from one PIL frame of the clip: a 9:16 PIL image `width` wide.
    Same framing rules as the real export, done with Pillow for the window."""
    from PIL import Image, ImageEnhance, ImageFilter
    w, h = frame.size
    height = int(round(width * 16 / 9))
    left, right, top, bottom = crop_box(w, h, position)
    sliced = frame.crop((left, top, w - right, h - bottom))
    if mode == 'crop':
        return sliced.resize((width, height), Image.BILINEAR)
    back = sliced.resize((max(2, width // 10), max(2, height // 10)), Image.BILINEAR)
    back = back.filter(ImageFilter.GaussianBlur(1.2)).resize((width, height), Image.BILINEAR)
    back = ImageEnhance.Brightness(back).enhance(0.78)
    middle = max(2, int(round(width * h / max(1, w))))
    back.paste(frame.resize((width, min(height, middle)), Image.BILINEAR),
               (0, max(0, (height - middle) // 2)))
    return back
