# Spark Accessibility and input methods

Brief written 2026-12-05, not built. Audit of what SparkOS has today, then what to build. Part of
making SparkOS fit for the public: nothing in the repo covers screen readers, keyboard aids, text
size, high contrast or input methods yet. The audit was read-only: nothing was started or stopped.

## Goal

A person who is blind, has low vision, cannot use a mouse, has tremor, or types Chinese, Japanese,
Korean, Arabic, Hindi or Canadian French can sign in and use the desktop and the Spark apps. First
target: the session and the GTK 4 pieces (sign-in, lock, shell, polkit window), then the Tk apps as far
as Tk allows. The UI and docs say plainly what does not work yet.

## What exists

Found by reading the repo and, on a running SparkOS, `rpm -q` and `busctl --user list`.

**AT-SPI and Orca**
- `at-spi2-core`, `orca` (51.2), `speech-dispatcher`, `espeak-ng`, `brltty` and `python3-pyatspi` are in the
  image, but no build step names them ([build_files/packages.sh](../build_files/packages.sh), the
  Containerfile and [files/scripts](../files/scripts) have no `orca` or `at-spi`). They come with the
  Fedora Kinoite base, so a base change can drop them. Name them in packages.sh with an `rpm -q` check.
- The session does not start the accessibility bus itself. D-Bus starts `org.a11y.Bus` on demand when a
  GTK or Qt app asks (a running session shows `at-spi-bus-launcher` and `at-spi2-registryd`). That works.
- Orca can be started by name (`orca.desktop` is in the app menu). There is no switch in Spark Settings,
  no keyboard shortcut and no first-run offer. Its autostart file
  (`/etc/xdg/autostart/orca-autostart.desktop`) is `OnlyShowIn=GNOME;MATE;Unity;Cinnamon`, so the
  `screen-reader-enabled` GSettings key does nothing in the Spark session.
