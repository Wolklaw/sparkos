# Spark Install

Spark Install is the window SparkOS's installer shows in the live session. It replaces Anaconda's
web UI. The user picks the language, keyboard and time zone, the disk and what to do with it, an
account and a look, reviews the plan, and installs. The install itself is Anaconda's: Spark Install
asks Anaconda to do the storage, the payload and the users, and shows the progress.

The pages are Welcome, Keyboard, Time zone, Disk, Account, Look, Review, Progress, Done, and a
Failed page for when something stops. Every sentence is in English and French. The guide for users
is [docs/install.md](../../docs/install.md).

## What runs where

- **The window** (`spark-install`, `sparkinstall/`) runs as `liveuser` in the live session. GTK 4,
  full screen. It holds no install logic: it asks the backend and draws the answers.
- **The backend** (`spark-install-backend`) runs as root. The window starts it through
  `pkexec` with one fixed program, `spark-install-backend-start` (polkit action
  `dev.wolklaw.spark.install.liveinst`), which takes no arguments. That program runs Anaconda's
  `liveinst`, which starts the backend as its web UI launcher.
- **Anaconda** runs its own D-Bus services on a private bus, started by `liveinst`.

## How the window talks to Anaconda

1. The window connects to `/run/spark-install/backend.sock`: one JSON request per line, one reply
   per request, and events (progress, done, gone). The socket accepts one client, and only the
   owner's user id (SO_PEERCRED) (`server.py`, `client.py`).
2. The backend checks every request before it goes anywhere. The call must be on the list
   (`server.CALLS`), the argument count and types must match, and each value must pass its pattern.
   Anything else is refused with a sentence, and nothing reaches Anaconda.
3. The backend makes typed D-Bus method calls to Anaconda (`anaconda.py`): the Boss, Localization,
   Timezone, Users, Storage and Payloads modules, and the Task interface for the long steps
   (subscribe to the task's signals, call Start, wait for Stopped, read the result). There is no
   shell and no subprocess in that path.
4. The storage pages read Anaconda's device tree (devices, formats, what can shrink and how far,
   free space), and send the plan back as Anaconda's partitioning request. The disk check before
   Install asks Anaconda again, so a changed disk is caught.

Shared pieces (`lang`, `a11y`, `palettes`) come from `files/spark-common/`. `vendor.sh` copies them
into the package at build time (`common.txt` lists them).

## The risk: Fedora changes Anaconda's D-Bus API

Anaconda's D-Bus interfaces are not a stable public API. A Fedora or Anaconda update can rename a
method or property, or change an argument. One example already came up: Anaconda 45.30 has no
`RequiredSpace` property (the call is `Payloads.CalculateRequiredSpace`), and the window failed on
the Disk page until that was fixed.

Two checks catch this:

- **Unit tests** (`tests/`) run every page against recorded answers in `tests/fixtures/`, taken from
  the Fedora 45 spike. The fakes apply the backend's own argument checks, so a call the backend
  would refuse fails the test too.
- **The install test** (`.github/workflows/installer-install-test.yml`, leg `spark-install-gui`)
  boots each installer ISO in a VM, lets Spark Install open on its own, and drives the window with
  the keyboard and OCR through every page to Done, Restart, and a boot of the installed disk. The
  driver (`.github/scripts/install-test/drive-spark-install.py`) prints the window's session log,
  the backend's call trace and Anaconda's tracebacks into the run's serial log when a step fails.
  A refused call shows up there with its name. The check runs when the install test runs on an ISO,
  so a Fedora change is caught at the next such run, not the day Fedora ships it.

## Status

Proven in CI (the `spark-install-gui` leg, install-test run 51011871628): a window install on a
Windows-style disk. It chose "Make room", shrank the NTFS partition from 40 to 21 GB, installed
SparkOS into the free space, and the installed disk booted to the light sign-in screen with the
look the window picked. The Review and Install steps, Done and Restart work in that run.

Not tested yet: an encrypted install, Save logs and Close on the Failed page, the window's whole-disk
and free-space choices, and Restart from the kiosk outside the test. The screenshots under
`tests/` are drawn with recorded answers, not from a real install.

## Tests and screenshots

```
cd installer/spark-install
python3 -m unittest discover -s tests -v          # needs a display (xvfb-run -a)
SPARK_SHOT_DIR=/some/folder python3 -m unittest discover -s tests -p test_screenshots.py
```

`test_screenshots.py` draws every page, in English and French, in the four looks (dark or light,
glitch on or off), into `SPARK_SHOT_DIR`. It fails if a page reports an accessibility problem
(`a11y.problems`). It is skipped without that variable or without a display.
