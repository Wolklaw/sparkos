"""A short: several moments from your clips joined into one 1080x1920 video for TikTok, YouTube
Shorts and Instagram Reels, with an optional title card, a caption on each moment, an optional
end card and an optional music track under it all.

It is made in two passes, both GStreamer in this process:
1. Each moment becomes a vertical copy (vertical.make_vertical, crop or fit), its caption drawn
   on; each card becomes a few seconds of video drawn with Pillow, with silent sound.
2. The pieces are joined. The game sound of each moment fades in and out at its edges and is
   silent over the cards; the music plays under everything, quieter while the game is heard,
   and fades out at the end. Picture and sound are encoded once more, H.264 and AAC.

The plan is a plain dict (also what `spark-clips --short PLAN.json` reads):

    {"title": "Clair Obscur", "subtitle": "on SparkOS", "end": "Made with Spark Clips",
     "music": "/path/song.ogg", "game_level": 0.7, "music_level": 0.8, "duck": 0.45,
     "moments": [{"file": "/path/clip.mp4", "from": 44.3, "to": 47.3, "mode": "crop",
                  "position": 0.5, "caption": "Gradient attack", "mic": false}]}

Only "moments" (one at least, each with "file") is needed; everything else has a default."""

import os
import random
import shutil
import tempfile
import threading
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from . import clipfile, vertical
from .core import log

W, H = vertical.OUT_W, vertical.OUT_H
FPS = 60
TITLE_SECONDS = 2.2
END_SECONDS = 2.6
TEAR_SECONDS = 0.45          # the title's glitch at the start of a card, then it holds still
GAME_FADE_IN, GAME_FADE_OUT = 0.12, 0.30
MUSIC_FADE_IN, MUSIC_FADE_OUT, DUCK_RAMP = 0.5, 1.5, 0.3
MAX_MOMENTS = 20
MIN_MOMENT = 0.5
MAX_TEXT = 60

BG = (4, 9, 11)              # the app's colours (widgets.T)
TEXT = (212, 241, 236)
MUTED = (111, 159, 152)
ACCENT = (61, 232, 200)
CH_A = (255, 46, 136)    # content: the exported short carries the house fault, whatever the look
CH_B = (34, 216, 255)    # content: see CH_A

FONT_FILES = {
    'display': ('/usr/share/fonts/chakra-petch/ChakraPetch-Bold.ttf',),
    'body': ('/usr/share/fonts/rsms-inter-fonts/Inter-SemiBold.ttf',
             '/usr/share/fonts/rsms-inter-fonts/Inter-Medium.ttf'),
}
FONT_NAMES = {'display': 'Chakra Petch:bold', 'body': 'Inter:semibold'}


class ShortError(clipfile.ClipError):
    pass


# ─── The plan ───

