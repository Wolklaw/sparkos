"""Screen recording: the desktop's ScreenCast portal hands over a PipeWire stream of one
monitor, and GStreamer crops it to the picked area and encodes it to a file.

The portal is the only way a Wayland program may record the screen. Where the portal asks
which screen to share, the answer is remembered per monitor through restore tokens.
"""

import os
import secrets
import shutil
import signal
import subprocess
import threading
import time
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

from . import APP_SLUG
from .core import Box, Monitor, log
from .text import t

PORTAL_BUS = 'org.freedesktop.portal.Desktop'
PORTAL_PATH = '/org/freedesktop/portal/desktop'
SCREENCAST = 'org.freedesktop.portal.ScreenCast'
PORTAL_TIMEOUT = 180            # the user may take a while in the share dialog
DBUS_CALL_TIMEOUT_MS = 30_000   # finite timeout so a wedged portal cannot hang forever
FPS = 30
EARLY_EXIT = 2.5                # an encoder that dies this fast is treated as unusable
STOP_TIMEOUT = 15
KILL_WAIT_TIMEOUT = 5           # bounded wait after SIGKILL
NO_FRAMES_AFTER = 8             # an empty file this long after the start means no picture comes
FINISH_TIMEOUT = 600            # rewriting a long recording into a normal MP4 (a copy, no encode)
# While recording, MP4s are written in one-second fragments: if GStreamer is killed (a stop that
# hangs, a crash), every fragment already written still plays. A plain MP4 keeps its index at
# the end and is unreadable without it.
MUX_OPTIONS = {'mp4mux': ('fragment-duration=1000',)}
# AAC is what every player and chat app (Discord included) plays inline in an MP4; Opus in MP4
# is not. WebM keeps Opus.
AAC_ENCODERS = (('fdkaacenc', 'bitrate=192000'), ('avenc_aac', 'bitrate=192000'))
OPUS = ('opusenc', 'bitrate=128000')
LIVE_VIDEO_QUEUE = ('queue', 'max-size-buffers=4', 'max-size-bytes=0', 'max-size-time=0',
                    'leaky=downstream')
LIVE_AUDIO_QUEUE = ('queue', 'max-size-buffers=0', 'max-size-bytes=0',
                    'max-size-time=2000000000', 'leaky=downstream')


class RecordError(Exception):
    pass


class RecordCancelled(RecordError):
    pass


class Encoder(NamedTuple):
    element: str                # what gst-inspect checks for
    pipeline: Tuple[str, ...]   # the encoder and its settings
    raw_format: str             # what the encoder wants in
    parser: Optional[str]
    mux: str
    extension: str
    label: str
    gpu: bool = False           # VA-API hardware encoder (uses vapostproc + DMABuf)


ENCODERS = (
    # GPU first: the AMD and Intel VA-API encoders cost almost no CPU
    Encoder('vah264enc', ('vah264enc', 'rate-control=vbr', 'bitrate=12000',
                          'target-percentage=70', 'key-int-max=60', 'b-frames=0'),
            'NV12', 'h264parse', 'mp4mux', 'mp4', 'H.264 (GPU)', True),
    Encoder('x264enc', ('x264enc', 'tune=zerolatency', 'speed-preset=veryfast',
                        'bitrate=10000', 'key-int-max=60', 'bframes=0'), 'I420',
            'h264parse', 'mp4mux', 'mp4', 'H.264'),
    Encoder('openh264enc', ('openh264enc', 'bitrate=10000000', 'gop-size=60',
                            'complexity=low', 'rate-control=bitrate'), 'I420',
            'h264parse', 'mp4mux', 'mp4', 'H.264 (OpenH264)'),
    Encoder('vp8enc', ('vp8enc', 'deadline=1', 'cpu-used=8', 'target-bitrate=10000000',
                       'keyframe-max-dist=60'), 'I420',
            None, 'webmmux', 'webm', 'VP8'),
)
# the rest of the chain; checked by --self-test, so a broken image build fails loudly
REQUIRED_ELEMENTS = ('videoconvert', 'videoscale', 'videocrop', 'videorate', 'queue',
                     'audiomixer', 'audioconvert', 'audioresample', 'opusenc', 'filesink')
LIVE_ELEMENTS = ('pipewiresrc', 'pulsesrc')


class Crop(NamedTuple):
    frame_w: int                # the monitor, in the pixels the stream is scaled to
    frame_h: int
    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.frame_w - self.left - self.width

    @property
    def bottom(self) -> int:
        return self.frame_h - self.top - self.height

    @property
    def is_cropped(self) -> bool:
        return bool(self.left or self.top or self.right or self.bottom)


