"""The SparkOS bot on the sign-in screen: one blow of the hammer, drawn with cairo from the same
shapes as branding/sparkos-bot-animated.svg (the SVG is the source of the art and the timing).

It costs nothing while it rests. A blow lasts about a second and a quarter and is drawn at 20
frames a second; between blows no frame is drawn at all. With animations off (reduced motion) it
is a still picture of the moment of the blow and nothing ever moves.

The timeline (`pose`) is plain Python so it can be tested without a display; `draw` needs only
pycairo; `build_widget` needs GTK and is imported by the greeter when it makes the window."""

import math

MINT, GOLD, MAGENTA, CYAN = '#9be8b8', '#f4c95d', '#ff2e88', '#22d8ff'
INK, PANEL, PANEL2 = '#0a0919', '#141233', '#1b1948'
PAPER, HANDLE = '#f1efff', '#b3b0d2'
GLOW_COLD, GLOW_HOT, GLOW_WARM = '#f0a671', '#ffe9a8', GOLD

RAISED = 105.0                 # hammer arm angle, degrees: held up, ready
FPS = 20

# Seconds. A blow starts with the hammer raised, drops, lands, rebounds, and is lifted again.
DROP = 0.25
BLOW_LENGTH = 1.3              # the whole ambient blow, hammer back up at the end
FINAL_LENGTH = 0.55            # the sign-in blow: drop, land, hold; no lift, the screen closes
LIFT_FROM = 0.6


def _mix(a, b, f):
    f = max(0.0, min(1.0, f))
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return '#%02x%02x%02x' % tuple(round(x + (y - x) * f) for x, y in zip(ca, cb))


def still():
    """The moment of the blow: what reduced motion shows, and the first frame of a blow."""
    return {'arm': 0.0, 'spark': 1.0, 'spark_scale': 1.0, 'slip': False, 'glow': GLOW_HOT}


def rest():
    """Hammer raised, nothing flying: the bot waiting."""
    return {'arm': RAISED, 'spark': 0.0, 'spark_scale': 0.4, 'slip': False, 'glow': GLOW_COLD}


def pose(t, final=False):
    """What the bot looks like t seconds into a blow. `final` is the heavy blow at sign-in:
    bigger sparks and a longer slip, and the hammer stays down."""
    if t < 0:
        return rest()
    arm = RAISED
    if t < DROP:
        f = t / DROP
        arm = RAISED * (1 - f * f)                       # speeds up into the anvil
    elif t < DROP + 0.05:
        arm = 12.0 * (t - DROP) / 0.05                   # rebound
    elif t < DROP + 0.10:
        arm = 12.0 * (1 - (t - DROP - 0.05) / 0.05)
    else:
        arm = 0.0
    if not final and t > LIFT_FROM:
        f = min(1.0, (t - LIFT_FROM) / (BLOW_LENGTH - LIFT_FROM))
        arm = RAISED * (0.5 - 0.5 * math.cos(math.pi * f))   # eased lift back up
    since = t - DROP                                      # seconds since the hammer landed
    spark, scale = 0.0, 0.4
    span = 0.45 if final else 0.3
    if 0 <= since < span:
        f = since / span
        spark = 1.0 - f
        scale = (0.8 + 0.9 * f) if final else (0.6 + 0.7 * f)
    slip_for = 0.22 if final else 0.12
    glow = GLOW_COLD
    if since >= 0:
        glow = _mix(GLOW_HOT, GLOW_WARM if not final else GLOW_COLD, since / 0.5)
    else:
        glow = _mix(GLOW_COLD, GLOW_HOT, 0.0)
    return {'arm': arm, 'spark': spark, 'spark_scale': scale,
            'slip': 0 <= since < slip_for, 'glow': glow}


def _rgb(hex_color):
    return tuple(int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))


def _round_rect(cr, x, y, w, h, r):
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def _shape(cr, fill, stroke, width, tint, build):
    build()
    if fill:
        cr.set_source_rgb(*_rgb(tint or fill))
        if stroke:
            cr.fill_preserve()
        else:
            cr.fill()
    if stroke:
        cr.set_source_rgb(*_rgb(tint or stroke))
        cr.set_line_width(width)
        cr.stroke()


def _line(cr, x1, y1, x2, y2, color, width, cap='butt'):
    cr.set_source_rgb(*_rgb(color))
    cr.set_line_width(width)
    import cairo
    cr.set_line_cap(cairo.LINE_CAP_SQUARE if cap == 'square' else cairo.LINE_CAP_BUTT)
    cr.move_to(x1, y1)
    cr.line_to(x2, y2)
    cr.stroke()


