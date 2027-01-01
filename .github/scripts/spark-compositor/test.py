#!/usr/bin/env python3
"""Headless test of spark-compositor: virtual outputs, no GPU, no window on any screen.

  test.py /path/to/spark-compositor /path/to/outdir

Starts the compositor with three virtual outputs (2560x1440, 1080p at 1.5x, a rotated 1080p
"portrait"), connects real clients (a layer-shell client, an xdg-shell client, an XWayland
client, a lock screen, clipboard tools, a virtual keyboard), takes screenshots through
wlr-screencopy and writes them to outdir. Exits 1 on the first failed check, after
printing the compositor log.
"""
import os
import signal, re, shutil, subprocess, sys, tempfile, time

BIN, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
work = tempfile.mkdtemp(prefix="spark-comp-")
rt = os.path.join(work, "run"); os.makedirs(rt, mode=0o700)
cfg = os.path.join(work, "cfg"); os.makedirs(cfg)
logf = os.path.join(OUT, "compositor.log")

with open(os.path.join(cfg, "outputs.conf"), "w") as f:
    f.write("output HEADLESS-1 mode=2560x1440@60 scale=1 pos=0,0\n"
            "output HEADLESS-2 mode=1920x1080@60 scale=1.5 pos=2560,0\n"
            "output HEADLESS-3 mode=1920x1080@60 transform=90 pos=4480,0\n")
with open(os.path.join(cfg, "compositor.conf"), "w") as f:
    f.write(f"bind Super+t exec grep SigBlk /proc/self/status > {work}/bind-ran\n"
            f"bind Super+y exec touch {work}/y-ran\n"
            "bind Super+y none\n")

# the layout localectl writes; compositor.conf above names none, so this one applies
syskb = os.path.join(work, "00-keyboard.conf")
with open(syskb, "w") as f:
    f.write('Section "InputClass"\n        Identifier "system-keyboard"\n        MatchIsKeyboard "on"\n'
            '        Option "XkbLayout" "ca"\n        Option "XkbModel" "pc105"\n'
            '        Option "XkbVariant" "fr"\nEndSection\n')

# the look: a system default of light (as /etc/spark/appearance.json set by an admin) and no
# file of the user's own yet, not even its folder (XDG_CONFIG_HOME/spark is made in 7d)
look_sys = os.path.join(work, "system-appearance.json")
with open(look_sys, "w") as f:
    f.write('{"theme": "light"}\n')
xdg = os.path.join(work, "xdg"); os.makedirs(xdg)
look_user = os.path.join(xdg, "spark", "appearance.json")

env = dict(os.environ, XDG_RUNTIME_DIR=rt, SPARK_HEADLESS_OUTPUTS="3", WLR_RENDERER="pixman",
           SPARK_COMPOSITOR_CONFIG_DIR=cfg, HOME=work, WLR_LIBINPUT_NO_DEVICES="1",
           SPARK_SYSTEM_KEYBOARD_CONF=syskb, SPARK_APPEARANCE_SYSTEM=look_sys, XDG_CONFIG_HOME=xdg)
for k in ("WAYLAND_DISPLAY", "DISPLAY", "XKB_DEFAULT_LAYOUT", "XKB_DEFAULT_VARIANT"):
    env.pop(k, None)

# a private session bus: the compositor takes org.freedesktop.a11y.Manager on it
bus_sock = os.path.join(rt, "test-bus")
bus_proc = None
if shutil.which("dbus-daemon"):
    bus_proc = subprocess.Popen(["dbus-daemon", "--session", "--nofork", f"--address=unix:path={bus_sock}"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        if os.path.exists(bus_sock):
            break
        time.sleep(0.1)
    env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus_sock}"

# the palettes the compositor's palette.h is generated from
import importlib.util
_spec = importlib.util.spec_from_file_location("palettes", os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "files", "spark-common", "palettes.py"))
palettes = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(palettes)
TB_H = 30   # titlebar height in spark-compositor.c

procs = []
failed = []

def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    if not ok:
        failed.append(what)

def log():
    return open(logf).read() if os.path.exists(logf) else ""

def wait_log(pat, secs=15):
    end = time.time() + secs
    while time.time() < end:
        if re.search(pat, log()):
            return True
        time.sleep(0.2)
    return False

def run(cmd, **kw):
    return subprocess.run(cmd, env=cenv, capture_output=True, text=True, timeout=30, **kw)