def crop_for(region: Box, monitor: Monitor) -> Crop:
    """The picked area, relative to its monitor, with even offsets and sides (H.264 and
    4:2:0 NV12/I420 chroma subsampling need even coordinates)."""
    left = max(0, min(monitor.w - 2, region[0] - monitor.x)) // 2 * 2
    top = max(0, min(monitor.h - 2, region[1] - monitor.y)) // 2 * 2
    width = max(2, min(monitor.w - left, region[2] - region[0]) // 2 * 2)
    height = max(2, min(monitor.h - top, region[3] - region[1]) // 2 * 2)
    return Crop(monitor.w, monitor.h, left, top, width, height)


def gst_tool(name: str) -> Optional[str]:
    return shutil.which(name)


_ELEMENTS: Dict[str, bool] = {}      # plugins do not change while the app runs


def element_exists(element: str) -> bool:
    if element in _ELEMENTS:
        return _ELEMENTS[element]
    tool = gst_tool('gst-inspect-1.0')
    if not tool:
        return False
    try:
        found = subprocess.run([tool, '--exists', element], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False
    _ELEMENTS[element] = found
    return found


def available_encoders() -> List[Encoder]:
    return [enc for enc in ENCODERS if element_exists(enc.element)
            and (not enc.gpu or element_exists('vapostproc'))
            and (enc.parser is None or element_exists(enc.parser))
            and element_exists(enc.mux)]


def audio_codec(encoder: Encoder) -> Tuple[str, ...]:
    """The audio encoder for this container: AAC in MP4 when the system has one, else Opus."""
    if encoder.mux == 'mp4mux':
        for codec in AAC_ENCODERS:
            if element_exists(codec[0]):
                return codec
    return OPUS


def portal_source(fd: int, node: int, dmabuf: bool = False,
                  fps: int = FPS) -> List[str]:
    """The PipeWire screen stream. With dmabuf the frames stay on the graphics card (the
    compositor copies GPU to GPU and VA-API reads them in place, avoiding a compositor-thread
    readback that stalls games). Without dmabuf, PipeWire negotiates shared-memory frames."""
    src = ['pipewiresrc', f'fd={fd}', f'path={node}', 'do-timestamp=true', 'keepalive-time=1000']
    if dmabuf:
        return src + ['!', f'video/x-raw(memory:DMABuf),format=DMA_DRM,max-framerate={fps}/1']
    return src


def build_pipeline(video_source: List[str], crop: Crop, encoder: Encoder,
                   audio_sources: List[List[str]], out_path: str,
                   audio: Tuple[str, ...] = OPUS, dmabuf: bool = False,
                   scale: bool = True, live: bool = True) -> List[str]:
    """gst-launch-1.0 arguments for: source -> cap fps -> crop -> encode -> mux, with any
    audio sources mixed into one track.

    When live=True (real recordings):
    - Video queues are small and leaky=downstream so encoder stalls never backpressure the
      compositor or games.
    - videorate uses max-rate (drop-only), never duplicating frames in bursts after stalls.
    - audiomixer uses force-live=true + latency + ignore-inactive-pads=true so a silent or
      suspended PipeWire monitor sink never stalls mp4mux or hangs EOS on stop.
    """
    vqueue = LIVE_VIDEO_QUEUE if live else ('queue',)
    aqueue = LIVE_AUDIO_QUEUE if live else ('queue',)
    tokens: List[str] = [*video_source, '!', *vqueue]

    if not dmabuf:
        # Cap frame rate BEFORE scaling/cropping/conversion so 60-240 Hz monitors don't burn
        # CPU on discarded frames. max-rate only drops excess frames; never synthesizes bursts.
        tokens += ['!', 'videorate', f'max-rate={FPS}']

    if encoder.gpu:
        if not crop.is_cropped:
            # Full-monitor capture: 100% GPU zero-copy when dmabuf=True
            tokens += ['!', 'vapostproc', '!',
                       f'video/x-raw(memory:VAMemory),format={encoder.raw_format},'
                       f'width={crop.width},height={crop.height}']
        elif dmabuf or scale:
            # Keep compositor on DMABuf (no compositor readback); GPU converts BGRx->NV12
            # (2.67x smaller than RGBx) and scales if needed, then crop only the NV12 region.
            tokens += ['!', 'vapostproc', '!',
                       f'video/x-raw,format={encoder.raw_format},'
                       f'width={crop.frame_w},height={crop.frame_h}',
                       '!', 'videocrop', f'left={crop.left}', f'top={crop.top}',
                       f'right={crop.right}', f'bottom={crop.bottom}',
                       '!', *vqueue]
        else:
            # SHM fallback at native monitor size: crop first so discarded pixels aren't
            # converted, then GPU converts + uploads straight to VAMemory.
            tokens += ['!', 'videocrop', f'left={crop.left}', f'top={crop.top}',
                       f'right={crop.right}', f'bottom={crop.bottom}',
                       '!', 'vapostproc', '!',
                       f'video/x-raw(memory:VAMemory),format={encoder.raw_format}']
        tokens += ['!', *encoder.pipeline]
    else:
        if scale:
            tokens += ['!', 'videoscale', '!',
                       f'video/x-raw,width={crop.frame_w},height={crop.frame_h}']
        if crop.is_cropped:
            tokens += ['!', 'videocrop', f'left={crop.left}', f'top={crop.top}',
                       f'right={crop.right}', f'bottom={crop.bottom}']
        tokens += ['!', 'videoconvert', '!', f'video/x-raw,format={encoder.raw_format}',
                   '!', *vqueue, '!', *encoder.pipeline]

    if encoder.parser:
        tokens += ['!', encoder.parser]
        if encoder.parser in ('h264parse', 'h265parse'):
            tokens += ['config-interval=-1']
    tokens += ['!', 'queue', '!', 'mux.']

    if audio_sources:
        amix = ['audiomixer', 'name=amix']
        if live:
            amix += ['force-live=true', 'latency=100000000', 'ignore-inactive-pads=true']
        tokens += [*amix, '!', 'audio/x-raw,rate=48000,channels=2', '!',
                   'audioconvert', '!', 'audioresample', '!', *audio, '!', 'queue', '!', 'mux.']
        for source in audio_sources:
            tokens += [*source, '!', 'audioconvert', '!', 'audioresample', '!',
                       *aqueue, '!', 'amix.']

    tokens += [encoder.mux, 'name=mux', *MUX_OPTIONS.get(encoder.mux, ()),
               '!', 'filesink', f'location={out_path}']
    return tokens


def mp4_boxes(path: str) -> List[str]:
    """The top-level box types of an MP4 file, in order; [] when it isn't one."""
    import struct
    boxes: List[str] = []
    try:
        size = os.path.getsize(path)
        with open(path, 'rb') as fh:
            pos = 0
            while pos + 8 <= size and len(boxes) < 10000:
                fh.seek(pos)
                head = fh.read(16)
                length, kind = struct.unpack('>I4s', head[:8])
                if length == 1 and len(head) == 16:
                    length = struct.unpack('>Q', head[8:16])[0]
                elif length == 0:
                    length = size - pos
                if length < 8:
                    break
                boxes.append(kind.decode('latin-1'))
                pos += length
    except (OSError, ValueError):
        return []
    return boxes


def has_video(path: str) -> bool:
    """True when the file holds something a player can open: for an MP4, an index (moov)
    and at least one fragment or media box; for anything else, any bytes at all."""
    if not (os.path.isfile(path) and os.path.getsize(path) > 0):
        return False
    if not path.endswith('.mp4'):
        return True
    boxes = mp4_boxes(path)
    return 'moov' in boxes and ('moof' in boxes or 'mdat' in boxes)


def finish_mp4(path: str, audio: Tuple[str, ...], with_audio: bool) -> bool:
    """Rewrite the fragmented recording as a plain MP4 with its index at the front (what
    Discord and browsers play inline). Copies the streams, no re-encode. On failure the
    fragmented file stays, which still plays."""
    tool = gst_tool('gst-launch-1.0')
    part = path + '.part'
    args = [tool, '-q', 'filesrc', f'location={path}', '!', 'qtdemux', 'name=d',
            'mp4mux', 'name=m', 'faststart=true', '!', 'filesink', f'location={part}',
            'd.video_0', '!', 'queue', '!', 'h264parse', '!', 'm.']
    if with_audio:
        args += ['d.audio_0', '!', 'queue', '!',
                 'opusparse' if audio[0] == 'opusenc' else 'aacparse', '!', 'm.']
    try:
        proc = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=FINISH_TIMEOUT)
        if proc.returncode == 0 and has_video(part) and 'moof' not in mp4_boxes(part):
            os.replace(part, path)
            return True
        log.warning("could not finish %s: %s", path,
                    proc.stderr.decode('utf-8', 'replace').strip()[-400:])
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("could not finish %s: %s", path, exc)
    try:
        os.remove(part)
    except OSError:
        pass
    return False


def audio_sources(mic: bool, sound: bool) -> List[List[str]]:
    """PipeWire, through its PulseAudio side: the default microphone, and what the
    speakers play (the default output's monitor). provide-clock=false keeps an idle/suspended
    audio sink from hijacking or stalling the pipeline clock."""
    sources = []
    if sound:
        sink = ''
        if shutil.which('pactl'):
            try:
                sink = subprocess.run(['pactl', 'get-default-sink'], capture_output=True,
                                      text=True, timeout=5).stdout.strip()
            except (OSError, subprocess.SubprocessError):
                pass
        sources.append(['pulsesrc', f'device={sink}.monitor' if sink else 'device=@DEFAULT_MONITOR@',
                        'do-timestamp=true', 'provide-clock=false', 'buffer-time=200000'])
    if mic:
        sources.append(['pulsesrc', 'do-timestamp=true', 'provide-clock=false',
                        'buffer-time=200000'])
    return sources


# ─── Portal ───────────────────────────────────────────────────

class PortalStream(NamedTuple):
    fd: int
    node: int
    props: Dict[str, Any]
    session: str
    restore_token: Optional[str]


def name_screen(name: str):
    """Tell /usr/libexec/spark-screen-pick which screen this request is for."""
    folder = os.path.join(os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}',
                          APP_SLUG)
    try:
        os.makedirs(folder, mode=0o700, exist_ok=True)
        path = os.path.join(folder, 'screen')
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, 'w', encoding='utf-8') as fh:
            fh.write(name + '\n')
        os.replace(tmp, path)
    except OSError as exc:
        log.warning("could not name the screen for the portal chooser: %s", exc)