- The compositor has no D-Bus code ([spark-compositor.c](../files/spark-compositor/spark-compositor.c)
  calls the shell with `gdbus call`). On Wayland, Orca needs the compositor to give it key events and let
  it swallow keys (GNOME Shell and KWin do this through the `org.freedesktop.a11y.KeyboardMonitor`
  D-Bus interface; check the name and version against Orca's documentation before building). Without it,
  Orca sees keys only from XWayland windows, so its modifier key (Insert or Caps Lock) and typing echo do
  not work in native Wayland apps. This is the largest gap. I could not test it.
- [spark-wl-session](../files/system/usr/bin/spark-wl-session) sets no `GTK_MODULES`, `QT_ACCESSIBILITY`
  or `ACCESSIBILITY_ENABLED`. GTK 4 and Qt 6 need none. Electron apps need an AT client to announce itself
  or `--force-renderer-accessibility`; untested.
- "no idle xalia" in commit a4343a9 is unrelated: xalia is the gamepad-navigation helper Proton starts beside
  Windows programs, and [launchers.py](../files/spark-games/sparkgames/launchers.py) sets
  `PROTON_USE_XALIA=0` for launchers it has no rules for. It is not an accessibility tool.
- The sign-in screen sets `GTK_A11Y=none` ("no accessibility bus on the sign-in screen",
  [spark-greeter-session](../files/spark-session/system/usr/libexec/spark-greeter-session)), and the session
  CI steps do too ([spark-session.yml](../.github/workflows/spark-session.yml)). So a screen reader cannot
  read the greeter, on purpose, with no switch to change that.

**GTK 4 pieces** (shell, greeter, lock screen, polkit window, portal windows, Emoji, Notes, Terminal,
Boxes; 12 files import GTK 4 in the shell, 7 in the session). There are 14 `set_tooltip_text` calls in
total and no `update_property`, `AccessibleRole` or accessible label anywhere. Standard widgets
(`Gtk.Button` with a text label, `Gtk.Entry`, `Gtk.PasswordEntry`) get names from GTK. Icon-only buttons
(launcher, tray icons, workspace cells, OSD, notification bell) have a tooltip at best, and the glitch
headings are extra drawn text that a reader may speak twice (`GlitchText`, `_glitch` in
[panel.py](../files/spark-shell/sparkshell/panel.py)). Not audited widget by widget. Spark Tray is GTK 3,
which also speaks AT-SPI.

**Tk apps** (about 30: Settings, Files, Edit, Calc, Monitor, Store, Games, Media, Snip, Clips and the
rest). Tk 8.6 has no AT-SPI support: its widgets are not in the accessibility tree, so Orca sees one
unnamed window. Nothing in the repo works around this. Spark Settings, the app a person most needs to
change these things, is Tk.

**Reduced motion** is honoured by 17 Tk apps through `reduced_motion()`, which reads the Appearance
switch (`animations` in `~/.config/spark/appearance.json`, written by
[appearance.py](../files/spark-settings/sparksettings/appearance.py)). The GTK 4 shell does not read it: the
panel's glitch timer runs always. The greeter has its own animation code (`greeter.py`, `bot.py`), not
checked against the switch. The compositor has no animation setting for its switcher, snap preview or
title bars. Nothing sets GTK's `gtk-enable-animations`.

**Compositor**
- Has: virtual-keyboard-v1 (`new_vkb`, so a tool like wtype can type), key repeat rate and delay
  (`keyboard ... repeat_rate= repeat_delay=`; Settings has both, in
  [inputdev.py](../files/spark-settings/sparksettings/inputdev.py)), cursor theme and size 12 to 128
  (Appearance page), fractional scale per output, left-handed mouse, free XKB `options=` (only
  `grp:alt_shift_toggle` is ever written).
- Missing: text-input-v3 and input-method-v2 (neither appears in the source), so no input method can work
  in native Wayland apps. Sticky, slow, bounce and mouse keys. A magnifier or zoom. Touch input (listed
  under Missing in its README). High contrast.

**Keyboard layout and French**
- Settings lists every layout from `evdev.lst` and writes `layout`, `variant` and repeat; switching is fixed
  to Alt+Shift. XKB has French (Canada) `ca` and Canadian Multilingual `ca multix`. Dead keys and Compose
  come from libxkbcommon, which GTK 4 and Qt 6 use on Wayland, so they should work in the GTK pieces. Not
  tested here. Tk under XWayland uses X's own input handling; untested.
- There is no Compose key or AltGr choice in Settings.
- The sign-in screen always uses the compositor's default layout (US): `spark-greeter-session` points
  `SPARK_COMPOSITOR_CONFIG_DIR` at `/usr/share/spark-session/greeter-compositor`, and nothing in `files/`
  or the build scripts creates that folder. [greeter.py](../files/spark-session/sparksession/greeter.py) has
  no layout picker. A password with an accented character may type differently at sign-in than in the
  session.
- No fcitx5 and no IBus in the image (`rpm -q`) and no setting for an input method. CJK fonts are in
  (`google-noto-sans-cjk-vf-fonts`), so CJK text displays; it cannot be typed.

**Text size, contrast, cursor**
- Text size: the shell, greeter and polkit window use fixed point sizes in their CSS
  ([theme.py](../files/spark-shell/sparkshell/theme.py): `9pt`, `10pt`). Tk apps read `Xft.dpi`. Settings has
  no text size control (the Appearance docstring says "Text size and fonts: Spark Fonts", and Spark Fonts
  installs fonts only).
- High contrast: none. One dark palette with grey `DIM` and `MUTED` labels that probably miss 4.5:1; not
  measured.
- Cursor size: works (Appearance page).

**On-screen keyboard and touch**: none. No keyboard in the image, and the compositor ignores touch, so a
touchscreen laptop or tablet cannot type a password at the sign-in screen.

**Sign-in and lock screens**
- Keyboard only: should work. The greeter focuses the name or password entry
  (`grab_focus` in greeter.py) and uses Gtk entries. Not walked through on hardware.
- Screen reader: no on the greeter (`GTK_A11Y=none`). The lock screen is a GTK 4 ext-session-lock client
  inside the user's session, so AT-SPI could reach it, but whether Orca may speak over a locked screen is
  untested.

## What to build, in order

Sizes: S under a day, M a few days, L a week or more.

1. **Name the pieces, make Orca start, one Accessibility page** (S to M). Add `orca`, `at-spi2-core`,
   `speech-dispatcher`, `espeak-ng` and `brltty` to packages.sh with an `rpm -q` check. A default
   compositor bind (Super+Alt+s) toggles Orca. A `spark-access` command and a GTK 4 menu in the shell set:
   screen reader, text size, high contrast, reduced motion, cursor size, key repeat. (This path does not
   depend on a Tk app.) Until item 2 is done, it says Orca works with limits on native Wayland apps.
   *Status (2026-12-12):* packages named and checked in packages.sh and the boot test; `spark access`
   (status, screen-reader, text-size, high-contrast, motion, cursor-size, key-repeat) with
   `spark-screen-reader.service` and a sign-in autostart; the settings portal reports high contrast.
   It is a subcommand of `spark`, not a separate `spark-access`. The GTK menu is done too (shell
   `accessmenu.py`, panel "A" button and launcher search "Accessibility"); it runs
   `spark access <setting> <value>` and never writes config. Key repeat is not in the menu yet. The
   Super+Alt+s bind is a separate branch (item 2).
2. **Compositor keyboard monitor for Orca** (M to L). Add sd-bus to the compositor and implement the
   key-monitor interface, so Orca can see keys and grab its modifier. The compositor's own Super binds must
   keep working while Orca runs. This is what makes a screen reader usable on native Wayland.
   Status: done in the compositor, tested in CI with a fake Orca client; not yet tried with a real Orca
   or on hardware. See `files/spark-compositor/README.md`. PointerLocator is left out.
3. **Text size, high contrast and reduced motion in the GTK 4 pieces** (M). One shared setting in
   `~/.config/spark/appearance.json` (`text_scale`, `high_contrast`, `animations`). The shell, greeter,
   lock screen, polkit window and portal windows read it. CSS uses a scale, not fixed `pt`. The panel glitch
   timer and the glitch heading overlay stop when animations are off. A high-contrast palette in the house
   style: white on black, solid borders, no channel slip.
   **Status: done for the shell, lock screen, polkit window and portal windows** (`files/spark-common/a11y.py`).
   The greeter shares the session CSS and follows text size and contrast; its glitch is untouched.
4. **Accessible names on the GTK 4 widgets** (S to M). Label every icon-only button and drawn widget
   (`update_property`, `Gtk.AccessibleRole`), hide the duplicate glitch layers from the tree, announce
   notifications and the volume OSD. A test walks the widget tree and fails on an unnamed button.
   **Status: done** for the shell and session windows (`test_a11y_tree.py`, `test_polkit_window.py`). GlitchText is
   Tk only, so on GTK the test fails on the same text twice in one container.
5. **Sign-in screen: layout and screen reader** (M). Ship the `greeter-compositor` config the script
   expects, carry the last user's layout into it, and add a layout switcher to the greeter. Turn AT-SPI on
   in the greeter only when a flag file root owns says so (written by the accessibility menu), and keep
   `GTK_A11Y=none` otherwise.
6. **Input methods** (L). Add text-input-v3 and input-method-v2 to the compositor (wlroots has both) and
   place the candidate popup. Ship fcitx5 with the Chinese, Japanese, Korean and m17n engines, and put layouts
   and input methods in one Settings page. fcitx5 starts only when a person has added a method, so a user
   with one layout pays nothing. XWayland apps go through XIM.
7. **Keyboard aids** (M). Sticky keys, slow keys and bounce keys in the compositor's key handler
   (`handle_key`; wlroots does not do these), with the usual shortcuts (Shift five times; hold Shift eight
   seconds) and a settings line. Settings gets Compose key and AltGr choices (XKB `options=`, no compositor
   change).
8. **Magnifier** (M). Compositor zoom (Super+= and Super+-), following the pointer or focus, optional
   invert. Doing it in the compositor's render path works on the lock screen and in games; a screencopy
   client on a layer surface does not.
9. **On-screen keyboard and touch** (L). Compositor touch events first, then a keyboard in the house style
   (GTK 4, layer-shell, input-method-v2 or virtual-keyboard-v1 to type), shown on the sign-in screen, the lock
   screen and when a text field is tapped (text-input-v3 `enable`). Layouts from XKB. Rotation and tablet use
   belong here.
10. **Tk apps** (L, open; see below).
11. **Contrast audit** (S). Measure the palette and fix to 4.5:1 for body text and 3:1 for large text and
    borders.
   **Status: done.** `a11y.audit` and `test_a11y.py` fail below 4.5:1 text, 3:1 borders (7:1 text in high contrast).
   DIM, MUTED and the control border colour were lightened; control borders now use the stronger line.

### Tk

Tk exposes nothing to AT-SPI, so Orca reads a Tk app as one frame with no content, and nothing outside the
app can fix that. The options:

- **A. Port the apps a person needs first to GTK 4**: Spark Settings, Spark Welcome, Spark Files, Spark Store,
  Spark Update, Spark Edit (Spark Terminal is already GTK). GTK 4 gives AT-SPI, input methods, text scaling and
  keyboard navigation. Each port is 5k to 15k lines, about a week each, and the largest cost here.
- **B. Do not block setup on a Tk app**: the `spark-access` command and the shell menu from item 1 set
  everything above without opening Settings. Small. Do this first.
- **C. Leave the rest on Tk and say so**: "Spark apps written in Tk are not read by screen readers."
  Keyboard focus, `Xft.dpi` scaling (already read) and reduced motion work in them.
- Do not build a bridge that scrapes Tk widgets into AT-SPI. It is fragile, large, and nobody would test it.

Minimum honest line for a public release: items 1 to 5 done, option B in, Tk apps listed as not
screen-reader accessible in the release notes. Items 6 to 9 follow.

## What is kept from others on purpose

- **Orca and AT-SPI (`at-spi2-core`)**: the screen reader and the accessibility bus that GTK, Qt, Electron,
  Firefox and LibreOffice already speak, like Mesa for graphics. A screen reader of our own would mean a
  speech stack and a bridge for every toolkit, and blind users would be right not to trust it. What stays
  Spark's job: making them work on Spark's compositor (item 2), the setup menu and the sign-in screen.
- **speech-dispatcher and espeak-ng**: Orca's voices. A better voice can be added later.
- **brltty**: braille displays. Needs nothing from us beyond what the package ships.
- **fcitx5** (not in the image yet): the engines for Chinese, Japanese, Korean and others are years of work.
  Spark owns the compositor protocols and the Settings page only.
- **libxkbcommon and the XKB data**: layouts, dead keys and Compose, already used by GTK and Qt.

## Decisions for the owner

1. Keep Orca and fcitx5 as kept pieces, with Spark's own setup menu on top? (Recommended: yes.)
2. Tk apps: option A (port Settings and Welcome, then others to GTK 4), or B plus C (document it)? A is the
   biggest cost in this brief. B is needed either way.
3. fcitx5 in the base image (about 40 MB with the engines, started only when someone adds a method), or only
   as an optional Spark Store item that needs a new login? Base image is simpler for the sign-in screen.
4. Orca shortcut: Super+Alt+s, or Ctrl+Alt+s? (Orca's own default modifier is Insert or Caps Lock; Spark's
   Caps Lock daemon would need checking.)
5. Screen reader on the sign-in screen: AT-SPI on only after the person turns it on (a root-owned flag, and a
   first sign-in that cannot be read), or always on (larger attack surface before login)? Recommended: only
   when set, and the install screen offers it.
6. High contrast: one extra palette (dark), or also a light one? The house style is dark only today.
7. French (Canada) as the first-run keyboard on a Canadian system, and Compose on the right Alt by default?

## How each part is tested

CI (Fedora 45 container, Xvfb or the headless compositor, a fake D-Bus client):
- Packages present (`rpm -q`) in the image boot test.
- Accessible names: a script walks every GTK 4 window's accessible tree and fails on an unnamed button, an
  unlabeled entry or a duplicated glitch layer.
- Reduced motion and text scale: windows built with the setting on have no glitch timers and scaled CSS.
- Compositor: text-input and input-method round trip with a small Wayland client; keyboard monitor with a
  fake D-Bus listener; sticky and slow keys with wtype and key timing; zoom checked in a grim capture; touch
  with a fake libinput device (the tests already set `WLR_LIBINPUT_NO_DEVICES`).
- Contrast ratios computed from the palette.
- Settings writes the lines the compositor reads (the existing pattern).

Needs a real person (CI cannot show it):
- Orca speaking on the sign-in screen, the lock screen, the shell and a Spark app, in English and French,
  with a real voice. A blind or low-vision tester, not only the author.
- fcitx5 typing Japanese, Chinese and Korean in a GTK app, a browser and an Electron app; candidate window
  position.
- Sticky, slow and bounce keys with someone who needs them.
- The magnifier on a real monitor, and on three monitors.
- The on-screen keyboard on a real touchscreen and tablet, including rotation.
- Canadian French typing (dead keys, `ca multix`) at sign-in and in apps.

## Notes

- I did not run Orca or start anything. What is said about Orca on Wayland comes from the source tree, the
  installed package files and what I know of Orca; check the keyboard-monitor interface and Orca 51's
  Wayland requirements before item 2.
- The compositor README now says wlroots 0.20, like packages.sh.
