# GD Tablet

A kiosk app for the venue's Android tablets. It is the device owner, locks the tablet to itself, and shows the venue's own
GestionDirecte install full screen. It reports to the Spark Connect hub and takes a few commands back. It is a separate
Android app, not part of the SparkOS image.

Status: first version. It builds and the plain-Java tests pass. It has **not been run on a tablet or an emulator yet** (see
"Not done yet").

No venue address, hostname, IP, account or client name is in this repository. All of it arrives at provisioning.

## What it does

- **Kiosk.** After `dpm set-device-owner`, the app puts itself in lock-task mode: no status-bar pull-down, no home, no recents, no
  settings, no keyguard. It is the persistent home app, and it also starts on `BOOT_COMPLETED`. Back moves inside the web app only.
- **One site.** A full-screen WebView of the venue's URL. Links to other hosts are blocked, bad certificates are never clicked
  through, file access is off. If the page fails to load it retries every 15 s.
- **Sign-in switching.** The tablet runs as its department's generic account. A head taps **Sign in as me** and uses their own
  login on the venue's page. After the idle time (default 5 minutes, 1 to 120, set at provisioning) with no touch, or when they
  tap **Sign out**, or when the hub sends `generic`, the app goes back to the generic account.
- **Hub.** Reports and takes commands over HTTPS, `SCHUB1` protocol (see below).
- **"Being viewed" banner.** A strip across the top that the hub can switch on and off.

### How sign-in switching works (the choice)

The venue's web app is not ours, so the app never talks to its login API. Instead:

1. **Leaving the generic account or going back:** clear the WebView's cookies, localStorage, sessionStorage, IndexedDB, cache,
   history and form data, then load the start URL again. The web app sees a browser with no session.
2. **Generic mode:** the generic user name and password are stored on the device, encrypted with an AES-256-GCM key that lives in the
   Android Keystore (never leaves it). When the page shows a visible password field, the app fills the generic account in and submits
   it. If the site uses HTTP authentication it answers that instead. It tries at most 3 times per page wipe, then stops and reports
   "generic sign-in failed" in `last_error`, so a wrong password is not hammered into the web app.
3. **Head mode:** the app fills nothing. The head sees the venue's normal login page and types their own account.
4. A tablet that restarts while a head is signed in wipes the session first and comes back as generic.

What I chose and why: wipe-and-reload with a stored, Keystore-encrypted generic account entered at provisioning. The alternative
(a hub-issued token, or a login API) needs a change in GestionDirecte; this does not. The cost: the autofill is a heuristic (a
script that finds a visible password field and its user field, sets the value the way a user would, and submits). It must be tested
against the real login page; if that page differs, only `LoginScript.java` changes.

## Provisioning

You need: a factory-reset tablet with no Google account and no other user (`dpm set-device-owner` refuses otherwise), USB debugging
on, and a PC with `adb`. Use a staging tablet first.

1. Build: `bash gd-tablet/build.sh` (see "Build"). Install: `adb install gd-tablet/dist/GDTablet.apk`.
2. Make the config file (JSON, kept off git; it holds the generic password and the hub key):

   ```json
   {
     "url": "https://<the venue's GestionDirecte address>/",
     "credential": "sc1.<the line the hub printed once at enrollment>",
     "generic_user": "<department account>",
     "generic_password": "<its password>",
     "idle_minutes": 5,
     "label": "<department name, shown on the bar>"
   }
   ```

   `url` must be https. `credential` is optional (a tablet without it works as a plain kiosk and does not report). `generic_*`
   are both or neither.
3. Push it where the app reads it once and then deletes it:
   `adb push gd-config.json /sdcard/Android/data/dev.wolklaw.gdtablet/files/gd-config.json`
   (run `adb shell am start -n dev.wolklaw.gdtablet/.MainActivity` once first so the folder exists), or leave it out and type the
   same values into the setup form on the tablet. The form works too and is the only way if you have no adb after step 4.
4. Set Wi-Fi now. The kiosk blocks Wi-Fi changes (`DISALLOW_CONFIG_WIFI`).
5. Make it the device owner: `adb shell dpm set-device-owner dev.wolklaw.gdtablet/.AdminReceiver`.
6. Start the app. It saves the setup encrypted, locks the tablet and loads the page. Reboot once to check it comes back by itself.