class ScreenCastPortal:
    """org.freedesktop.portal.ScreenCast over D-Bus, through PyGObject's Gio.

    Blocking: run start() on a worker thread. Each request answers with a Response signal
    on a Request object, so the thread iterates its own GLib main context while waiting.
    """

    def __init__(self):
        try:
            import gi
            gi.require_version('Gio', '2.0')
            from gi.repository import Gio, GLib
        except (ImportError, ValueError) as exc:
            raise RecordError(t('rec.no_gi')) from exc
        self.Gio, self.GLib = Gio, GLib
        self._cancellable = Gio.Cancellable()
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, self._cancellable)
        except Exception as exc:                    # noqa: BLE001 - GLib.Error
            raise RecordError(t('rec.no_bus', error=exc)) from exc
        self.sender = self.bus.get_unique_name()[1:].replace('.', '_')
        self.session: Optional[str] = None
        self.cancelled = False

    def _call(self, method: str, params, reply: Optional[str] = None,
              interface: str = SCREENCAST, path: str = PORTAL_PATH,
              cancellable=None):
        GLib = self.GLib
        return self.bus.call_sync(PORTAL_BUS, path, interface, method, params,
                                  GLib.VariantType(reply) if reply else None,
                                  self.Gio.DBusCallFlags.NONE, DBUS_CALL_TIMEOUT_MS,
                                  self._cancellable if cancellable is None else cancellable)

    def _property(self, name: str, default):
        try:
            value = self._call('Get', self.GLib.Variant('(ss)', (SCREENCAST, name)), '(v)',
                               interface='org.freedesktop.DBus.Properties')
            return value.unpack()[0]
        except Exception:                           # noqa: BLE001 - old portal
            return default

    def _request(self, method: str, build: Callable[[str], Any]) -> Dict[str, Any]:
        GLib, Gio = self.GLib, self.Gio
        token = 'sparksnip_' + secrets.token_hex(6)
        path = f'{PORTAL_PATH}/request/{self.sender}/{token}'
        context = GLib.MainContext.new()
        context.push_thread_default()
        box: Dict[str, Any] = {}

        def on_response(_conn, _sender, _path, _iface, _signal, params, *_):
            box['response'] = params.unpack()

        try:
            sub = self.bus.signal_subscribe(PORTAL_BUS, 'org.freedesktop.portal.Request',
                                            'Response', path, None,
                                            Gio.DBusSignalFlags.NONE, on_response)
            try:
                self._call(method, build(token))
                deadline = time.monotonic() + PORTAL_TIMEOUT
                while 'response' not in box:
                    if self.cancelled:
                        raise RecordCancelled("cancelled")
                    if time.monotonic() > deadline:
                        raise RecordError(t('rec.no_answer'))
                    if not context.iteration(False):
                        time.sleep(0.02)
            finally:
                self.bus.signal_unsubscribe(sub)
        except RecordError:
            raise
        except Exception as exc:                    # noqa: BLE001 - GLib.Error from D-Bus
            if self.cancelled:
                raise RecordCancelled("cancelled") from exc
            raise RecordError(t('rec.portal', error=exc)) from exc
        finally:
            context.pop_thread_default()
        code, results = box['response']
        if code == 1:
            raise RecordCancelled(t('rec.declined'))
        if code != 0:
            raise RecordError(t('rec.refused'))
        return results

    def start(self, restore_token: Optional[str]) -> PortalStream:
        GLib = self.GLib
        version = self._property('version', 1)
        cursors = self._property('AvailableCursorModes', 1)
        log.info("ScreenCast portal version=%s cursor modes=%s", version, cursors)

        def v(kind, value):
            return GLib.Variant(kind, value)

        session_token = 'sparksnip_' + secrets.token_hex(6)
        created = self._request('CreateSession', lambda t: v('(a{sv})', (
            {'handle_token': v('s', t), 'session_handle_token': v('s', session_token)},)))
        self.session = str(created['session_handle'])

        def select(token: str):
            options = {'handle_token': v('s', token), 'types': v('u', 1),       # monitors
                       'multiple': v('b', False)}
            if cursors & 2:
                options['cursor_mode'] = v('u', 2)                            # embedded
            # No persist_mode: a restored session skips the chooser, and the
            # chooser is what puts the screen picked in Snip on the stream.
            return v('(oa{sv})', (self.session, options))

        self._request('SelectSources', select)
        started = self._request('Start', lambda t: v('(osa{sv})', (
            self.session, '', {'handle_token': v('s', t)})))
        streams = started.get('streams') or []
        if not streams:
            raise RecordError(t('rec.no_screen'))
        node, props = streams[0]
        result, fds = self.bus.call_with_unix_fd_list_sync(
            PORTAL_BUS, PORTAL_PATH, SCREENCAST, 'OpenPipeWireRemote',
            v('(oa{sv})', (self.session, {})), GLib.VariantType('(h)'),
            self.Gio.DBusCallFlags.NONE, DBUS_CALL_TIMEOUT_MS, None, self._cancellable)
        fd = fds.get(result.unpack()[0])
        if fd < 0:
            raise RecordError(t('rec.no_screen'))
        log.info("portal stream node=%s props=%s", node, props)
        return PortalStream(fd, int(node), dict(props), self.session,
                            started.get('restore_token'))

    def close(self):
        self.cancelled = True
        try:
            self._cancellable.cancel()
        except Exception:                           # noqa: BLE001
            pass
        session, self.session = self.session, None
        if session:
            try:
                # Pass a fresh non-cancelled cancellable so Close still runs after cancel().
                self._call('Close', None, interface='org.freedesktop.portal.Session',
                           path=session, cancellable=self.Gio.Cancellable())
            except Exception:                       # noqa: BLE001 - already gone
                pass


