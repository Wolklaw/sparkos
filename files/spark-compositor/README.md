# Spark compositor (experimental)

A Wayland compositor on wlroots 0.20, written in C. It runs the Spark session,
"Spark (experimental compositor)" (`spark-wl`) on the login screen, with Spark Shell. It has
been the owner's daily session since 25 Nov 2026 and is the only session in the image
(greetd with Spark Greeter starts it). Read the "Missing" list before you log in to it.

`spark-wl-windows/` is a small helper that gives Spark Shell the window list (foreign-toplevel) for
its task list. `spark-wl-windows --ext-list` prints the ext-foreign-toplevel-list windows once as a JSON
array (`[{"identifier","title","app_id"}]`) and exits.

## Build and run

    make                      # needs wlroots-devel (0.20), wayland-protocols-devel, wlr-protocols-devel,
                              # libxkbcommon-devel, libinput-devel, pixman-devel, libdrm-devel,
                              # cairo-devel, pango-devel, librsvg2-devel, systemd-devel (sd-bus)
    ./spark-compositor -s foot

Test mode: `SPARK_HEADLESS_OUTPUTS=3 ./spark-compositor` runs on virtual outputs with a software
renderer and puts nothing on a screen. CI uses it (`.github/scripts/spark-compositor/test.py`).

## Look

Titlebars, the Alt-Tab switcher, the snap preview and the lock screen's backdrop follow
`theme`, `glitch` and `high_contrast` in `~/.config/spark/appearance.json` over the system default
`/etc/spark/appearance.json` (`SPARK_APPEARANCE_SYSTEM` overrides it), live: both folders are
watched with inotify. Glitch off or high contrast on draws no magenta/cyan slip. The colours are
`palette.h`, generated from `files/spark-common/palettes.py` by `gen_palette.py` and committed (the
image build sees only this folder): run `make palette` after changing palettes.py. `make check`
fails while palette.h is out of date and tests the reader (`look.h`) against `a11y.py`.

## Config

Files in `~/.config/spark/compositor/` (`SPARK_COMPOSITOR_CONFIG_DIR` overrides the folder). Spark Settings
has no output-layout key yet, so these two files are the source of truth.

`outputs.conf`:

    output DP-1 mode=2560x1440@144 scale=1 pos=0,0
    output HDMI-A-1 mode=1920x1080@60 scale=1.5 pos=2560,0 vrr=off
    output DP-1 mode=2560x1440@180 vrr=auto
    output DP-2 mode=1920x1080@60 transform=90 pos=4480,0
    output eDP-1 enabled=off

`vrr` is `auto` (the default), `on` or `off`. `auto` turns adaptive sync on while a fullscreen window fills the
screen and off again when it leaves, so the desktop never runs at a changing refresh rate (flicker on many panels).
`on` keeps it on all the time, `off` never. A screen that does not report VRR support is left alone.

`transform` is 0, 90, 180, 270 or flipped, flipped-90, flipped-180, flipped-270. Outputs without a line
are placed to the right of the others, at their preferred mode.

`compositor.conf`:

    bind Super+Return exec spark-terminal
    bind Super+t exec foot

Other lines (Spark Settings writes them too):

    gaming tearing=hint scanout=on
    keyboard layout=ca variant=fr options=caps:none repeat_rate=30 repeat_delay=400
    mouse accel=0 profile=flat natural=off left_handed=off
    touchpad tap=on natural=on dwt=on
    idle lock=300 screen_off=600 suspend=0
    cursor theme=SparkOS-cursors size=24
    workspaces count=4

`gaming` (not written by Spark Settings yet; a Games page there would be the place for it):
`tearing=hint` (default) lets a fullscreen window tear only if it asked through wp_tearing_control with the
async hint, `tearing=always` does it for every fullscreen window (X11 and Proton games cannot ask), `tearing=off`
never. Tearing needs the window to be fullscreen on that screen and focused (Spark Snip's overlay or Alt+Tab
back to the desktop ends it), and the kernel to accept an async page flip; if it refuses the compositor goes
back to vsynced frames and tries again about every ten seconds. `scanout=off` stops fullscreen buffers going
straight to the screen (needs a new login; `WLR_SCENE_DISABLE_DIRECT_SCANOUT=1` does the same).

Actions: `exec CMD`, `close`, `quit`, `focus-next`, `fullscreen`, `maximize`, `output-next`, `reload`,
`snap-left`, `snap-right`, `restore-down`, `show-desktop`, `workspace-next`, `workspace-prev`, `workspace N`,
`move-to-workspace-next`, `move-to-workspace-prev`, `move-to-workspace N`, `tile-toggle`, `tile-master`, and `none`, which turns a default off and lets the key reach the app (`bind Super+e none`). A later
line for the same key wins. Spark Settings > Shortcuts writes its own block in this file.