def _number(value: Any, default: float, low: float, high: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number:                        # NaN
        return default
    return min(high, max(low, number))


def _text(value: Any) -> str:
    return ' '.join(str(value or '').split())[:MAX_TEXT]


def check_plan(plan: Dict[str, Any], lengths: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    """A clean copy of the plan: texts trimmed, levels and positions in range, each moment's
    times inside its clip (lengths: file -> seconds; probed when missing). Raises ShortError
    with what is wrong."""
    moments = plan.get('moments') or []
    if not isinstance(moments, list) or not moments:
        raise ShortError("a short needs one moment at least")
    if len(moments) > MAX_MOMENTS:
        raise ShortError(f"at most {MAX_MOMENTS} moments")
    lengths = dict(lengths or {})
    clean: List[Dict[str, Any]] = []
    for n, moment in enumerate(moments, 1):
        path = os.path.abspath(os.path.expanduser(str((moment or {}).get('file') or '')))
        if not os.path.isfile(path):
            raise ShortError(f"moment {n}: no such file: {path}")
        if path not in lengths:
            info = clipfile.probe(path)
            if not info.get('video'):
                raise ShortError(f"moment {n}: no video in {path}")
            lengths[path] = float(info.get('duration') or 0)
        length = lengths[path]
        start = _number(moment.get('from'), 0.0, 0.0, max(0.0, length))
        end = _number(moment.get('to'), length, 0.0, length) if moment.get('to') else length
        if end - start < MIN_MOMENT:
            raise ShortError(f"moment {n}: shorter than {MIN_MOMENT} s")
        mode = moment.get('mode') or 'crop'
        if mode not in vertical.MODES:
            raise ShortError(f"moment {n}: unknown framing {mode}")
        clean.append({'file': path, 'from': start, 'to': end, 'mode': mode,
                      'position': _number(moment.get('position'), 0.5, 0.0, 1.0),
                      'caption': _text(moment.get('caption')), 'mic': bool(moment.get('mic'))})
    music = plan.get('music') or ''
    if music:
        music = os.path.abspath(os.path.expanduser(str(music)))
        if not os.path.isfile(music):
            raise ShortError(f"no such music file: {music}")
    return {'moments': clean, 'title': _text(plan.get('title')),
            'subtitle': _text(plan.get('subtitle')), 'end': _text(plan.get('end')),
            'music': music,
            'game_level': _number(plan.get('game_level'), 0.7, 0.0, 2.0),
            'music_level': _number(plan.get('music_level'), 0.8, 0.0, 2.0),
            'duck': _number(plan.get('duck'), 0.45, 0.0, 1.0)}


def free_name(folder: str, name: str) -> str:
    """'Name short.mp4', 'Name short 2.mp4', ...: never overwrites."""
    n = 1
    while True:
        path = os.path.join(folder, name + (' short' if n == 1 else f' short {n}') + '.mp4')
        if not os.path.exists(path):
            return path
        n += 1


def segments(plan: Dict[str, Any]) -> List[Tuple[str, float]]:
    """('title' | 'moment' | 'end', seconds) in order: the short's shape."""
    out: List[Tuple[str, float]] = []
    if plan['title']:
        out.append(('title', TITLE_SECONDS))
    out += [('moment', m['to'] - m['from']) for m in plan['moments']]
    if plan['end']:
        out.append(('end', END_SECONDS))
    return out


# ─── Sound levels over time ───

def game_envelope(length: float, level: float) -> List[Tuple[float, float]]:
    """(seconds, volume) points for one moment's game sound, in the moment's own time: a short
    fade in, the level, a fade out at the end, so cuts don't click."""
    fade_in = min(GAME_FADE_IN, length / 4)
    fade_out = min(GAME_FADE_OUT, length / 4)
    return [(0.0, 0.0), (fade_in, level), (length - fade_out, level), (length, 0.0)]


def music_envelope(parts: List[Tuple[str, float]], level: float,
                   duck: float) -> List[Tuple[float, float]]:
    """(seconds, volume) points for the music over the whole short: it fades in, sits at
    level * duck while a moment's game sound plays (with a short ramp either side) and at the
    full level over the cards, and fades out over the last seconds."""
    total = sum(d for _k, d in parts)
    points: List[Tuple[float, float]] = [(0.0, 0.0)]
    at = 0.0
    for kind, length in parts:
        here = level * (duck if kind == 'moment' else 1.0)
        ramp = min(DUCK_RAMP, length / 3)
        points.append((at + ramp if at > 0 else min(MUSIC_FADE_IN, length / 2), here))
        points.append((at + length - ramp, here))
        at += length
    fade = min(MUSIC_FADE_OUT, total / 3)
    points = [(t, v) for t, v in points if t < total - fade]
    last = points[-1][1] if points else level
    points += [(total - fade, last), (total, 0.0)]
    # the points have to go forward in time
    out: List[Tuple[float, float]] = []
    for t, v in points:
        if out and t <= out[-1][0]:
            continue
        out.append((round(t, 4), v))
    return out


# ─── Pictures ───

_FONT_PATHS: Dict[str, Optional[str]] = {}


def font_path(kind: str) -> Optional[str]:
    """The display (Chakra Petch) or body (Inter) font file; fc-match finds a stand-in."""
    if kind not in _FONT_PATHS:
        found = next((p for p in FONT_FILES[kind] if os.path.isfile(p)), None)
        if found is None:
            try:
                import subprocess
                out = subprocess.run(['fc-match', '-f', '%{file}', FONT_NAMES[kind]],
                                     capture_output=True, text=True, timeout=5).stdout.strip()
                found = out if out and os.path.isfile(out) else None
            except (OSError, subprocess.SubprocessError):
                found = None
        _FONT_PATHS[kind] = found
    return _FONT_PATHS[kind]


def font(kind: str, size: int):
    from PIL import ImageFont
    path = font_path(kind)
    if path:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def fit_lines(draw, text: str, kind: str, size: int, width: int,
              max_lines: int = 3) -> Tuple[Any, List[str]]:
    """Wrap text to width, making the type smaller until it fits in max_lines."""
    while True:
        face = font(kind, size)
        lines: List[str] = []
        for word in text.split():
            trial = (lines[-1] + ' ' + word) if lines else word
            if lines and draw.textlength(trial, font=face) <= width:
                lines[-1] = trial
            else:
                lines.append(word)
        too_wide = any(draw.textlength(line, font=face) > width for line in lines)
        if (len(lines) <= max_lines and not too_wide) or size <= 24:
            return face, lines
        size = int(size * 0.88)


def _split_text(img, xy_lines: List[Tuple[int, int, str]], face, split: int,
                colour=TEXT) -> None:
    """Text with the house fault: a magenta copy left, a cyan copy right, the text on top."""
    from PIL import ImageDraw
    draw = ImageDraw.Draw(img)
    for dx, tint in ((-split, CH_A), (split, CH_B)):
        for x, y, line in xy_lines:
            draw.text((x + dx, y), line, font=face, fill=tint)
    for x, y, line in xy_lines:
        draw.text((x, y), line, font=face, fill=colour)


def _centred(draw, lines: List[str], face, top: int, gap: float = 1.12) -> Tuple[List, int]:
    size = face.size if hasattr(face, 'size') else 40
    out, y = [], top
    for line in lines:
        out.append((int((W - draw.textlength(line, font=face)) / 2), y, line))
        y += int(size * gap)
    return out, y


def card_image(title: str, subtitle: str = '', split: int = 3):
    """A card: the title in Chakra Petch across the middle, a smaller line under it, an accent
    rule, on the app's dark background."""
    from PIL import Image, ImageDraw
    img = Image.new('RGB', (W, H), BG)
    draw = ImageDraw.Draw(img)
    face, lines = fit_lines(draw, title.upper(), 'display', 116, W - 160)
    block = len(lines) * int(face.size * 1.12)
    sub_face = font('body', 46)
    sub_lines = fit_lines(draw, subtitle, 'body', 46, W - 200, 2)[1] if subtitle else []
    sub_block = len(sub_lines) * 58 + (60 if sub_lines else 0)
    top = int((H - block - sub_block) / 2) - 40
    placed, y = _centred(draw, lines, face, top)
    _split_text(img, placed, face, split)
    draw.rectangle((W // 2 - 70, y + 18, W // 2 + 70, y + 24), fill=ACCENT)
    if sub_lines:
        placed, _y = _centred(draw, sub_lines, sub_face, y + 64, 1.26)
        for x, yy, line in placed:
            draw.text((x, yy), line, font=sub_face, fill=MUTED)
    return img


def tear(img, amount: float, seed: int):
    """The glitch: a few bands of the picture slip sideways and the channels pull apart.
    amount 1 is the strongest, 0 is the picture as it is."""
    if amount <= 0:
        return img
    from PIL import Image, ImageChops
    rng = random.Random(seed)
    out = img.copy()
    for _ in range(rng.randint(3, 6)):
        top = rng.randint(0, H - 40)
        band = rng.randint(14, int(30 + 140 * amount))
        shift = int(rng.choice((-1, 1)) * rng.randint(10, 20 + int(90 * amount)))
        strip = img.crop((0, top, W, min(H, top + band)))
        out.paste(ImageChops.offset(strip, shift, 0), (0, top))
    r, g, b = out.split()
    pull = max(1, int(10 * amount))
    return Image.merge('RGB', (ImageChops.offset(r, -pull, 0), g, ImageChops.offset(b, pull, 0)))


def card_frames(title: str, subtitle: str, seconds: float) -> Iterator[Any]:
    """Every frame of a card at FPS: it tears for TEAR_SECONDS, settles, then holds."""
    still = card_image(title, subtitle)
    torn = int(TEAR_SECONDS * FPS)
    total = max(1, int(round(seconds * FPS)))
    for n in range(total):
        if n < torn and n % 3 != 2:            # every third frame clean: it flickers
            yield tear(still, 1.0 - n / torn, n)
        else:
            yield still


def caption_image(text: str):
    """A moment's caption: a transparent 1080x1920 picture with the text on a dark plate in the
    upper third, where the apps' own buttons and the description don't cover it."""
    from PIL import Image, ImageDraw
    img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    face, lines = fit_lines(draw, text, 'display', 72, W - 200, 2)
    line_h = int(face.size * 1.14)
    top = 300
    pad_x, pad_y = 34, 22
    widest = max(draw.textlength(line, font=face) for line in lines)
    box = (int((W - widest) / 2) - pad_x, top - pad_y,
           int((W + widest) / 2) + pad_x, top + line_h * len(lines) + pad_y - int(face.size * 0.14))
    draw.rounded_rectangle(box, radius=3, fill=(4, 9, 11, 205))
    draw.rectangle((box[0], box[1], box[0] + 5, box[3]), fill=ACCENT + (255,))
    placed, _y = _centred(draw, lines, face, top, 1.14)
    _split_text(img, placed, face, 3, TEXT + (255,))
    return img


# ─── Pass 1: the pieces ───

def _card_video(frames: Iterator[Any], count: int, dst: str, encoder: str,
                cancelled: Callable[[], bool], progress: Callable[[float], None]) -> None:
    """Frames (PIL, W x H RGB) into an MP4 with silent stereo sound, the same shape as a
    vertical copy so the join can treat every piece alike."""
    Gst = clipfile.Gst
    S = clipfile.SECOND
    tokens = vertical.encoder_tokens(encoder, FPS)
    pixels = 'NV12' if encoder.startswith('va') else 'I420'
    samples = 48000 // FPS
    desc = (f'appsrc name=src format=time is-live=false block=true max-bytes={W * H * 3 * 4} '
            f'caps=video/x-raw,format=RGB,width={W},height={H},framerate={FPS}/1,'
            'pixel-aspect-ratio=1/1 ! videoconvert ! video/x-raw,format=' + pixels + ' ! '
            + ' '.join(tokens) + ' ! h264parse ! queue ! mux.video_0 '
            f'audiotestsrc wave=silence samplesperbuffer={samples} num-buffers={count} '
            '! audio/x-raw,rate=48000,channels=2 ! audioconvert ! '
            f'{vertical.audio_tokens()} ! queue ! mux.audio_0 '
            'mp4mux name=mux faststart=true ! filesink name=out')
    try:
        pipe = Gst.parse_launch(desc)
    except Exception as exc:                       # noqa: BLE001 - GLib.Error
        raise ShortError(f"the card could not be made: {exc}") from exc
    pipe.get_by_name('out').set_property('location', dst)
    src = pipe.get_by_name('src')
    bus = pipe.get_bus()
    failed: List[str] = []
    stop = threading.Event()

    def feed() -> None:
        last, data = None, None
        for n, frame in enumerate(frames):
            if stop.is_set() or n >= count:
                break
            if frame is not last:
                data, last = frame.tobytes(), frame
            buf = Gst.Buffer.new_wrapped(data)
            buf.pts = n * S // FPS
            buf.duration = S // FPS
            if src.emit('push-buffer', buf) != Gst.FlowReturn.OK:
                failed.append('push')
                break
            progress((n + 1) / count)
        src.emit('end-of-stream')

    pipe.set_state(Gst.State.PLAYING)
    feeder = threading.Thread(target=feed, daemon=True, name='clips-card')
    feeder.start()
    try:
        waited = 0.0
        while True:
            msg = bus.timed_pop_filtered(int(0.25 * S), Gst.MessageType.EOS | Gst.MessageType.ERROR)
            if msg is not None:
                if msg.type == Gst.MessageType.ERROR:
                    raise ShortError(msg.parse_error()[0].message)
                break
            waited += 0.25
            if cancelled():
                raise ShortError("cancelled")
            if waited > 600:
                raise ShortError("timed out")
    finally:
        stop.set()
        pipe.set_state(Gst.State.NULL)
        feeder.join(5)


# ─── Pass 2: the join ───

def _bind(element, prop: str, points: List[Tuple[float, float]]) -> Any:
    """Make element.prop follow (seconds, value) points, in a straight line between them."""
    import gi
    gi.require_version('GstController', '1.0')
    from gi.repository import GstController
    source = GstController.InterpolationControlSource()
    source.set_property('mode', GstController.InterpolationMode.LINEAR)
    for at, value in points:
        source.set(int(at * clipfile.SECOND), float(value))
    element.add_control_binding(GstController.DirectControlBinding.new_absolute(element, prop,
                                                                                source))
    return source


def join_description(parts: List[Dict[str, Any]], encoder: List[str], music: bool) -> str:
    """The join in gst-launch syntax (a test reads it). Every piece is brought to the same
    picture and sound before `concat`, so nothing changes shape in the middle of the file."""
    pixels = 'NV12' if encoder[0].startswith('va') else 'I420'
    desc = [f'concat name=vcat ! videoconvert ! video/x-raw,format={pixels} ! {" ".join(encoder)} '
            '! h264parse ! queue ! mux.video_0',
            'mp4mux name=mux faststart=true ! filesink name=out',
            'concat name=acat ! queue ! amix.',
            f'audiomixer name=amix ! audioconvert ! audioresample ! audio/x-raw,rate=48000,'
            f'channels=2 ! {vertical.audio_tokens()} ! queue ! mux.audio_0']
    raw = 'audio/x-raw,format=F32LE,rate=48000,channels=2,layout=interleaved'
    for n, part in enumerate(parts):
        desc.append(f'queue name=vin{n} ! videoconvert ! videoscale add-borders=false ! videorate '
                    f'! video/x-raw,format=I420,width={W},height={H},framerate={FPS}/1,'
                    f'pixel-aspect-ratio=1/1 ! vcat.sink_{n}')
        if part['audio']:
            head = f'queue name=ain{n} ! audioconvert ! audioresample'
        else:                                      # a clip with no sound: silence as long
            buffers = max(1, int(round(part['seconds'] * 100)))
            head = f'audiotestsrc wave=silence samplesperbuffer=480 num-buffers={buffers}'
        desc.append(f'{head} ! audioconvert ! {raw} ! volume name=gain{n} ! acat.sink_{n}')
    if music:
        desc.append(f'queue name=min ! audioconvert ! audioresample ! audioconvert ! {raw} '
                    '! volume name=mvol volume=0 ! amix.')
    return ' '.join(desc)


class _Join:
    def __init__(self, parts: List[Dict[str, Any]], dst: str, music: str, plan: Dict[str, Any],
                 encoder: str):
        Gst = clipfile.Gst
        self.total = sum(p['seconds'] for p in parts)
        tokens = vertical.encoder_tokens(encoder, FPS)
        desc = join_description(parts, tokens, bool(music))
        log.info("short join: %s", desc)
        try:
            self.pipe = Gst.parse_launch(desc)
        except Exception as exc:                   # noqa: BLE001 - GLib.Error
            raise ShortError(f"the join could not be built: {exc}") from exc
        self.pipe.get_by_name('out').set_property('location', dst)
        self.sources = []                          # the controllers must outlive the run
        self.decoders = []
        for n, part in enumerate(parts):
            level = plan['game_level'] if part['kind'] == 'moment' else 0.0
            self.sources.append(_bind(self.pipe.get_by_name(f'gain{n}'), 'volume',
                                      game_envelope(part['seconds'], level)))
            self._decoder(part['path'], self.pipe.get_by_name(f'vin{n}'),
                          self.pipe.get_by_name(f'ain{n}') if part['audio'] else None)
        self.music = None
        if music:
            env = music_envelope([(p['kind'], p['seconds']) for p in parts],
                                 plan['music_level'], plan['duck'] if any(
                                     p['audio'] and p['kind'] == 'moment' for p in parts) else 1.0)
            self.sources.append(_bind(self.pipe.get_by_name('mvol'), 'volume', env))
            self.music = self._decoder(music, None, self.pipe.get_by_name('min'))

    def _decoder(self, path: str, video, audio):
        Gst = clipfile.Gst
        dec = Gst.ElementFactory.make('uridecodebin')
        if dec is None:
            raise ShortError("GStreamer has no uridecodebin")
        dec.set_property('uri', Gst.filename_to_uri(path))
        self.pipe.add(dec)
        wanted = {'video': video, 'audio': audio}

        def pad_added(_dec, pad) -> None:
            caps = pad.get_current_caps() or pad.query_caps(None)
            kind = caps.get_structure(0).get_name().split('/')[0]
            target = wanted.get(kind)
            if target is not None:
                wanted[kind] = None
                pad.link(target.get_static_pad('sink'))
                return
            sink = Gst.ElementFactory.make('fakesink')
            sink.set_property('sync', False)
            sink.set_property('async', False)
            self.pipe.add(sink)
            sink.sync_state_with_parent()
            pad.link(sink.get_static_pad('sink'))
        dec.connect('pad-added', pad_added)
        self.decoders.append(dec)
        return dec

    def run(self, progress: Callable[[float], None], cancelled: Callable[[], bool],
            timeout: float) -> None:
        Gst = clipfile.Gst
        S = clipfile.SECOND
        pipe, bus = self.pipe, self.pipe.get_bus()
        try:
            if pipe.set_state(Gst.State.PAUSED) == Gst.StateChangeReturn.FAILURE:
                raise ShortError(_why(bus.pop_filtered(Gst.MessageType.ERROR)))
            msg = bus.timed_pop_filtered(int(60 * S),
                                         Gst.MessageType.ASYNC_DONE | Gst.MessageType.ERROR)
            if msg is None or msg.type == Gst.MessageType.ERROR:
                raise ShortError(_why(msg))
            if self.music is not None:
                # the song stops where the short does (it can be shorter: then it just ends)
                self.music.seek(1.0, Gst.Format.TIME, Gst.SeekFlags.FLUSH,
                                Gst.SeekType.SET, 0, Gst.SeekType.SET, int(self.total * S))
            pipe.set_state(Gst.State.PLAYING)
            waited = 0.0
            mux = pipe.get_by_name('mux')
            while True:
                msg = bus.timed_pop_filtered(int(0.25 * S),
                                             Gst.MessageType.EOS | Gst.MessageType.ERROR)
                if msg is not None:
                    if msg.type == Gst.MessageType.ERROR:
                        raise ShortError(_why(msg))
                    break
                waited += 0.25
                if cancelled():
                    raise ShortError("cancelled")
                if waited > timeout:
                    raise ShortError("timed out")
                ok, pos = mux.query_position(Gst.Format.TIME)
                if ok and self.total > 0:
                    progress(min(1.0, max(0.0, pos / S / self.total)))
        finally:
            pipe.set_state(Gst.State.NULL)


def _why(msg) -> str:
    if msg is None:
        return "timed out"
    return msg.parse_error()[0].message


# ─── All of it ───

def make_short(plan: Dict[str, Any], dst: str,
               progress: Optional[Callable[[float], None]] = None,
               cancelled: Callable[[], bool] = lambda: False,
               encoder: Optional[str] = None, timeout: float = 3600.0,
               work_dir: Optional[str] = None) -> Dict[str, Any]:
    """Make the short described by plan (see the top of this file) at dst. Returns the checked
    plan. The pieces are made in a temporary folder that is removed afterwards."""
    problem = clipfile.init()
    if problem:
        raise ShortError(problem)
    plan = check_plan(plan)
    element = vertical.pick_h264(encoder)
    shape = segments(plan)
    total = sum(d for _k, d in shape)
    # the pieces take about as long again as the join; weigh progress by seconds of video
    report = progress or (lambda _p: None)
    done = [0.0]

    def step(seconds: float) -> Callable[[float], None]:
        base = done[0]
        return lambda p: report(min(0.99, (base + p * seconds) / (2 * total)))

    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    tmp_dir = tempfile.mkdtemp(prefix='short-', dir=work_dir)
    tmp = dst + '.part'
    try:
        parts: List[Dict[str, Any]] = []
        moments = iter(plan['moments'])
        for n, (kind, seconds) in enumerate(shape):
            if cancelled():
                raise ShortError("cancelled")
            path = os.path.join(tmp_dir, f'{n:02d}.mp4')
            if kind == 'moment':
                moment = next(moments)
                overlay = None
                if moment['caption']:
                    overlay = os.path.join(tmp_dir, f'{n:02d}-caption.png')
                    caption_image(moment['caption']).save(overlay)
                vertical.make_vertical(moment['file'], path, moment['from'], moment['to'],
                                       mode=moment['mode'], position=moment['position'],
                                       mic=moment['mic'], progress=step(seconds),
                                       cancelled=cancelled, encoder=element, overlay=overlay)
            else:
                title = plan['title'] if kind == 'title' else plan['end']
                sub = plan['subtitle'] if kind == 'title' else ''
                count = max(1, int(round(seconds * FPS)))
                _card_video(card_frames(title, sub, seconds), count, path, element, cancelled,
                            step(seconds))
            info = clipfile.probe(path)
            parts.append({'kind': kind, 'path': path, 'audio': int(info.get('audio') or 0) > 0,
                          'seconds': float(info.get('duration') or seconds)})
            done[0] += seconds
        _Join(parts, tmp, plan['music'], plan, element).run(
            lambda p: report(min(0.99, 0.5 + p / 2)), cancelled, timeout)
        if not os.path.isfile(tmp) or os.path.getsize(tmp) < 1000:
            raise ShortError("the file came out empty")
        os.replace(tmp, dst)
        report(1.0)
        return plan
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
