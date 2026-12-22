"""Typed calls on Anaconda's D-Bus API, for the Spark Install backend (runs as root).

Every method returns plain Python values. Bus names and interfaces follow the calls the Fedora 45
spike recorded (tests/fixtures). Tasks: subscribe to the task's signals, call Start, wait for
Stopped, Finish, and read GetResult only where the task returns a result. Install tasks run in
turn and report through callbacks; the sync ones block the caller until Stopped.

No subprocess and no shell: every call is a D-Bus method call with typed arguments.
"""

import os
import sys
import time

from gi.repository import Gio, GLib

BOSS = "org.fedoraproject.Anaconda.Boss"
BOSS_PATH = "/org/fedoraproject/Anaconda/Boss"

LOC = "org.fedoraproject.Anaconda.Modules.Localization"
LOC_PATH = "/org/fedoraproject/Anaconda/Modules/Localization"

TZ = "org.fedoraproject.Anaconda.Modules.Timezone"
TZ_PATH = "/org/fedoraproject/Anaconda/Modules/Timezone"

USERS = "org.fedoraproject.Anaconda.Modules.Users"
USERS_PATH = "/org/fedoraproject/Anaconda/Modules/Users"

STORAGE = "org.fedoraproject.Anaconda.Modules.Storage"
STORAGE_PATH = "/org/fedoraproject/Anaconda/Modules/Storage"
DISK_SEL_PATH = "/org/fedoraproject/Anaconda/Modules/Storage/DiskSelection"
DISK_INIT_PATH = "/org/fedoraproject/Anaconda/Modules/Storage/DiskInitialization"
GLOBAL_TREE_PATH = "/org/fedoraproject/Anaconda/Modules/Storage/DeviceTree"

PAYLOADS = "org.fedoraproject.Anaconda.Modules.Payloads"
PAYLOADS_PATH = "/org/fedoraproject/Anaconda/Modules/Payloads"

IFACE_PROPS = "org.freedesktop.DBus.Properties"
IFACE_TASK = "org.fedoraproject.Anaconda.Task"
IFACE_DISK_SEL = STORAGE + ".DiskSelection"
IFACE_DISK_INIT = STORAGE + ".DiskInitialization"
IFACE_PART = STORAGE + ".Partitioning"
IFACE_AUTO = IFACE_PART + ".Automatic"
IFACE_VIEWER = STORAGE + ".DeviceTree.Viewer"
IFACE_RESIZABLE = STORAGE + ".DeviceTree.Resizable"
IFACE_PAYLOADS = PAYLOADS

TIMEZONE_PRIORITY_USER = 90
REFUSED = "Anaconda refused that request."
DEVICE_REFUSED = "That device can't be changed for the install."
# Anaconda's InitializationMode for "keep existing partitions" (CLEAR_PARTITIONS_NONE)
INIT_NONE = 0
CALL_TIMEOUT_MS = 120_000
TASK_TIMEOUT_S = 900
from .logs import LOG_PATHS  # noqa: E402  (the Failed page reads the same list)
from . import mounts  # noqa: E402


class AnacondaError(Exception):
    """Anaconda refused a call or a task failed. The message is fit to show the user."""


def _refused(error):
    """Keep the bus's own words for the log; the window gets a fixed sentence."""
    print(f"spark-install-backend: Anaconda refused a call: {error.message}", file=sys.stderr)
    return AnacondaError(REFUSED)


def _unpack(reply):
    values = reply.unpack()
    if not values:
        return None
    if len(values) == 1:
        return values[0]
    return values


class _Task:
    """One org.fedoraproject.Anaconda.Task. Signals arrive on the main loop (or inside Start in tests)."""

    def __init__(self, anaconda, bus, path):
        self._a = anaconda
        self._bus = bus
        self.path = path
        self.stopped = False
        self.succeeded = False
        self.failed = False
        self.errors = []
        self.steps = 0
        self.on_progress = None
        self.on_stop = None
        self._sub = anaconda._conn.signal_subscribe(
            bus, IFACE_TASK, None, path, None, Gio.DBusSignalFlags.NONE, self._on_signal)

    def _on_signal(self, _conn, _sender, _path, _iface, name, params):
        if name == "ProgressChanged":
            step, message = params.unpack()
            if self.on_progress:
                self.on_progress(step, message)
        elif name == "ErrorRaised":
            message, _detail = params.unpack()
            self.errors.append(message)
        elif name == "Succeeded":
            self.succeeded = True
        elif name == "Failed":
            self.failed = True
        elif name == "Stopped":
            self.stopped = True
            if self.on_stop:
                self.on_stop()

    def start(self):
        self._a._call(self._bus, self.path, IFACE_TASK, "Start")

    def wait(self, timeout_s):
        ctx = GLib.MainContext.default()
        deadline = time.monotonic() + timeout_s
        # A one-second source wakes the loop so the deadline is checked even if nothing arrives.
        wake = GLib.timeout_add_seconds(1, lambda: True)
        try:
            while not self.stopped:
                if self._a.lost:
                    raise AnacondaError("The installer lost its connection to Anaconda.")
                if time.monotonic() > deadline:
                    raise AnacondaError("Anaconda did not finish in time.")
                ctx.iteration(True)
        finally:
            GLib.source_remove(wake)

    def finish(self):
        self._a._call(self._bus, self.path, IFACE_TASK, "Finish")

    def result(self):
        return self._a._call(self._bus, self.path, IFACE_TASK, "GetResult")

    def error_message(self):
        return "; ".join(self.errors)

    def close(self):
        self._a._conn.signal_unsubscribe(self._sub)