def stream_matches(monitor: Monitor, props: Dict[str, Any]) -> bool:
    """Did the user share the monitor they picked the area on?

    The portal reports position and size in logical pixels; the X server under XWayland
    may report physical ones, so compare after scaling by the width ratio.
    """
    size, position = props.get('size'), props.get('position')
    if not size or not position or not size[0] or not size[1]:
        return True                               # nothing to compare; trust the user
    scale = monitor.w / size[0]
    if abs(size[1] * scale - monitor.h) > 2:
        return False
    return abs(position[0] * scale - monitor.x) <= 2 and abs(position[1] * scale - monitor.y) <= 2


def _attempt_plan(encoders: List[Encoder]) -> List[Tuple[Encoder, bool]]:
    """Ordered (encoder, dmabuf) attempts: try DMABuf first for GPU encoders, then SHM for the
    same GPU encoder, then fall through to software encoders."""
    plan: List[Tuple[Encoder, bool]] = []
    for enc in encoders:
        if enc.gpu:
            plan.append((enc, True))
            plan.append((enc, False))
        else:
            plan.append((enc, False))
    return plan


def _reap(process: Optional[subprocess.Popen]) -> None:
    """Kill and reap a stalled GStreamer process with a bounded wait."""
    if process is None:
        return
    try:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=KILL_WAIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        pass