def _bot(cr, p, tint=None):
    """The bot in the SVG's 160 x 160 space. `tint` paints the whole silhouette one colour."""
    def c(color):
        return tint or color
    _line(cr, 116, 26, 116, 16, c(MINT), 2.5)
    _shape(cr, c(GOLD), None, 0, None, lambda: cr.rectangle(113, 10, 6, 6))
    _shape(cr, c(PANEL), c(MINT), 2.5, None, lambda: _round_rect(cr, 96, 26, 40, 30, 3))
    _shape(cr, c(MINT), None, 0, None, lambda: _round_rect(cr, 101, 35, 30, 11, 2))
    _shape(cr, c(INK), None, 0, None, lambda: cr.rectangle(108, 38.5, 5, 4))
    _shape(cr, c(INK), None, 0, None, lambda: cr.rectangle(120, 38.5, 5, 4))
    _shape(cr, c(PANEL2), c(MINT), 2, None, lambda: cr.rectangle(110, 56, 12, 5))
    _shape(cr, c(PANEL), c(MINT), 2.5, None, lambda: _round_rect(cr, 100, 61, 32, 44, 3))
    cr.set_source_rgb(*_rgb(c(MINT)))
    cr.set_line_width(2)
    cr.move_to(121, 70)
    for x, y in ((112, 70), (109, 76), (121, 80), (118, 87), (109, 87)):
        cr.line_to(x, y)
    cr.stroke()
    cr.save()                                              # the arm swings about the shoulder
    cr.translate(100, 67)
    cr.rotate(math.radians(p['arm']))
    cr.translate(-100, -67)
    _line(cr, 100, 67, 91, 84, c(MINT), 6, 'square')
    _line(cr, 91, 85, 78, 90, c(HANDLE), 3.5)
    _shape(cr, c(PAPER), c(MINT), 1.5, None, lambda: _round_rect(cr, 66, 82, 12, 18, 1.5))
    cr.restore()
    _shape(cr, c(p['glow']), None, 0, None, lambda: cr.rectangle(52, 101, 40, 5))

    def anvil():
        cr.move_to(22, 112)
        for x, y in ((40, 106), (128, 106), (128, 120), (110, 124), (104, 136), (122, 148),
                     (122, 152), (58, 152), (58, 148), (76, 136), (70, 124), (46, 124)):
            cr.line_to(x, y)
        cr.close_path()
    _shape(cr, c(PANEL2), c(MINT), 2.5, None, anvil)


def _sparks(cr, alpha, scale):
    cr.save()
    cr.translate(72, 100)                                  # the burst grows out of the strike
    cr.scale(scale, scale)
    cr.translate(-72, -100)
    for dx, lines, dots in (
            (-8, (((72, 98, 60, 90), GOLD), ((73, 95, 66, 83), MAGENTA), ((70, 100, 55, 99), CYAN)),
             ((57, 83, 3, GOLD), (63, 78, 2.5, MAGENTA))),
            (-20, (((100, 98, 112, 90), GOLD), ((99, 95, 106, 83), CYAN), ((102, 100, 117, 99), MAGENTA)),
             ((109, 80, 3, MINT), (113, 86, 2.5, GOLD)))):
        for (x1, y1, x2, y2), color in lines:
            cr.set_source_rgba(*_rgb(color), alpha)
            cr.set_line_width(2.2)
            cr.move_to(x1 + dx, y1)
            cr.line_to(x2 + dx, y2)
            cr.stroke()
        for x, y, size, color in dots:
            cr.set_source_rgba(*_rgb(color), alpha)
            cr.rectangle(x + dx, y, size, size)
            cr.fill()
    cr.restore()


def draw(cr, width, height, p):
    """Paint the bot centred in width x height. p is a pose() dict."""
    side = min(width, height)
    cr.save()
    cr.translate((width - side) / 2, (height - side) / 2)
    cr.scale(side / 160, side / 160)
    if p['slip']:                                          # the house glitch, behind the bot
        for dx, color in ((-4, MAGENTA), (4, CYAN)):
            cr.save()
            cr.translate(dx, 0)
            cr.push_group()
            _bot(cr, p, tint=color)
            cr.pop_group_to_source()
            cr.paint_with_alpha(0.85)
            cr.restore()
    _bot(cr, p)
    if p['spark'] > 0:
        _sparks(cr, p['spark'], p['spark_scale'])
    cr.restore()


def build_widget(animated, size=256):
    """A Gtk.DrawingArea showing the bot. The returned object has .blow() (one ambient blow),
    .final(done) (the sign-in blow, then done() is called) and .stop(). With animated False it
    shows the still picture and blow()/final() do not move it (final calls done at once)."""
    import cairo  # noqa: F401  (ImportError here: the greeter goes on without the bot)
    from gi.repository import GLib, Gtk

    class Bot(Gtk.DrawingArea):
        def __init__(self):
            super().__init__()
            self.set_content_width(size)
            self.set_content_height(size)
            self.set_halign(Gtk.Align.CENTER)
            self.pose = still() if not animated else rest()
            self._timer = None
            self._started = 0.0
            self._final = False
            self._done = None
            self._ambient = None
            self.set_draw_func(self._draw)

        def _draw(self, _area, cr, width, height):
            draw(cr, width, height, self.pose)

        def _clock(self):
            return GLib.get_monotonic_time() / 1e6

        def _run(self, final=False, done=None):
            if not animated:
                if done:
                    done()
                return
            self.stop_frames()
            self._final, self._done, self._started = final, done, self._clock()
            self._step()
            self._timer = GLib.timeout_add(int(1000 / FPS), self._step)

        def _step(self):
            t = self._clock() - self._started
            length = FINAL_LENGTH if self._final else BLOW_LENGTH
            self.pose = pose(min(t, length), final=self._final)
            if t >= length:
                self._timer = None
                self.queue_draw()
                done, self._done = self._done, None
                if done:
                    done()
                return False
            self.queue_draw()
            return True

        def stop_frames(self):
            if self._timer:
                GLib.source_remove(self._timer)
                self._timer = None

        def blow(self):
            if animated and not self._final:
                self._run()

        def final(self, done=None):
            self.stop_ambient()
            self._run(final=True, done=done)

        def stop_ambient(self):
            if self._ambient:
                GLib.source_remove(self._ambient)
                self._ambient = None

        def every(self, seconds, first=0.4):
            """Blow once after `first` seconds, then every `seconds` seconds. Nothing is drawn
            in between."""
            if not animated:
                return
            self.stop_ambient()
            GLib.timeout_add(int(first * 1000), self._first, seconds)

        def _first(self, seconds):
            self.blow()
            self._ambient = GLib.timeout_add_seconds(seconds, lambda: self.blow() or True)
            return False

        def stop(self):
            self.stop_frames()
            self.stop_ambient()

    return Bot()