Defaults:
- Windows: Super+q and Alt+F4 (close), Alt+Tab and Super+Tab (focus next), Super+f (fullscreen),
  Super+Up (maximize), Super+Left/Right (snap to a half; again moves on to the next screen),
  Super+Down (restore, then minimize), Super+d (show the desktop, again brings the windows back),
  Super+o (next output). Super+drag moves a window, Super+right-drag resizes it.
- Workspaces: global across all monitors, `workspaces count=N` in compositor.conf (default 4, 1 to 9).
  Super+Ctrl+Left/Right switch, Super+Ctrl+Shift+Left/Right move the focused window and follow it
  (the workspace switches to where the window went), Super+Ctrl+1..9 go to workspace N. New windows open on the
  current workspace; a dialog opens on its parent's. Windows on other workspaces are hidden and take no
  focus; Alt+Tab and Super+d only see the current workspace. Layer-shell surfaces, the lock screen and
  X11 override-redirect windows are on every workspace. An app that activates itself (xdg-activation or
  foreign-toplevel activate) on another workspace switches to that workspace. The wlr foreign-toplevel
  handle of a window is destroyed while it is on another workspace and created again (title, app_id, state,
  output) when it comes back; ext-foreign-toplevel-list handles stay for every window.
- Tiling: off by default, on per workspace. Super+Ctrl+t toggles it, Super+Ctrl+Return makes the focused
  window the master. Master on the left half, the rest stacked on the right, 6 px gaps, inside the
  usable area of the window's output. Fixed-size, minimized, fullscreen and child windows are left
  alone. Dragging a tiled window or snapping it makes it float; maximize still works. Turning tiling off
  puts each window back where it was.
- Always floating: `spark-screen-pick` (the screen-share picker) is hard-coded to float, centred on the
  focused output like a dialog. There is no general per-app rule mechanism.
- Drag and drop: the compositor starts data-device drags (pointer only, with the drag icon). Touch is
  not supported by the compositor, so touch drags are not either.
- Cursor: theme `SparkOS-cursors` by default; the `XCURSOR_THEME` environment variable wins over it.
- Window switcher: `focus-next` bound with a modifier (Alt+Tab, Super+Tab) opens a panel of the
  open windows, most recent first, while the modifier is held. Tab or the arrows move along,
  Shift+Tab goes back (Alt+Shift+Tab also opens it at the far end), letting go switches, Escape
  stays put. Icons come from each app's .desktop file and the SparkOS icon theme.
- Session: Super alone (Spark menu), Super+l (lock), Super+Shift+e (quit), Super+Ctrl+Shift+r
  (reload this file).
- Apps: Super+Return and Ctrl+Alt+t (terminal), Ctrl+Shift+Esc, Super+Esc and Ctrl+Esc (Spark
  Monitor), Super+e (Spark Files), Super+i (Spark Settings), Super+. (Spark Emoji), Super+v
  (clipboard history), Super+Alt+g (save a Spark Clips clip), Super+Alt+s (screen reader on or off:
  `spark access screen-reader toggle`), Calculator key (Spark Calc). The compositor binds them
  itself (`set_default_binds`); the apps' desktop entries carry no shortcut lines.
- Title bars: the compositor draws them (title, minimize, maximize, close)
  on Wayland apps that ask for server-side decorations and on X11 windows that don't draw their
  own. X11 apps that draw their own bar (Battle.net) get none; dragging one by its own bar while
  maximized restores it.
- Spark Snip: Print and Super+Shift+s (area), Super+Shift+t (text), Super+Shift+r (recording).
- Volume and brightness keys go to the Spark shell's on-screen display; play/pause, next, previous and stop go to
  the playing MPRIS player through the shell.
- Apps that ask `org.freedesktop.ScreenSaver` to keep the screen on (Steam, Chrome, Discord) are
  answered by the shell, which keeps `$XDG_RUNTIME_DIR/spark-wl/idle-inhibit` while they do; the
  idle timer treats it like a Wayland idle inhibitor.

Control socket: `$XDG_RUNTIME_DIR/spark-wl/ctl` (directory 0700, socket 0600), a Unix stream socket with
one command per line and one reply line each, `ok` or `error <message>`. Commands: `workspace N|next|prev`,
`move-to-workspace N|next|prev` (the focused window), `tile-toggle`, `watch`. Anything else gets
`error unknown command`. Nothing from the socket is executed as a program. After `watch` the compositor sends
the current state and then a line on every change: `workspace <cur> <count> <occupied>` (1-based, occupied a
comma list or `-`, e.g. `workspace 2 4 1,2`), `tiling on|off`, `focus <pid> <app_id>` (`focus 0 ` when
nothing is focused). A client that sends a line over 255 bytes is dropped.