# ─── A recording ──────────────────────────────────────────────

class Recording:
    """One recording, from the portal request to the finished file.

    Every method runs on the Tk thread except the portal handshake and stop finalization,
    which run on worker threads. All state transitions and FD ownership are synchronized
    through self._lock.
    """

    def __init__(self, monitor: Monitor, region: Box, out_path_stem: str,
                 mic: bool, sound: bool, restore_token: Optional[str],
                 preferred: Optional[str] = None):
        self.monitor, self.region = monitor, region
        self.crop = crop_for(region, monitor)
        self.stem, self.mic, self.sound = out_path_stem, mic, sound
        self.restore_token = restore_token
        self.portal: Optional[ScreenCastPortal] = None
        self.stream: Optional[PortalStream] = None
        self._stream_fd: Optional[int] = None
        self.process: Optional[subprocess.Popen] = None
        self.encoders = available_encoders()
        if preferred:
            self.encoders.sort(key=lambda e: e.element != preferred)
        self._attempts: List[Tuple[Encoder, bool]] = _attempt_plan(self.encoders)
        self.encoder: Optional[Encoder] = None
        self.using_dmabuf = False
        self.audio: Tuple[str, ...] = OPUS
        self.with_audio = False
        self.path = ''
        self.state = 'idle'       # idle, asking, starting, recording, stopping, done, failed, cancelled
        self.error = ''
        self.new_token: Optional[str] = None
        self.started_at = 0.0
        self.launched_at = 0.0
        self.duration = 0.0
        self._stderr: List[str] = []
        self._stop_callbacks: List[Callable[[], None]] = []
        self._lock = threading.Lock()

    # start
    def begin(self):
        if not gst_tool('gst-launch-1.0'):
            raise RecordError(t('rec.no_gst'))
        if not self._attempts:
            raise RecordError(t('rec.no_encoder'))
        name_screen(self.monitor.name)
        self.portal = ScreenCastPortal()
        with self._lock:
            self.state = 'asking'
        threading.Thread(target=self._ask, daemon=True).start()

    def _ask(self):
        try:
            stream = self.portal.start(self.restore_token)
        except RecordCancelled as exc:
            self._fail(str(exc), cancelled=True)
            return
        except RecordError as exc:
            self._fail(str(exc))
            return
        with self._lock:
            if self.state != 'asking':          # stopped while the dialog was open
                fd = stream.fd
            else:
                self.stream = stream
                self._stream_fd = stream.fd
                self.new_token = stream.restore_token
                self.state = 'starting'
                return
        try:
            os.close(fd)
        except OSError:
            pass

    def _fail(self, message: str, cancelled: bool = False):
        with self._lock:
            self.error = message
            self.state = 'cancelled' if cancelled else 'failed'
        log.warning("recording failed: %s", message)
        self._cleanup()

    def _stream_needs_scale(self) -> bool:
        if not self.stream:
            return True
        size = self.stream.props.get('size')
        if size and len(size) == 2 and size[0] == self.crop.frame_w and size[1] == self.crop.frame_h:
            return False
        return True

    def _launch(self) -> bool:
        with self._lock:
            if self.state not in ('starting', 'recording') or not self._attempts or self._stream_fd is None:
                return False
            encoder, dmabuf = self._attempts.pop(0)
            fd = self._stream_fd
            node = self.stream.node
            scale = self._stream_needs_scale()
            self.encoder = encoder
            self.using_dmabuf = dmabuf
            self.path = f"{self.stem}.{encoder.extension}"
            self.audio = audio_codec(encoder)
        sources = audio_sources(self.mic, self.sound)
        self.with_audio = bool(sources)
        source = portal_source(fd, node, dmabuf=dmabuf, fps=FPS)
        args = [gst_tool('gst-launch-1.0'), '-e', '-q',
                *build_pipeline(source, self.crop, encoder, sources, self.path,
                                self.audio, dmabuf=dmabuf, scale=scale, live=True)]
        mode = 'dmabuf' if dmabuf else 'shm'
        log.info("recording with %s (%s): %s", encoder.element, mode, ' '.join(args))
        self._stderr = []
        # warnings on stderr too, so a stop that hangs leaves a reason in the log
        env = dict(os.environ, GST_DEBUG=os.environ.get('GST_DEBUG', '2'), GST_DEBUG_NO_COLOR='1')
        try:
            proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.PIPE, pass_fds=(fd,), env=env)
        except OSError as exc:
            log.warning("could not start gst-launch with %s: %s", encoder.element, exc)
            self._fail(t('rec.stopped', detail=str(exc)))
            return False
        with self._lock:
            if self.state not in ('starting', 'recording'):
                # Cancelled while Popen was starting
                threading.Thread(target=_reap, args=(proc,), daemon=True).start()
                return False
            self.process = proc
            self.launched_at = time.monotonic()
            if not self.started_at:
                self.started_at = self.launched_at
            self.state = 'recording'
        threading.Thread(target=self._drain, args=(proc,), daemon=True).start()
        return True

    def _drain(self, process: subprocess.Popen):
        if process.stderr is None:
            return
        for line in process.stderr:
            text = line.decode('utf-8', 'replace').rstrip()
            if text:
                self._stderr = (self._stderr + [text])[-20:]

    def _has_fallback(self) -> bool:
        with self._lock:
            return bool(self._attempts and self._stream_fd is not None)

    # called every few hundred ms from the Tk thread
    def poll(self) -> str:
        with self._lock:
            state = self.state
            process = self.process
        if state == 'starting':
            if self.stream and not stream_matches(self.monitor, self.stream.props):
                self._fail(t('rec.other_screen', screen=self.monitor.name))
                return self.state
            self._launch()
        elif state == 'recording' and process is not None and process.poll() is None:
            if time.monotonic() - self.launched_at > NO_FRAMES_AFTER and self._written() == 0:
                # the stream is open but nothing was written: try the next mode/encoder
                # (e.g. DMABuf -> SHM) before giving up
                log.warning("no frame from the screen after %ss (%s, %s); stopping. Last output:\n%s",
                            NO_FRAMES_AFTER, self.encoder.element if self.encoder else '?',
                            'dmabuf' if self.using_dmabuf else 'shm',
                            '\n'.join(self._stderr) or '(none)')
                if self._has_fallback():
                    _reap(process)
                    self._remove_partial()
                    self._launch()
                    return self.state
                with self._lock:
                    if self.state != 'recording':
                        return self.state
                    self.state = 'stopping'
                _reap(process)
                self._remove_partial()
                self._fail(t('rec.no_frames'))
        elif state == 'recording' and process is not None:
            early = (time.monotonic() - self.launched_at < EARLY_EXIT) or self._written() == 0
            detail = self._reason() or f"exit {process.returncode}"
            log.warning("gst-launch with %s (%s) exited: %s",
                        self.encoder.element if self.encoder else '?',
                        'dmabuf' if self.using_dmabuf else 'shm', detail)
            self._remove_partial()
            if early and self._has_fallback():
                self._launch()                     # that mode/encoder can't run here; next one
            else:
                self._fail(t('rec.stopped', detail=detail))
        return self.state

    def elapsed(self) -> float:
        return time.monotonic() - self.started_at if self.started_at else 0.0

    # stop
    def stop(self, done: Callable[[], None]):
        """Ask GStreamer to finish the file (EOS on SIGINT, thanks to -e), then call done
        on a worker thread; the caller polls the state."""
        with self._lock:
            if self.state in ('asking', 'starting'):
                self.state = 'cancelled'
                self.error = 'cancelled'
                if self.portal:
                    self.portal.cancelled = True
                threading.Thread(target=lambda: (self._cleanup(), done()), daemon=True).start()
                return
            if self.state == 'stopping':
                self._stop_callbacks.append(done)
                return
            if self.state != 'recording':
                threading.Thread(target=done, daemon=True).start()
                return
            self.state = 'stopping'
            self._stop_callbacks.append(done)
            process = self.process
        self.duration = self.elapsed()

        def finish():
            try:
                if process is not None:
                    process.send_signal(signal.SIGINT)
                    process.wait(timeout=STOP_TIMEOUT)
            except subprocess.TimeoutExpired:
                log.warning("gst-launch did not finish in %ss; killing it. Last output:\n%s",
                            STOP_TIMEOUT, '\n'.join(self._stderr[-20:]) or '(none)')
                _reap(process)
            except OSError:
                pass
            # a killed recording keeps every fragment written; finishing makes it a plain MP4
            ok = has_video(self.path)
            if ok and self.path.endswith('.mp4'):
                finish_mp4(self.path, self.audio, self.with_audio)
            if not ok:
                log.warning("no video in %s. Last output:\n%s", self.path,
                            '\n'.join(self._stderr) or '(none)')
                error = t('rec.no_frames') if self._written() == 0 else t('rec.empty')
                self._remove_partial()
            with self._lock:
                self.state = 'done' if ok else 'failed'
                if not ok:
                    self.error = error
                callbacks = list(self._stop_callbacks)
                self._stop_callbacks.clear()
            self._cleanup()
            for cb in callbacks:
                cb()

        threading.Thread(target=finish, daemon=True).start()

    def _written(self) -> int:
        try:
            return os.path.getsize(self.path) if self.path else 0
        except OSError:
            return 0

    def _reason(self) -> str:
        """The line of GStreamer's output that says why it stopped: its last error, not
        the last warning (drivers print harmless warnings all the time)."""
        for line in reversed(self._stderr):
            if 'ERROR' in line:
                return line
        return self._stderr[-1] if self._stderr else ''

    def _remove_partial(self):
        try:
            if self.path and os.path.isfile(self.path):
                os.remove(self.path)
        except OSError:
            pass

    def _cleanup(self):
        with self._lock:
            portal, self.portal = self.portal, None
            fd, self._stream_fd = self._stream_fd, None
        if portal:
            portal.close()
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass


def pid_file() -> str:
    from .core import runtime_dir
    return os.path.join(runtime_dir(), f'{APP_SLUG}-recording.pid')


def process_start(pid: int, proc: str = '/proc') -> Optional[str]:
    """When a process started (clock ticks since boot), which tells a reused PID apart."""
    try:
        with open(f'{proc}/{pid}/stat', 'rb') as f:
            data = f.read()
        return data[data.rfind(b')') + 2:].split()[19].decode()
    except (OSError, IndexError):
        return None


def pid_file_text(pid: int, proc: str = '/proc') -> str:
    return f"{pid} {process_start(pid, proc) or ''}".strip()


def running_recorder(path: Optional[str] = None, proc: str = '/proc') -> Optional[int]:
    """The pid of a Spark Snip that is recording right now, if any. The file holds the pid
    and its start time: a file left by a crash names a PID that may belong to another program
    by now, and SIGUSR1 would end that program."""
    try:
        with open(path or pid_file(), encoding='ascii') as f:
            fields = f.read().split()
        pid = int(fields[0])
    except (OSError, ValueError, IndexError):
        return None
    if len(fields) < 2 or process_start(pid, proc) != fields[1]:
        return None
    try:
        with open(f'{proc}/{pid}/cmdline', 'rb') as f:
            if b'spark' not in f.read().lower():
                return None
    except OSError:
        return None
    return pid