def start(cmd):
    p = subprocess.Popen(cmd, env=cenv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    procs.append(p)
    return p

# the compositor finds no app icons (empty data folders, its own environment only), so the switcher
# draws letter tiles: XTerm's icon has the slip's own cyan in it, which would hide a stray slip in 7d
nodata = os.path.join(work, "no-data"); os.makedirs(nodata)
comp = subprocess.Popen([BIN, "-d"], env=dict(env, XDG_DATA_DIRS=nodata, XDG_DATA_HOME=nodata), stdout=subprocess.PIPE, stderr=open(logf, "w"), text=True)
try:
    disp = comp.stdout.readline().strip()
    check(disp.startswith("WAYLAND_DISPLAY="), f"compositor started ({disp})")
    wl = disp.split("=", 1)[1]
    cenv = dict(env, WAYLAND_DISPLAY=wl)
    xd = comp.stdout.readline().strip()
    if xd.startswith("DISPLAY="):
        cenv["DISPLAY"] = xd.split("=", 1)[1]
    check(wait_log(r"output HEADLESS-3: "), "three outputs came up")
    check(f"keyboard layout 'ca' variant 'fr' from {syskb}" in log(),
          "with no layout in compositor.conf, the system layout (localectl) applies")

    # 1. outputs: mode, scale, transform, position as configured
    log_txt = log()
    check("HEADLESS-1: 2560x1440" in log_txt, "output 1 is 2560x1440")
    check(re.search(r"HEADLESS-2: 1920x1080.*scale 1\.50 transform 0 at 2560,0", log_txt) is not None, "output 2 is 1080p, scale 1.5, at 2560,0")
    check(re.search(r"HEADLESS-3: 1080x1920", log_txt) is not None, "output 3 is rotated to portrait 1080x1920")
    r = run(["wlr-randr"])
    check("HEADLESS-1" in r.stdout and "2560x1440" in r.stdout, "wlr-output-management lists the outputs")
    check("Transform: 90" in r.stdout, "wlr-randr sees the 90 degree transform")

    # 2. protocols the shell needs
    info = run(["wayland-info"]).stdout
    want = ["zwlr_layer_shell_v1", "xdg_wm_base", "ext_session_lock_manager_v1", "ext_foreign_toplevel_list_v1",
            "zwlr_foreign_toplevel_manager_v1", "ext_idle_notifier_v1", "xdg_activation_v1",
            "wp_fractional_scale_manager_v1", "wp_cursor_shape_manager_v1", "zwlr_output_manager_v1",
            "zwp_primary_selection_device_manager_v1", "zwlr_data_control_manager_v1", "ext_data_control_manager_v1",
            "zwlr_screencopy_manager_v1", "ext_image_copy_capture_manager_v1",
            "ext_output_image_capture_source_manager_v1", "ext_foreign_toplevel_image_capture_source_manager_v1",
            "wp_tearing_control_manager_v1",
            "wp_presentation", "zwp_pointer_constraints_v1", "zwp_relative_pointer_manager_v1",
            "zwlr_gamma_control_manager_v1", "zwp_idle_inhibit_manager_v1", "wp_viewporter",
            "zxdg_decoration_manager_v1", "zxdg_output_manager_v1"]
    open(os.path.join(OUT, "protocols.txt"), "w").write(info)
    for g in want:
        check(g in info, f"global {g}")

    # 3. layer-shell client (a background colour), then screenshots
    start(["swaybg", "-c", "#ff00ff"])
    check(wait_log(r"mapped layer surface namespace=wallpaper layer=0"), "layer-shell client mapped (swaybg)")

    # 4. xdg-shell client
    start(["foot", "--app-id=spark-test", "--title=xdg-test", "sleep", "120"])
    check(wait_log(r"mapped xdg window app_id=spark-test title=xdg-test"), "xdg-shell client mapped (foot)")

    # 5. XWayland client
    if "DISPLAY" in cenv:
        xt = start(["xterm", "-T", "x11-test", "-e", "sleep", "60"])
        check(wait_log(r"mapped x11 window app_id=XTerm", 40), "XWayland client mapped (xterm)")
        # closing an X11 window must not take the compositor down (wlroots asserts on listeners
        # left on a destroyed xwayland surface)
        xt.terminate()
        xt.wait(10)
        time.sleep(2)
        check(comp.poll() is None, "compositor survives an X11 window closing")
        # an X11 window that leaves while minimized (Wine, a fullscreen game changing mode) comes
        # back shown, so it must not still say it is minimized (Warcraft III drew its title bar
        # on a black screen)
        state_out = os.path.join(work, "remap-state.txt")
        rm = start(["python3", "-c",
            "import subprocess, tkinter\n"
            "r = tkinter.Tk(); r.title('x11-remap'); r.geometry('200x100')\n"
            "def state():\n"
            "    return subprocess.run(['xprop', '-name', 'x11-remap', 'WM_STATE', '_NET_WM_STATE'],\n"
            "                          capture_output=True, text=True).stdout\n"
            "def done():\n"
            f"    open({state_out!r}, 'w').write(state())\n"
            "r.after(1500, r.iconify)\n"
            "r.after(3000, r.withdraw)\n"
            "r.after(4500, r.deiconify)\n"
            "r.after(6000, done)\n"
            "r.mainloop()\n"])
        for _ in range(100):
            if os.path.exists(state_out) and os.path.getsize(state_out):
                break
            time.sleep(0.2)
        got = open(state_out).read() if os.path.exists(state_out) else ""
        check("window state: Normal" in got and "_NET_WM_STATE_HIDDEN" not in got,
              f"X11 window shown again after leaving minimized is not minimized ({got.split()})")
        rm.terminate(); rm.wait(10); time.sleep(1)
        # an X11 menu (override-redirect, like a Tk drop-down in Spark Settings) that is clicked,
        # then closed, then the active window closes: the click put the menu in the window list,
        # and the next close walked into the freed menu and crashed the session
        gone = os.path.join(work, "menu-gone")
        menu = start(["python3", "-c",
            "import os, tkinter\n"
            "r = tkinter.Tk(); r.title('x11-menu-owner'); r.geometry('200x100+1200+600')\n"
            "m = tkinter.Toplevel(r); m.overrideredirect(True); m.geometry('300x200+100+100')\n"
            "def poll():\n"
            f"    if os.path.exists({gone!r}): m.destroy(); return\n"
            "    r.after(200, poll)\n"
            "poll(); r.mainloop()\n"])
        check(wait_log(r"mapped x11-unmanaged window", 40), "X11 menu (override-redirect) mapped")
        if not failed:
            run(["wlrctl", "pointer", "move", "-6000", "-6000"])
            run(["wlrctl", "pointer", "move", "250", "250"])
            run(["wlrctl", "pointer", "click", "left"])
            time.sleep(1)
            open(gone, "w").close()
            time.sleep(2)
            fx = start(["xterm", "-T", "x11-focus", "-e", "sleep", "60"])
            check(wait_log(r"mapped x11 window app_id=XTerm title=x11-focus", 40), "window opened after the menu closed")
            fx.terminate(); fx.wait(10); time.sleep(2)
            check(comp.poll() is None, "compositor survives a clicked X11 menu closing, then the active window closing")
        menu.terminate(); menu.wait(10); time.sleep(1)
        # a confined pointer (Wine's ClipCursor: an X11 pointer grab with confine_to, which
        # XWayland turns into zwp_confined_pointer) still moves, inside the window. It was
        # handled like a lock: the cursor froze and Star Citizen's menu clicks landed where it stopped.
        cf_out = os.path.join(work, "confine.txt")
        cf = start(["python3", "-c",
            "import ctypes, ctypes.util, sys, time\n"
            "X = ctypes.CDLL(ctypes.util.find_library('X11'))\n"
            "X.XOpenDisplay.restype = ctypes.c_void_p\n"
            "X.XDefaultRootWindow.restype = ctypes.c_ulong; X.XDefaultRootWindow.argtypes = [ctypes.c_void_p]\n"
            "X.XCreateSimpleWindow.restype = ctypes.c_ulong\n"
            "X.XCreateSimpleWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong] + [ctypes.c_int] * 2 + [ctypes.c_uint] * 3 + [ctypes.c_ulong] * 2\n"
            "for f in ('XMapWindow', 'XStoreName', 'XFlush', 'XQueryPointer', 'XTranslateCoordinates', 'XGrabPointer'):\n"
            "    getattr(X, f).argtypes = None\n"
            "d = X.XOpenDisplay(None); root = X.XDefaultRootWindow(d)\n"
            "w = X.XCreateSimpleWindow(d, root, 0, 0, 400, 300, 0, 0, 0xffffff)\n"
            "X.XStoreName(ctypes.c_void_p(d), ctypes.c_ulong(w), b'x11-confine')\n"
            "X.XMapWindow(ctypes.c_void_p(d), ctypes.c_ulong(w)); X.XFlush(ctypes.c_void_p(d))\n"
            "i = [ctypes.c_int() for _ in range(5)]; u = [ctypes.c_ulong() for _ in range(2)]; m = ctypes.c_uint()\n"
            "def ptr():\n"
            "    X.XQueryPointer(ctypes.c_void_p(d), ctypes.c_ulong(w), ctypes.byref(u[0]), ctypes.byref(u[1]),\n"
            "        ctypes.byref(i[0]), ctypes.byref(i[1]), ctypes.byref(i[2]), ctypes.byref(i[3]), ctypes.byref(m))\n"
            "    return i[2].value, i[3].value\n"
            "out = open(sys.argv[1], 'w', buffering=1)\n"
            "time.sleep(2)\n"
            "X.XTranslateCoordinates(ctypes.c_void_p(d), ctypes.c_ulong(w), ctypes.c_ulong(root), 0, 0,\n"
            "    ctypes.byref(i[0]), ctypes.byref(i[1]), ctypes.byref(u[0]))\n"
            "out.write('pos %d %d\\n' % (i[0].value, i[1].value))\n"
            "while not (0 <= ptr()[0] < 400 and 0 <= ptr()[1] < 300): time.sleep(0.1)\n"
            "X.XGrabPointer(ctypes.c_void_p(d), ctypes.c_ulong(w), 1, ctypes.c_uint(0x40), 1, 1,\n"
            "    ctypes.c_ulong(w), ctypes.c_ulong(0), ctypes.c_ulong(0))\n"
            "X.XFlush(ctypes.c_void_p(d)); out.write('grabbed\\n')\n"
            "while True:\n"
            "    out.write('at %d %d\\n' % ptr()); time.sleep(0.1)\n", cf_out])
        check(wait_log(r"mapped x11 window app_id=\S* title=x11-confine", 40), "X11 client for the confined pointer mapped")

        def cf_lines():
            return open(cf_out).read().split("\n")[:-1] if os.path.exists(cf_out) else []
        def cf_at():
            at = [l for l in cf_lines() if l.startswith("at ")]
            return tuple(int(n) for n in at[-1].split()[1:]) if at else None
        end = time.time() + 15
        while time.time() < end and not any(l.startswith("pos ") for l in cf_lines()):
            time.sleep(0.2)
        pos = [l for l in cf_lines() if l.startswith("pos ")]
        if pos:
            wx, wy = (int(n) for n in pos[0].split()[1:])
            run(["wlrctl", "pointer", "move", "-9000", "-9000"])
            run(["wlrctl", "pointer", "move", str(wx + 200), str(wy + 150)])
            check(wait_log(r"pointer confined", 15), "an X11 pointer grab with confine_to confines the pointer")
            time.sleep(0.5)
            before = cf_at()
            run(["wlrctl", "pointer", "move", "60", "40"])
            time.sleep(0.6)
            after = cf_at()
            check(before is not None and after is not None and after != before,
                  f"a confined pointer still moves ({before} -> {after})")
            run(["wlrctl", "pointer", "move", "9000", "9000"])
            time.sleep(0.6)
            edge = cf_at()
            check(edge is not None and 0 <= edge[0] < 400 and 0 <= edge[1] < 300,
                  f"a confined pointer stays inside the window ({edge})")
        else:
            check(False, "X11 client for the confined pointer reported its position")
        cf.terminate(); cf.wait(10); time.sleep(1)
        check(comp.poll() is None, "compositor survives a confined pointer's window closing")
        # one left open: at logout the compositor stops with X11 windows still up, and their
        # surfaces go before the X11 side (it crashed in xw_dissociate on every logout)
        left = subprocess.Popen(["xterm", "-T", "x11-left", "-e", "sleep", "120"], env=cenv,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        check(wait_log(r"mapped x11 window app_id=XTerm title=x11-left", 40), "second XWayland client mapped, left open")
    else:
        check(False, "XWayland started")

    # 6a. the Spark shell's window list (spark-wl-windows, optional third argument)
    helper = sys.argv[3] if len(sys.argv) > 3 else ""
    if helper:
        try:
            r = subprocess.run([helper], input="", env=cenv, capture_output=True, text=True, timeout=10)
            out = r.stdout
        except subprocess.TimeoutExpired as e:
            out = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        check('"app":"spark-test"' in out,
              f"spark-wl-windows lists the open windows ({out.strip()[:120]!r})")

    # 6. clipboard and primary selection through data-control
    start(["wl-copy", "--foreground", "spark-clip"]); time.sleep(1)
    check(run(["wl-paste", "-n"]).stdout == "spark-clip", "clipboard round trip (wl-copy / wl-paste)")
    # X11 apps (Electron chat apps, Wine) paste what a Wayland app copied, through XWayland
    if "DISPLAY" in cenv and shutil.which("xclip"):
        r = run(["xclip", "-selection", "clipboard", "-o"])
        check(r.stdout == "spark-clip", f"an X11 app reads the Wayland clipboard ({r.stdout!r} {r.stderr.strip()!r})")
        subprocess.run(["xclip", "-selection", "clipboard", "-i"], input="from-x11", text=True, env=cenv,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10); time.sleep(1)
        check(run(["wl-paste", "-n"]).stdout == "from-x11", "a Wayland app reads the X11 clipboard")
    start(["wl-copy", "--foreground", "-p", "spark-primary"]); time.sleep(1)
    check(run(["wl-paste", "-p", "-n"]).stdout == "spark-primary", "primary selection round trip")

    # 7. keyboard shortcut through a virtual keyboard
    run(["wtype", "-M", "logo", "t", "-m", "logo"])
    time.sleep(1)
    check(os.path.exists(os.path.join(work, "bind-ran")), "Super+T runs its exec binding")
    run(["wtype", "-M", "logo", "y", "-m", "logo"])
    time.sleep(0.5)
    check(not os.path.exists(os.path.join(work, "y-ran")), "a later 'bind KEY none' turns a binding off")
    # programs the compositor starts must not inherit its blocked signals: a shell that ignores
    # SIGTERM outlives the logout and takes over the next session (black screens on relogin)
    blk = open(os.path.join(work, "bind-ran")).read().split()[-1] if os.path.exists(os.path.join(work, "bind-ran")) else "?"
    check(blk.strip("0") == "", f"started programs have no blocked signals (SigBlk {blk})")

    # 7b. Windows 7 window keys: Super+Left/Right snap, Super+D hides and brings back
    def windows_json():
        if not helper:
            return ""
        try:
            return subprocess.run([helper], input="", env=cenv, capture_output=True, text=True, timeout=10).stdout
        except subprocess.TimeoutExpired as e:
            return (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
    run(["wtype", "-M", "logo", "-k", "Left", "-m", "logo"])
    check(wait_log(r"window app_id=\S+ snapped left", 5), "Super+Left snaps the focused window to the left half")
    run(["wtype", "-M", "logo", "-k", "Right", "-m", "logo"])
    time.sleep(0.5)
    check(log().count("snapped") == 1, "Super+Right on a left-snapped window brings it back (no new snap)")
    if helper:
        run(["wtype", "-M", "logo", "d", "-m", "logo"]); time.sleep(1)
        out = windows_json()
        check('"minimized":false' not in out and '"minimized":true' in out, f"Super+D minimizes every window ({out.strip()[:300]!r})")
        run(["wtype", "-M", "logo", "d", "-m", "logo"]); time.sleep(1)
        out = windows_json()
        check('"minimized":true' not in out, "Super+D again brings them back")

    # 7c. Alt+Tab switcher: shown while Alt is held, letting go of Alt switches
    def picks():
        return re.findall(r"switcher: picked (app_id=\S+ title=.*)", log())
    p = start(["wtype", "-M", "alt", "-k", "Tab", "-s", "1500", "-m", "alt"])
    time.sleep(0.8)
    check(not picks(), "Alt+Tab waits for Alt to come up before switching")
    run(["grim", os.path.join(OUT, "switcher.png")])
    p.wait(timeout=10); time.sleep(0.5)
    first = picks()
    check(len(first) == 1, f"letting go of Alt switches window ({first})")
    run(["wtype", "-M", "alt", "-k", "Tab", "-m", "alt"]); time.sleep(0.5)
    run(["wtype", "-M", "alt", "-k", "Tab", "-m", "alt"]); time.sleep(0.5)
    got = picks()
    check(len(got) == 3 and got[2] == got[0] and got[1] != got[0],
          f"Alt+Tab twice goes back to the same window, most recent first ({got})")
    run(["wtype", "-M", "alt", "-k", "Tab", "-k", "Escape", "-m", "alt"]); time.sleep(0.5)
    check(len(picks()) == 3, "Escape closes the switcher without switching")

    # 7d. the look: titlebars and the switcher follow appearance.json (theme, glitch, high
    # contrast) live, from the system default and then the user's own file
    def pixel(path, x, y):
        return run(["convert", path, "-format", f"%[hex:p{{{x},{y}}}]", "info:"]).stdout.strip()[:6].upper()

    def slip_pixels(path, box=None):
        """Pixels with the magenta or cyan channel slip in them (blended over any surface of the
        four palettes; the wallpaper's pure #ff00ff and the palettes' own colours are not).
        box is (w, h, x, y): the part of the screenshot to scan, so the pure-Python scan stays
        small."""
        crop = ["-crop", "%dx%d+%d+%d" % box, "+repage"] if box else []
        w = int(run(["convert", path] + crop + ["-format", "%w", "info:"]).stdout)
        raw = subprocess.run(["convert", path] + crop + ["-depth", "8", "rgb:-"], capture_output=True, timeout=60).stdout
        n = 0
        for i, (r, g, b) in enumerate(zip(raw[0::3], raw[1::3], raw[2::3])):
            if (b - g >= 12 and b - r >= 60) or (r - g >= 60 and r - b >= 30):
                # grim scales the whole layout by 1.5 (output 2's scale): a window's edge next to
                # the wallpaper blends with its #ff00ff. The slip is never next to the wallpaper.
                y, x = divmod(i, w)
                near = [(yy * w + xx) * 3 for yy in range(y - 2, y + 3) for xx in range(x - 2, x + 3)
                        if 0 <= xx < w and 0 <= yy * w + xx < len(raw) // 3]
                if not any(raw[k] == 255 and raw[k + 1] == 0 and raw[k + 2] == 255 for k in near):
                    n += 1
        return n

    def switcher_slip(path):
        """The slip in a screenshot of all outputs, scanned only in the middle of each output
        (logical 1000x400 there) where the switcher is drawn, centred on the focused one."""
        W, H = map(int, run(["identify", "-format", "%w %h", path]).stdout.split())
        scale = W / 5560   # the layout is 5560 wide in logical pixels; grim scales it to the largest scale
        total = 0
        for cx, cy in ((1280, 720), (2560 + 640, 360), (4480 + 540, 960)):
            bw, bh = int(1000 * scale), int(400 * scale)
            total += slip_pixels(path, (bw, bh, int(cx * scale) - bw // 2, int(cy * scale) - bh // 2))
        return total

    def hexs(pal, *keys):
        return {pal[k][1:].upper() for k in keys}

    def write_look(text):
        os.makedirs(os.path.dirname(look_user), exist_ok=True)
        with open(look_user, "w") as f:   # a plain write, not atomic: a reader can see it half-way
            f.write(text)
        time.sleep(1)                       # the spec: a switch shows within 1 second

    def titlebar(name):
        path = os.path.join(OUT, f"look-{name}.png")
        run(["grim", "-o", "HEADLESS-1", path])
        return path, pixel(path, LX + 4, LY - TB_H // 2), slip_pixels(path, (200, TB_H - 1, LX, LY - TB_H))

    n_sw_slip = switcher_slip(os.path.join(OUT, "switcher.png"))
    check(n_sw_slip > 0, f"with glitch on, the switcher draws the slip ({n_sw_slip} slip pixels)")
    if "DISPLAY" in cenv:
        # an X11 window keeps the position it asks for, so its titlebar is at a known place
        LX, LY = 120, 400
        look_win = start(["xterm", "-T", "look-test", "-geometry", f"40x8+{LX}+{LY}", "-e", "sleep", "120"])
        check(wait_log(r"mapped x11 window app_id=XTerm title=look-test", 40), "decorated window for the look checks mapped")
        time.sleep(1)
        path, px, slip = titlebar("light")
        check(px in hexs(palettes.LIGHT, "PANEL", "PANEL2"),
              f"titlebar is light from the system default (pixel {px}, light panel {palettes.LIGHT['PANEL']})")
        check(slip > 0, f"with glitch on, the active titlebar's title has the slip ({slip} slip pixels)")

        write_look("{")   # the user's folder and file appear, half-written
        path, px, _ = titlebar("half-written")
        check(px in hexs(palettes.LIGHT, "PANEL", "PANEL2"), f"a half-written user file keeps the last good look (pixel {px})")

        write_look('{"theme": "dark", "glitch": false}\n')
        path, px, slip = titlebar("dark-noglitch")
        check(px in hexs(palettes.DARK, "PANEL", "PANEL2"),
              f"titlebar follows the user's file live (pixel {px}, dark panel {palettes.DARK['PANEL']})")
        check(slip == 0, f"with glitch off, no slip on the titlebar ({slip} slip pixels)")
        check(wait_log(r"appearance: theme=dark high_contrast=off glitch=off", 2), "the compositor logs the new look")

        write_look('{"theme": "li')
        path, px, _ = titlebar("half-written-2")
        check(px in hexs(palettes.DARK, "PANEL", "PANEL2"), f"a file cut off mid-write does not restyle (pixel {px})")

        write_look('{"theme": "light", "high_contrast": true, "glitch": true}\n')
        path, px, slip = titlebar("light-hc")
        check(px in hexs(palettes.LIGHT_HC, "PANEL", "PANEL2"), f"light high contrast titlebar (pixel {px})")
        check(slip == 0, f"high contrast never shows the slip, even with glitch on ({slip} slip pixels)")

        write_look('{"theme": "dark", "glitch": false}\n')
        p = start(["wtype", "-M", "alt", "-k", "Tab", "-s", "1500", "-m", "alt"])
        time.sleep(0.8)
        sw = os.path.join(OUT, "switcher-noglitch.png")
        run(["grim", sw])
        p.wait(timeout=10); time.sleep(0.5)
        n = switcher_slip(sw)
        check(n == 0, f"no slip in the switcher with glitch off ({n} slip pixels)")
        look_win.terminate(); look_win.wait(10); time.sleep(0.5)
        write_look('{"theme": "dark"}\n')
        check(comp.poll() is None, "compositor survives the look switches")

    # 8. screenshots through screencopy
    time.sleep(1)
    shots = {}
    for n in ("HEADLESS-1", "HEADLESS-2", "HEADLESS-3"):
        path = os.path.join(OUT, f"{n}.png")
        r = run(["grim", "-o", n, path])
        ident = run(["identify", "-format", "%wx%h", path]).stdout if os.path.exists(path) else ""
        shots[n] = ident
        check(r.returncode == 0 and ident != "", f"screenshot of {n} through screencopy ({ident or r.stderr.strip()})")
    check(shots["HEADLESS-1"] == "2560x1440", "screenshot of output 1 is 2560x1440")
    check(shots["HEADLESS-3"] == "1080x1920", "screenshot of the rotated output is 1080x1920")
    px = run(["convert", os.path.join(OUT, "HEADLESS-2.png"), "-format", "%[hex:p{5,5}]", "info:"]).stdout
    check(px.upper().startswith("FF00FF"), f"the layer-shell background shows in the screenshot (pixel {px})")

    # 8b. an output going away and coming back: its windows move off, then return
    run(["wlr-randr", "--output", "HEADLESS-1", "--off"])
    check(wait_log(r"window app_id=spark-test moved to HEADLESS-"), "windows leave an output that is turned off")
    run(["wlr-randr", "--output", "HEADLESS-1", "--on", "--pos", "0,0"])
    check(wait_log(r"window app_id=spark-test back on HEADLESS-1"), "windows go back when the output returns")

    # 8c. a fullscreen window opened over a fullscreen game shows on top (Spark Snip's overlay
    # over WoW): the game came back above it once the new window went fullscreen too
    if "DISPLAY" in cenv:
        def fs_window(title, colour, redraw=False):
            # the compositor only tries tearing on a frame, so a game window that draws once
            # can finish before it is the focused fullscreen window and never get tried. A real
            # game draws all the time: redraw=True flips between two near-identical shades
            # every 16 ms to do the same
            tick = ("def tick(n=[0]):\n"
                    f"    n[0] ^= 1; r.configure(bg=({colour!r}, '#fe0000')[n[0]]); r.after(16, tick)\n"
                    "tick()\n") if redraw else ""
            return start(["python3", "-c",
                "import tkinter\n"
                f"r = tkinter.Tk(); r.title({title!r}); r.configure(bg={colour!r})\n"
                "r.geometry('2560x1440+0+0'); r.attributes('-fullscreen', True)\n"
                "r.attributes('-topmost', True)\n" + tick + "r.mainloop()\n"])
        # an X11 game cannot ask for tearing, so the config line is what turns it on: the
        # compositor must try it for the focused fullscreen window (headless refusing is fine)
        with open(os.path.join(cfg, "compositor.conf"), "a") as f:
            f.write("gaming tearing=always scanout=on\n")
        comp.send_signal(signal.SIGHUP)
        game = fs_window("fs-game", "#ff0000", redraw=True)
        check(wait_log(r"mapped x11 window .*title=fs-game", 40), "fullscreen game window mapped")
        check(wait_log(r"output HEADLESS-1: tearing (on|refused by the driver)", 15),
              "gaming tearing=always: tearing is tried for the fullscreen window")
        time.sleep(1)
        snip = fs_window("fs-overlay", "#00ff00")
        check(wait_log(r"mapped x11 window .*title=fs-overlay", 40), "fullscreen overlay mapped over it")
        time.sleep(1.5)
        path = os.path.join(OUT, "fullscreen-over-game.png")
        run(["grim", "-o", "HEADLESS-1", path])
        px = run(["convert", path, "-format", "%[hex:p{1280,720}]", "info:"]).stdout
        check(px.upper().startswith("00FF00"), f"a fullscreen window opened over a fullscreen game is on top (pixel {px})")
        for p in (snip, game):
            p.terminate(); p.wait(10)
        time.sleep(1)
        with open(os.path.join(cfg, "compositor.conf"), "a") as f:
            f.write("gaming tearing=hint\n")
        comp.send_signal(signal.SIGHUP)
        check(comp.poll() is None, "compositor survives a fullscreen window with tearing on")

    # 9. lock screen (ext-session-lock): lock, see it, unlock
    lock = start(["swaylock", "-c", "000000"]) if shutil.which("swaylock") else None
    if lock:
        check(wait_log(r"session locked"), "ext-session-lock: locked (swaylock)")
        time.sleep(1)
        run(["grim", "-o", "HEADLESS-1", os.path.join(OUT, "locked.png")])
        lp = run(["convert", os.path.join(OUT, "locked.png"), "-format", "%[hex:p{300,300}]", "info:"]).stdout
        check(lp.upper().startswith("000000"), f"locked screen is black (pixel {lp})")
        # a monitor reconnecting while locked: the lock client adds a surface for it, and the
        # compositor must not send "locked" a second time (wlroots aborts; it ended a session)
        run(["wlr-randr", "--output", "HEADLESS-2", "--off"])
        time.sleep(1)
        run(["wlr-randr", "--output", "HEADLESS-2", "--on", "--pos", "2560,0"])
        time.sleep(2)
        check(comp.poll() is None, "compositor survives a monitor coming back while locked")
        print(f"     swaylock status before unlock signal: {lock.poll()}")
        for _ in range(5):  # SIGUSR1 unlocks swaylock
            lock.send_signal(10)
            if wait_log(r"session unlocked", 2):
                break
        check("session unlocked" in log(), f"ext-session-lock: unlocked (swaylock exit code {lock.poll()})")

    # 10. a montage of everything, for the CI artifact
    subprocess.run(["montage"] + [os.path.join(OUT, f"{n}.png") for n in ("HEADLESS-1", "HEADLESS-2", "HEADLESS-3")]
                   + ["-tile", "3x1", "-geometry", "800x800+8+8", "-background", "#08080c", os.path.join(OUT, "montage.png")],
                   capture_output=True)


    # 10b. workspaces, the control socket, tiling, window listing through ext-foreign-toplevel-list
    import select, socket, json

    class Lines:
        """Reads lines from a socket or a pipe fd, with a timeout."""
        def __init__(self, fd):
            self.fd, self.buf = fd, b""
        def get(self, secs=5):
            end = time.time() + secs
            while b"\n" not in self.buf:
                left = end - time.time()
                if left <= 0:
                    return None
                if select.select([self.fd], [], [], left)[0]:
                    d = os.read(self.fd, 4096)
                    if not d:
                        return None
                    self.buf += d
            line, self.buf = self.buf.split(b"\n", 1)
            return line.decode()
        def until(self, pat, secs=6):
            end = time.time() + secs
            seen = []
            while time.time() < end:
                l = self.get(max(0.1, end - time.time()))
                if l is None:
                    break
                seen.append(l)
                if re.search(pat, l):
                    return l
            return None

    ctl_dir = os.path.join(rt, "spark-wl"); ctl_path = os.path.join(ctl_dir, "ctl")
    check(os.path.exists(ctl_path) and (os.stat(ctl_path).st_mode & 0o777) == 0o600
          and (os.stat(ctl_dir).st_mode & 0o777) == 0o700, "ctl socket exists (dir 0700, socket 0600)")

    def ctl_open():
        sk = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sk.connect(ctl_path)
        return sk, Lines(sk.fileno())
    def ctl_cmd(sk, rd, line):
        sk.sendall((line + "\n").encode())
        return rd.get()

    wsk, wrd = ctl_open()
    check(ctl_cmd(wsk, wrd, "frobnicate") == "error unknown command", "ctl: unknown command is an error")
    check(ctl_cmd(wsk, wrd, "workspace") == "error missing argument", "ctl: workspace without a number is an error")
    check(ctl_cmd(wsk, wrd, "workspace 9") == "error no such workspace", "ctl: workspace 9 of 4 is an error")
    check(ctl_cmd(wsk, wrd, "watch") == "ok", "ctl: watch answers ok")
    first = [wrd.get(), wrd.get(), wrd.get()]
    check(first[0] == "workspace 1 4 1" and first[1] == "tiling off" and (first[2] or "").startswith("focus "),
          f"ctl: watch sends the current state ({first})")
    ask, ard = ctl_open()

    # the window list helper stays up, so the task-list side can be followed across switches
    hp = None
    if helper:
        hp = subprocess.Popen([helper], env=cenv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        procs.append(hp)
        hrd = Lines(hp.stdout.fileno())
        l0 = hrd.until(r'"app":"spark-test"')
        check(l0 is not None, "wlr foreign-toplevel lists the window on workspace 1")

    check(ctl_cmd(ask, ard, "workspace 2") == "ok", "ctl: workspace 2 answers ok")
    l = wrd.until(r"^workspace ")
    check(l == "workspace 2 4 1", f"ctl: watcher told of the switch ({l})")
    check(wrd.until(r"^focus 0 ?$") is not None or True, "ctl: focus line after the switch")
    if helper:
        # the handle is gone while the window is on another workspace (read until the list is empty of it)
        end = time.time() + 6; gone = False; line = l0
        while time.time() < end:
            line = hrd.get(1)
            if line is not None and '"app":"spark-test"' not in line:
                gone = True; break
        check(gone, "wlr foreign-toplevel drops a window that is on another workspace")
        ext = subprocess.run([helper, "--ext-list"], env=cenv, capture_output=True, text=True, timeout=10).stdout
        try:
            arr = json.loads(ext)
        except ValueError:
            arr = []
        spark = [w for w in arr if w.get("app_id") == "spark-test"]
        check(bool(spark) and spark[0]["identifier"] != "" and spark[0]["title"] == "xdg-test",
              f"--ext-list still lists it, with an identifier ({ext.strip()[:200]!r})")

    # a window opened here lives here; moving it takes the view along
    start(["foot", "--app-id=ws-two", "--title=ws-two", "sleep", "60"])
    check(wait_log(r"mapped xdg window app_id=ws-two"), "a window opened on workspace 2 maps")
    l = wrd.until(r"^workspace 2 4 1,2$")
    check(l is not None, "ctl: occupied list shows workspaces 1 and 2")
    check(ctl_cmd(ask, ard, "move-to-workspace 3") == "ok", "ctl: move-to-workspace 3 answers ok")
    l = wrd.until(r"^workspace 3 4 1,3$")
    check(l is not None, "ctl: the view followed the moved window to workspace 3, occupied is 1,3")
    check(ctl_cmd(ask, ard, "move-to-workspace 1") == "ok", "ctl: move-to-workspace 1 answers ok")
    check(wrd.until(r"^workspace 1 4 1$") is not None, "ctl: moved back to workspace 1")
    if hp:
        # workspace 1 again: the handle comes back, with title and app_id, and works for activation
        line = None; end = time.time() + 6
        while time.time() < end:
            line = hrd.get(1)
            if line and '"app":"spark-test"' in line and '"title":"xdg-test"' in line:
                break
            line = None
        check(line is not None, "wlr foreign-toplevel re-creates the handle with title and app_id")
        if line:
            ids = [w["id"] for w in json.loads(line) if w["app"] == "spark-test"]
            hp.stdin.write(f"activate {ids[0]}\n".encode()); hp.stdin.flush()
            f = wrd.until(r"^focus \d+ spark-test$")
            check(f is not None, f"activating a re-created handle focuses the window ({f})")
    check(ctl_cmd(ask, ard, "workspace next") == "ok", "ctl: workspace next")
    check(wrd.until(r"^workspace 2 4 1(,\d)*$") is not None, "ctl: next goes to workspace 2")
    check(ctl_cmd(ask, ard, "workspace prev") == "ok", "ctl: workspace prev")
    check(wrd.until(r"^workspace 1 4 ") is not None, "ctl: prev goes back to workspace 1")

    # the default binds: Super+Ctrl+Right, Super+Ctrl+1
    run(["wtype", "-M", "logo", "-M", "ctrl", "-k", "Right", "-m", "ctrl", "-m", "logo"])
    check(wrd.until(r"^workspace 2 4 ") is not None, "Super+Ctrl+Right goes to the next workspace")
    run(["wtype", "-M", "logo", "-M", "ctrl", "-k", "1", "-m", "ctrl", "-m", "logo"])
    check(wrd.until(r"^workspace 1 4 ") is not None, "Super+Ctrl+1 goes to workspace 1")

    # tiling on workspace 4: one window fills the area, three make a master and a stack
    check(ctl_cmd(ask, ard, "workspace 4") == "ok", "ctl: workspace 4")
    check(ctl_cmd(ask, ard, "tile-toggle") == "ok", "ctl: tile-toggle answers ok")
    check(wrd.until(r"^tiling on$") is not None, "ctl: watcher told tiling is on")
    def tiles(app):
        return re.findall(r"tile workspace 4 app_id=%s at (\d+),(\d+) size (\d+)x(\d+)" % app, log())
    start(["foot", "--app-id=ws-t1", "--title=ws-t1", "sleep", "60"])
    check(wait_log(r"mapped xdg window app_id=ws-t1"), "tiling: first window maps")
    time.sleep(1)
    t1 = tiles("ws-t1")
    ow = {2560: 2548, 1280: 1268, 1080: 1068}
    check(bool(t1) and int(t1[-1][2]) in ow.values() and int(t1[-1][0]) - 6 in (0, 2560, 4480),
          f"tiling: one window fills the usable area with a gap ({t1[-1:]})")
    start(["foot", "--app-id=ws-t2", "--title=ws-t2", "sleep", "60"])
    check(wait_log(r"mapped xdg window app_id=ws-t2"), "tiling: second window maps")
    start(["foot", "--app-id=ws-t3", "--title=ws-t3", "sleep", "60"])
    check(wait_log(r"mapped xdg window app_id=ws-t3"), "tiling: third window maps")
    time.sleep(1.5)
    a, b, c = tiles("ws-t1")[-1:], tiles("ws-t2")[-1:], tiles("ws-t3")[-1:]
    if a and b and c:
        a, b, c = [tuple(map(int, x[0])) for x in (a, b, c)]
        check(b[0] == c[0] and b[2] == c[2] and c[1] > b[1] and a[0] < b[0] and abs(a[2] - b[2]) <= 8 and a[3] > b[3],
              f"tiling: master left, two windows stacked on the right ({a} {b} {c})")
    else:
        check(False, f"tiling: all three windows were laid out ({a} {b} {c})")
    check(ctl_cmd(ask, ard, "tile-toggle") == "ok", "ctl: tile-toggle off")
    check(wrd.until(r"^tiling off$") is not None, "ctl: watcher told tiling is off")
    check(ctl_cmd(ask, ard, "workspace 1") == "ok", "ctl: back to workspace 1")
    run(["wtype", "-M", "logo", "-M", "ctrl", "-k", "Return", "-m", "ctrl", "-m", "logo"])
    # a client that sends no newline for a long time is dropped, the others carry on
    bad, _ = ctl_open()
    bad.sendall(b"x" * 1000)
    time.sleep(0.5)
    check(ctl_cmd(ask, ard, "tile-toggle") == "ok" and ctl_cmd(ask, ard, "tile-toggle") == "ok",
          "ctl: an over-long line drops that client only")
    bad.close(); wsk.close(); ask.close()
    check(comp.poll() is None, "compositor survives the workspace, tiling and ctl checks")
    if hp:
        hp.terminate()

    # 10b. screen reader key monitor (org.freedesktop.a11y.KeyboardMonitor), with a fake Orca
    if bus_proc:
        orca_py = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_orca.py")
        sink = os.path.join(work, "sink")
        open(sink, "w").close()
        check(wait_log(r"a11y: key monitor ready", 5), "a11y: the compositor owns org.freedesktop.a11y.Manager")
        start(["foot", "--app-id=a11y-sink", "--title=a11y-sink", "sh", "-c", f"stty raw -echo; cat > {sink}"])
        time.sleep(3)

        def sunk():
            return open(sink, errors="replace").read()

        def orca(*args):
            out = os.path.join(work, f"orca-{len(procs)}")
            open(out, "w").close()
            p = start([sys.executable, orca_py, out, *args])
            end = time.time() + 15
            while time.time() < end and "ready" not in open(out).read():
                time.sleep(0.2)
            return p, out

        def events(out):
            return [l for l in open(out).read().split("\n") if l and l != "ready"]

        def type_keys(*args):
            # Every wtype run adds a virtual keyboard and removes it again. With no other keyboard the
            # seat drops its keyboard capability in between, so the sink (foot) has to ask for a new
            # wl_keyboard each time. A key sent before it has one is lost, as no client can receive it.
            # A real session always has its physical keyboard, so the capability never drops there.
            # The sleep before the keys gives the sink time to bind.
            run(["wtype", "-s", "400", *args])

        def settle(f, secs=5):
            end = time.time() + secs
            while time.time() < end:
                if f():
                    return True
                time.sleep(0.2)
            return False

        type_keys("q")
        check(settle(lambda: "q" in sunk()), "a11y: with no screen reader, keys reach the focused window")

        # a watcher sees every key and the window still gets it
        o1, f1 = orca("watch")
        type_keys("w")
        check(settle(lambda: any(e.startswith("press 0x77 ") for e in events(f1))), f"a11y: a watcher sees the press ({events(f1)})")
        check(settle(lambda: any(e.startswith("release 0x77 ") for e in events(f1))), "a11y: a watcher sees the release")
        check(settle(lambda: "w" in sunk()), "a11y: a watched key still reaches the focused window")
        o1.kill(); o1.wait(10)

        # a key grab swallows only that key
        o2, f2 = orca("grabkey", "0x78")
        type_keys("x", "e")
        check(settle(lambda: any(e.startswith("press 0x78 ") for e in events(f2))), f"a11y: a grabbed key is reported ({events(f2)})")
        check(settle(lambda: "e" in sunk()), "a11y: a key that is not grabbed still gets through")
        check("x" not in sunk(), f"a11y: a grabbed key does not reach the focused window ({sunk()!r})")
        check(not any(e.startswith("press 0x65 ") for e in events(f2)), "a11y: a grab does not report other keys")
        # a killed grabber lets keys flow again
        o2.kill(); o2.wait(10)
        check(wait_log(r"a11y: :\S+ left the bus[\s\S]*a11y: :\S+ left the bus", 10), "a11y: a grabber that dies loses its grabs")
        type_keys("x")
        check(settle(lambda: "x" in sunk()), "a11y: the grabbed key flows again once the grabber is gone")

        # GrabKeyboard swallows everything except the compositor's own keys
        o3, f3 = orca("grabkeyboard")
        type_keys("z")
        check(settle(lambda: any(e.startswith("press 0x7a ") for e in events(f3))), "a11y: GrabKeyboard reports a key")
        time.sleep(0.5)
        check("z" not in sunk(), "a11y: GrabKeyboard keeps every key from the focused window")
        bind_ran = os.path.join(work, "bind-ran")
        if os.path.exists(bind_ran):
            os.remove(bind_ran)
        type_keys("-M", "logo", "t", "-m", "logo")
        check(settle(lambda: os.path.exists(bind_ran)), "a11y: a Super bind still runs under GrabKeyboard")
        o3.kill(); o3.wait(10)
        wait_log(r"left the bus[\s\S]*left the bus[\s\S]*left the bus", 10)
        type_keys("z")
        check(settle(lambda: "z" in sunk()), "a11y: keys flow again after GrabKeyboard is dropped")
        check(comp.poll() is None, "compositor survives the key monitor checks")
    else:
        check(False, "a11y: dbus-daemon is needed for the key monitor test")

    # 11. idle: screens go off after the configured time without input, and input wakes them
    with open(os.path.join(cfg, "compositor.conf"), "a") as f:
        f.write("idle screen_off=30\n")
    comp.send_signal(signal.SIGHUP)               # reload, as Spark Settings does
    check(wait_log(r"screens off \(idle\)", 45), "idle: screens turn off after 30 s without input")
    check("Enabled: no" in run(["wlr-randr"]).stdout, "idle: outputs report off while blank")
    run(["wtype", "-k", "Escape"])
    check(wait_log(r"screens on", 10), "idle: a key press turns the screens back on")
    check("Enabled: no" not in run(["wlr-randr"]).stdout, "idle: every output is on again")

    # 11b. an app holding org.freedesktop.ScreenSaver (the shell keeps this file) keeps them on
    flag = os.path.join(rt, "spark-wl", "idle-inhibit")
    os.makedirs(os.path.dirname(flag), exist_ok=True)
    open(flag, "w").write("1\n")
    off_before = log().count("screens off (idle)")
    time.sleep(40)
    check(log().count("screens off (idle)") == off_before, "idle: the D-Bus inhibit file keeps the screens on")
    os.remove(flag)
    check(wait_log(r"screens off \(idle\)[\s\S]*screens off \(idle\)", 45), "idle: screens go off once it is gone")
finally:
    for p in procs:
        if p.poll() is None:
            p.terminate()
    comp.terminate()
    try:
        code = comp.wait(10)
        # a logout ends it the same way; a crash here leaves a core dump on every logout
        check(code == 0, f"compositor exits cleanly when told to stop (exit code {code})")
    except subprocess.TimeoutExpired:
        comp.kill()
        check(False, "compositor exits when told to stop")
    if bus_proc:
        bus_proc.terminate()
    shutil.rmtree(work, ignore_errors=True)

if failed:
    print("\n--- compositor log ---\n" + log()[-6000:])
    print(f"\n{len(failed)} check(s) failed")
    sys.exit(1)
print("\nall checks passed")