The setup is only read from outside when the tablet has none saved. To change it, factory-reset the tablet (or `adb shell dpm
remove-active-admin` while still testable). To end kiosk mode for service: a hub command to release the device owner is not built
(see below); today it is a factory reset.

## Hub protocol

It speaks the `SCHUB1` protocol of the Spark Connect hub (`spark-connect-hub` branch). Every request is signed with the per-device
key (HMAC-SHA256 over the method, path, key id, time, nonce and body hash); every response must be signed back or the tablet
ignores it. Only HTTPS, only outbound: the tablet dials the hub with `POST /v1/poll` (25 s long-poll) and nothing listens on it.
All of it sits in one class, `HubLink.java`; `HubProto.java` mirrors `hubproto.py`, and the tests check it against signatures
the hub's own Python produced.

Probe the tablet sends: app version, URL reachable, battery percent and charging, Wi-Fi connected and signal, mode (`generic` or
`head`), banner on or off, device-owner and lock-task state, last error, last page load.

Commands it accepts (and nothing else): `reload`, `generic`, `restart_app`, `banner` with `"on": true|false`. A command
whose `expires` has passed is dropped, and the same command id never runs twice.

**Needs a hub change.** The hub's `check_command` today only allows `restart` and `logs` for a service `unit`. Until the hub
allows these four tablet actions (and stores `kind: "tablet"` probes), a real hub will refuse them. The tablet side is done.

## Build

No Gradle. `build.sh` uses the Android SDK command-line tools, `javac` (`--release 8`), `d8`, `aapt2`, `zipalign` and
`apksigner`, like Nova. It reuses `~/.local/share/nova-build` read-only, or `~/.local/share/gd-tablet-build` if you put an SDK
there. The first build makes a **new signing key** in `gd-tablet/keystore/` (ignored by git). Back it up: a tablet only accepts
updates signed with the same key.

- `bash gd-tablet/build.sh` makes `dist/GDTablet.apk` for real tablets (https only).
- `GD_DEV=1 bash gd-tablet/build.sh` makes `dist/GDTablet-dev.apk` (http allowed, `testOnly`) for an emulator and the test page.
  Never put the dev build on a real tablet.

## Tests

`bash gd-tablet/test/run.sh` runs 99 plain-Java checks on the JVM, no device needed: the idle sign-out timer, the login guard,
config parsing, command handling, the status payload, the signing vectors against the hub's Python, and the poll loop against a
fake hub on loopback (commands run once, expired ones dropped, a refused key is fatal, an unsigned reply is rejected, the hub being
down is retried).

Emulator test (needs the Androidbox "Linux test" instance running, started from the Androidbox window): build the dev APK, run
`python3 gd-tablet/test-page/server.py` (accounts `department` / `dept-pass` and `head` / `head-pass`, all invented), install the
dev APK, `dpm set-device-owner`, push a config with `"url": "http://10.0.2.2:8099/"`, `"generic_user": "department"`,
`"generic_password": "dept-pass"`, `"idle_minutes": 1`. Then check that home, back and recents stay in the app, that the
page shows `department`, that **Sign in as me** then a login as `head` shows `head` and returns to `department` after a minute,
and that the hub's `reload` works (Java `FakeHub` in the tests is the model for a stand-in hub).

## Next step: mirror and control

Left ready, not built: `MainActivity.setViewed(boolean)` shows the banner and calls the `ViewHook` (`ViewHook.java`,
`MainActivity.setViewHook`). The mirror step should call `setViewed(true)` when a session starts and `false` when it ends, so the
banner is on whenever the screen is watched or controlled. Still to build: screen capture and a way to send input (a
MediaProjection or WebView-snapshot stream, and taps injected into the WebView), a new hub endpoint for it, and a rule that
control is refused unless the banner is on.

## Not done yet

- Not run on a device or emulator. The "Linux test" Androidbox instance was off, so nothing here is proven on Android yet: lock-task
  holding, boot restart, the Keystore store, the autofill and the `restart_app` command (alarm, then exit) are untested. The pure
  logic is covered by the JVM tests; the Android glue is only compiled.
- The generic autofill has not been tried against the real GestionDirecte login page.
- The hub does not yet accept the tablet commands (see above).
- No command to release the device owner or to change the setup remotely.
- No Samsung Knox. Plain device-owner policy only; Knox needs the owner's approval first.
- Updates: no auto-update; a new APK goes on with `adb install -r`.