def self_test_encode(seconds: float = 1.5) -> Dict[str, Any]:
    """Encode a test pattern and a tone with every available encoder, to prove the
    GStreamer chain works on this system. Needs no display or portal."""
    import tempfile
    report: Dict[str, Any] = {'gst_launch': gst_tool('gst-launch-1.0')}
    missing = [e for e in REQUIRED_ELEMENTS if not element_exists(e)]
    report['missing_elements'] = missing
    report['live_elements'] = {e: element_exists(e) for e in LIVE_ELEMENTS}
    report['encoders'] = {}
    if not report['gst_launch']:
        report['passed'] = False
        return report
    frames, buffers = int(seconds * FPS), int(seconds * 48000 / 1024)
    crop = Crop(640, 360, 100, 60, 320, 180)
    for encoder in available_encoders():
        folder = tempfile.mkdtemp(prefix=f'{APP_SLUG}-test-')
        path = os.path.join(folder, f'test.{encoder.extension}')
        args = [gst_tool('gst-launch-1.0'), '-e', '-q', *build_pipeline(
            ['videotestsrc', f'num-buffers={frames}', 'pattern=smpte'], crop, encoder,
            [['audiotestsrc', f'num-buffers={buffers}', 'samplesperbuffer=1024']], path,
            audio_codec(encoder), dmabuf=False, scale=True, live=False)]
        try:
            proc = subprocess.run(args, capture_output=True, timeout=60)
            ok = proc.returncode == 0 and os.path.isfile(path) and os.path.getsize(path) > 1000
            if ok and encoder.extension == 'mp4':
                ok = finish_mp4(path, audio_codec(encoder), True)
            entry: Dict[str, Any] = {'passed': ok, 'bytes': os.path.getsize(path)
                                     if os.path.isfile(path) else 0}
            if not ok:
                entry['error'] = proc.stderr.decode('utf-8', 'replace').strip()[-400:]
        except (OSError, subprocess.SubprocessError) as exc:
            entry = {'passed': False, 'error': str(exc)}
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        report['encoders'][encoder.element] = entry
    # the GPU encoder can't work in a build container; one software encoder must
    report['passed'] = (not missing and any(entry['passed'] for name, entry in
                                            report['encoders'].items() if name != 'vah264enc'))
    return report