`wlr-randr` and any wlr-output-management client can change outputs at runtime; those changes are not saved.

## Screen reader key monitor

Orca on Wayland cannot see keys that go to other windows, so the compositor owns
`org.freedesktop.a11y.Manager` on the session bus and implements `org.freedesktop.a11y.KeyboardMonitor`
(object `/org/freedesktop/a11y/Manager`), the interface GNOME Shell and KWin offer and libatspi's Wayland
device calls.

- `WatchKeyboard` / `UnwatchKeyboard`: the caller gets a `KeyEvent` for every key. Keys are delivered as usual.
- `GrabKeyboard` / `UngrabKeyboard`: the caller gets every key and the focused window gets none.
- `SetKeyGrabs(modifiers, keystrokes)`: only those keys are swallowed and reported. A grabbed modifier
  (Orca uses Insert and KP_Insert) and any key pressed while it is held are swallowed. A keystroke is a keysym
  plus an exact modifier mask. A grabbed modifier pressed twice within the key repeat delay passes the second
  press on to the window. Caps Lock or Num Lock as a grabbed modifier leaves the lock state as it was.
- `KeyEvent(released, state, keysym, unichar, keycode)` goes only to the caller that asked for the key. The
  keycode is the X keycode (evdev + 8), as from GNOME Shell.
- Grabs and watches belong to the caller's bus name. When it leaves the bus (Orca quits or crashes) they go,
  so a dead screen reader never leaves the keyboard dead. There are at most 16 callers and 4096 grabs per
  call; past that the call fails and keys go through.

Order for every key: watchers are told first, then the compositor's own keys are tried (its binds, Alt+Tab,
Ctrl+Alt+F-keys, the lock screen), and only a key none of those took is swallowed for a grab. So a grab, even
`GrabKeyboard`, never takes a Super bind, a Ctrl+Alt+F-key or Super+l away. Watchers also see the keys the
compositor takes.

Who may use it: any program of the same user on that user's session bus. The compositor does not check who
the caller is (GNOME Shell checks, KWin asks). That means any such program can read every key typed, including
a password typed at the lock screen, and can swallow keys that are not the compositor's own. Flatpak apps reach the
session bus only through xdg-dbus-proxy, which blocks names it is not told to allow. If the session bus or the name is not available at start, the compositor says so in its log
and runs without the monitor.

Caps Lock: `files/sparkos-capslock` sends the Caps Lock press and release together and drops the real
release. Caps Lock therefore cannot be a modifier Orca holds. Use Insert or KP_Insert (Orca's desktop
default); a plain Caps Lock press still toggles the lock when nothing grabs it.

Not done: `org.freedesktop.a11y.PointerLocator`. Orca does not need it for speech or review, and it needs the
AT-SPI path of the window under the pointer, which the compositor does not have. Untested with a real Orca;
CI uses a fake client (`.github/scripts/spark-compositor/fake_orca.py`).

## Protocols

xdg-shell, xdg-decoration (server side, drawn with cairo), layer-shell, ext-session-lock, ext and wlr
foreign-toplevel, idle-notify, idle-inhibit, xdg-activation, fractional-scale, viewporter, cursor-shape,
wlr-output-management, wlr-output-power, primary-selection, wlr-data-control, ext-data-control,
wlr-screencopy, ext-image-copy-capture, export-dmabuf, gamma-control, tearing-control,
pointer-constraints, relative-pointer, virtual keyboard and pointer, presentation-time,
single-pixel-buffer, content-type, alpha-modifier, linux-dmabuf, ext-image-capture-source for windows
(`ext_foreign_toplevel_image_capture_source_manager_v1`, next to the output capture source; sharing a hidden or
minimized window is untested, its scene node is disabled), data-device drag and drop. XWayland starts on demand.
Its window manager doesn't reparent windows, so `spark-wl-session` sets `_JAVA_AWT_WM_NONREPARENTING=1`: without
it, Java apps (RuneLite, JetBrains IDEs) keep drawing at their old size in a corner when maximized or resized.

## Missing

HDR is in (the owner runs hdr=on on DP-1 daily). VRR, tearing and direct scanout are written but still
untested on a GPU (only the headless parts are tested). Direct scanout is wlroots' own: a fullscreen window whose
buffer the kernel accepts on the primary plane skips composition; not while the screen is in HDR (the SDR to PQ
conversion needs composition), while a screen capture runs, or while anything else (Spark Snip's overlay, a
notification, a software cursor) is on the screen. The log says `direct scanout on|off` and `tearing on|refused`
per output when that changes. Mixed-refresh handling beyond what wlroots does per output. A proven Steam overlay and
Steam Input. Per-app rules beyond the screen-share picker. Night light. NVIDIA work. Gamescope nested has
not been tried. Touch input.