class Anaconda:
    """Calls on Anaconda's private bus. `conn` is a Gio.DBusConnection or a test double."""

    def __init__(self, conn, on_gone=None, unmounter=None):
        self._conn = conn
        self._unmounter = unmounter   # mounts.Unmounter in the backend; None leaves mounts alone
        self._trees = {}
        self._selected = set()
        self._lost = False
        self.on_gone = on_gone
        conn.connect("closed", self._closed)

    def _closed(self, *_args):
        self._lost = True
        if self.on_gone:
            self.on_gone()

    @property
    def lost(self):
        """True once Anaconda's bus has closed; no task can finish after that."""
        return self._lost

    # Bus plumbing

    def _raw(self, bus, path, iface, method, params=None):
        return self._conn.call_sync(bus, path, iface, method, params, None,
                                    Gio.DBusCallFlags.NONE, CALL_TIMEOUT_MS, None)

    def _call(self, bus, path, iface, method, params=None):
        try:
            return _unpack(self._raw(bus, path, iface, method, params))
        except GLib.Error as e:
            raise _refused(e) from None

    def _get_variant(self, bus, path, iface, prop):
        reply = self._raw(bus, path, IFACE_PROPS, "Get", GLib.Variant("(ss)", (iface, prop)))
        return reply.get_child_value(0).get_variant()

    def _get(self, bus, path, iface, prop):
        try:
            return self._get_variant(bus, path, iface, prop).unpack()
        except GLib.Error as e:
            raise _refused(e) from None

    def _set(self, bus, path, iface, prop, value):
        self._raw(bus, path, IFACE_PROPS, "Set", GLib.Variant("(ssv)", (iface, prop, value)))

    def _run_sync(self, bus, path, iface, method, want_result=False):
        task = _Task(self, bus, self._call(bus, path, iface, method))
        try:
            task.start()
            task.wait(TASK_TIMEOUT_S)
            if task.failed or not task.succeeded:
                raise AnacondaError(task.error_message() or "Anaconda could not finish this step.")
            task.finish()
            return task.result() if want_result else None
        finally:
            task.close()

    def _tree(self, plan):
        if plan not in self._trees:
            self._trees[plan] = self._call(STORAGE, plan, IFACE_PART, "GetDeviceTree")
        return self._trees[plan]

    # Language, keyboard, time zone

    def languages(self):
        names = self._call(LOC, LOC_PATH, LOC, "GetLanguages")
        return [self._call(LOC, LOC_PATH, LOC, "GetLanguageData", GLib.Variant("(s)", (n,))) for n in names]

    def locales(self, lang):
        ids = self._call(LOC, LOC_PATH, LOC, "GetLocales", GLib.Variant("(s)", (lang,)))
        return [self._call(LOC, LOC_PATH, LOC, "GetLocaleData", GLib.Variant("(s)", (i,))) for i in ids]

    def set_language(self, locale):
        self._call(BOSS, BOSS_PATH, BOSS, "SetLocale", GLib.Variant("(s)", (locale,)))
        self._set(LOC, LOC_PATH, LOC, "Language", GLib.Variant("s", locale))

    def keyboard_layouts(self):
        return self._call(LOC, LOC_PATH, LOC, "GetKeyboardLayouts")

    def set_layouts(self, layouts):
        layouts = list(layouts)
        self._set(LOC, LOC_PATH, LOC, "XLayouts", GLib.Variant("as", layouts))
        self._call(LOC, LOC_PATH, LOC, "SetCompositorLayouts", GLib.Variant("(asas)", (layouts, [])))

    def timezones(self):
        return self._call(TZ, TZ_PATH, TZ, "GetAllValidTimezones")

    def set_timezone(self, tz):
        self._call(TZ, TZ_PATH, TZ, "SetTimezoneWithPriority", GLib.Variant("(sq)", (tz, TIMEZONE_PRIORITY_USER)))
        self._set(TZ, TZ_PATH, TZ, "IsUTC", GLib.Variant("b", False))

    # Account

    def guess_username(self, full_name):
        return self._call(USERS, USERS_PATH, USERS, "GuessUsernameFromFullName", GLib.Variant("(s)", (full_name,)))

    def set_user(self, full_name, user, password):
        # Plain text: Anaconda's Users module hashes it (is-crypted false).
        entry = {
            "name": GLib.Variant("s", user),
            "gecos": GLib.Variant("s", full_name),
            "groups": GLib.Variant("as", ["wheel"]),
            "password": GLib.Variant("s", password),
            "is-crypted": GLib.Variant("b", False),
        }
        self._set(USERS, USERS_PATH, USERS, "Users", GLib.Variant("aa{sv}", [entry]))
        self._set(USERS, USERS_PATH, USERS, "IsRootAccountLocked", GLib.Variant("b", True))

    # Disks

    def scan(self):
        if self._unmounter is not None:
            try:
                self._unmounter.clear()
            except mounts.UnmountError as e:
                print(f"spark-install-backend: could not unmount {e.device}", file=sys.stderr)
                raise AnacondaError(str(e)) from None
        # A scan copies the storage model Anaconda is using, and that is the applied plan while one
        # is applied: the scan would then show the planned layout, not the disks (50968487209:
        # gui-038). The plan is dropped first; the Disk page sends its choice again after a re-check.
        self._call(STORAGE, STORAGE_PATH, STORAGE, "ResetPartitioning")
        self._run_sync(STORAGE, STORAGE_PATH, STORAGE, "ScanDevicesWithTask")

    def usable_disks(self):
        return self._call(STORAGE, DISK_SEL_PATH, IFACE_DISK_SEL, "GetUsableDisks")

    def devices(self):
        names = self._call(STORAGE, GLOBAL_TREE_PATH, IFACE_VIEWER, "GetDevices")
        return {n: self._call(STORAGE, GLOBAL_TREE_PATH, IFACE_VIEWER, "GetDeviceData", GLib.Variant("(s)", (n,)))
                for n in names}

    def format_data(self, devices):
        """GetFormatData for each named device: the filesystem type, label and, where Anaconda
        knows it, the smallest size the partition can shrink to ("min-size", bytes)."""
        return {n: self._call(STORAGE, GLOBAL_TREE_PATH, IFACE_VIEWER, "GetFormatData", GLib.Variant("(s)", (n,)))
                for n in devices}

    def select_disks(self, disks):
        usable = set(self.usable_disks())
        if any(d not in usable for d in disks):
            raise AnacondaError("That disk can't be used for the install.")
        self._set(STORAGE, DISK_SEL_PATH, IFACE_DISK_SEL, "SelectedDisks", GLib.Variant("as", list(disks)))
        self._selected = set(disks)

    def _check_device(self, dev):
        """Refuse a device unless every disk under it is selected and nothing on the way is protected."""
        roots = set()
        self._collect_roots(dev, roots, 0)
        if not roots or not roots <= self._selected:
            raise AnacondaError(DEVICE_REFUSED)

    def _collect_roots(self, dev, roots, depth):
        if depth > 8:
            raise AnacondaError(DEVICE_REFUSED)
        data = self._call(STORAGE, GLOBAL_TREE_PATH, IFACE_VIEWER, "GetDeviceData", GLib.Variant("(s)", (dev,)))
        if data.get("protected"):
            raise AnacondaError(DEVICE_REFUSED)
        if data.get("is-disk"):
            roots.add(dev)
            return
        parents = list(data.get("parents", []))
        if not parents:
            raise AnacondaError(DEVICE_REFUSED)
        for parent in parents:
            self._collect_roots(parent, roots, depth + 1)

    def new_plan(self, mode):
        self._set(STORAGE, DISK_INIT_PATH, IFACE_DISK_INIT, "InitializationMode", GLib.Variant("i", mode))
        return self._call(STORAGE, STORAGE_PATH, STORAGE, "CreatePartitioning", GLib.Variant("(s)", ("AUTOMATIC",)))

    def is_shrinkable(self, plan, dev):
        self._check_device(dev)
        return bool(self._call(STORAGE, self._tree(plan), IFACE_RESIZABLE, "IsDeviceShrinkable",
                               GLib.Variant("(s)", (dev,))))

    def size_limits(self, plan, dev):
        """(smallest, largest) size in bytes the partition can have. GetFormatData has no minimum
        in Anaconda 45 (anaconda-core 45.30); this call on the resizable interface has."""
        self._check_device(dev)
        limits = self._call(STORAGE, self._tree(plan), IFACE_RESIZABLE, "GetDeviceSizeLimits",
                            GLib.Variant("(s)", (dev,)))
        return [int(limits[0]), int(limits[1])]

    def shrink(self, plan, dev, size):
        self._check_device(dev)
        self._call(STORAGE, self._tree(plan), IFACE_RESIZABLE, "ShrinkDevice", GLib.Variant("(st)", (dev, size)))

    def remove(self, plan, dev):
        self._check_device(dev)
        self._call(STORAGE, self._tree(plan), IFACE_RESIZABLE, "RemoveDevice", GLib.Variant("(s)", (dev,)))

    def set_encryption(self, plan, passphrase):
        raw = self._get_variant(STORAGE, plan, IFACE_AUTO, "Request")
        request = {}
        for i in range(raw.n_children()):
            entry = raw.get_child_value(i)
            request[entry.get_child_value(0).get_string()] = entry.get_child_value(1).get_variant()
        request["encrypted"] = GLib.Variant("b", passphrase is not None)
        self._set(STORAGE, plan, IFACE_AUTO, "Request", GLib.Variant("a{sv}", request))
        self._call(STORAGE, plan, IFACE_AUTO, "SetPassphrase", GLib.Variant("(s)", (passphrase or "",)))

    def apply(self, plan):
        self._run_sync(STORAGE, plan, IFACE_PART, "ConfigureWithTask")
        self._call(STORAGE, STORAGE_PATH, STORAGE, "ApplyPartitioning", GLib.Variant("(o)", (plan,)))
        report = self._run_sync(STORAGE, plan, IFACE_PART, "ValidateWithTask", want_result=True) or {}
        return {"errors": list(report.get("error-messages", [])),
                "warnings": list(report.get("warning-messages", []))}

    def actions(self, plan):
        return self._call(STORAGE, self._tree(plan), IFACE_VIEWER, "GetActions")

    def free_space(self, disks):
        return int(self._call(STORAGE, GLOBAL_TREE_PATH, IFACE_VIEWER, "GetDiskFreeSpace",
                              GLib.Variant("(as)", (list(disks),))))

    def required_size(self):
        payload_space = self._call(PAYLOADS, PAYLOADS_PATH, IFACE_PAYLOADS, "CalculateRequiredSpace")
        return int(self._call(STORAGE, GLOBAL_TREE_PATH, IFACE_VIEWER, "GetRequiredDeviceSize",
                              GLib.Variant("(t)", (payload_space,))))

    # Install

    def install(self, on_progress, on_done):
        """Start the install. on_progress(step, steps, message) per ProgressChanged; on_done(ok, message) once."""
        paths = self._call(BOSS, BOSS_PATH, BOSS, "InstallWithTasks")
        if not paths:
            raise AnacondaError("Anaconda has no install step to run.")
        self._install_from(list(paths), 0, on_progress, on_done)

    def _install_from(self, paths, index, on_progress, on_done):
        if index == len(paths):
            on_done(True, "")
            return
        task = _Task(self, BOSS, paths[index])
        handled = []

        def stopped():
            if handled:
                return
            handled.append(True)
            task.close()
            if task.failed or not task.succeeded:
                on_done(False, task.error_message() or self._pending_error())
                return
            try:
                task.finish()
            except AnacondaError as e:
                on_done(False, str(e))
                return
            self._install_from(paths, index + 1, on_progress, on_done)

        task.on_stop = stopped
        task.on_progress = lambda step, message: on_progress(step, task.steps, message)
        try:
            task.start()
            task.steps = self._get(BOSS, paths[index], IFACE_TASK, "Steps")
        except AnacondaError as e:
            # Raised from a signal callback, nothing above would report it: close and say so.
            handled.append(True)
            task.close()
            on_done(False, str(e))
            return
        if task.stopped:
            stopped()

    def _pending_error(self):
        try:
            return self._get(BOSS, BOSS_PATH, BOSS, "PendingErrorMessage") or "Anaconda could not finish the install."
        except AnacondaError:
            return "Anaconda could not finish the install."

    def quit(self):
        self._call(BOSS, BOSS_PATH, BOSS, "Quit")

    def log_paths(self):
        return [p for p in LOG_PATHS if os.path.exists(p)]
