import os
import tempfile
import time
import unittest

import fakes
from fakes import reply, fixture
from gi.repository import GLib

from sparkinstall import anaconda as A

V = GLib.Variant
PART = "/org/fedoraproject/Anaconda/Modules/Storage/Partitioning/1"
TREE = "/org/fedoraproject/Anaconda/Modules/Storage/DeviceTree/1"
TASK_CFG = "/org/fedoraproject/Anaconda/Modules/Storage/Task/3"
TASK_VAL = "/org/fedoraproject/Anaconda/Modules/Storage/Task/4"
BOSS_TASK = "/org/fedoraproject/Anaconda/Boss/Task/2"
PASSWORD = "correct horse battery"


def pump(predicate, timeout=5.0):
    ctx = GLib.MainContext.default()
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("timed out waiting on the main loop")
        ctx.iteration(False)
        time.sleep(0.001)


def method_calls(bus, names):
    return [c for c in bus.calls if c[3] in names]


def device(name, parents, is_disk=False, protected=False):
    return {"device-id": name, "is-disk": is_disk, "parents": parents, "path": f"/dev/{name}",
            "protected": protected, "type": "disk" if is_disk else "partition"}


class FakeUnmounter:
    """Records clear() calls; raises the given error instead when set."""

    def __init__(self, error=None, order=None):
        self.error = error
        self.calls = 0
        self.order = order

    def clear(self):
        self.calls += 1
        if self.order is not None:
            self.order.append("unmount")
        if self.error is not None:
            raise self.error


class AnacondaTest(unittest.TestCase):
    def setUp(self):
        self.bus = fakes.FakeBus()
        self.unmounter = FakeUnmounter()
        self.ana = A.Anaconda(self.bus, unmounter=self.unmounter)
        # nvme0n1 is the install disk; vda is usable but never selected; sda carries the live medium.
        self.tree = dict(fixture("storage_get_device_data")["reply"])
        self.tree.update({
            "vda": device("vda", [], is_disk=True),
            "vda1": device("vda1", ["vda"]),
            "sda": device("sda", [], is_disk=True),
            "sda1": device("sda1", ["sda"], protected=True),
        })
        self.bus.answers[(A.DISK_SEL_PATH, "GetUsableDisks")] = reply(["nvme0n1", "vda"])
        self.bus.answers[(A.GLOBAL_TREE_PATH, "GetDeviceData")] = lambda p: reply(self.tree[p.unpack()[0]])
        self.bus.answers[(PART, "GetDeviceTree")] = reply(TREE)
        self.bus.answers[(TREE, "IsDeviceShrinkable")] = reply(True)
        self.bus.answers[(A.STORAGE_PATH, "ResetPartitioning")] = lambda _p: GLib.Variant("()", ())

    def succeed_on_start(self, path):
        def run():
            self.bus.emit(path, "Succeeded")
            self.bus.emit(path, "Stopped")
        self.bus.on_start[path] = run

    def test_new_plan_sets_mode_then_creates_automatic(self):
        self.bus.answers[(A.STORAGE_PATH, "CreatePartitioning")] = reply(PART)
        plan = self.ana.new_plan(0)
        self.assertEqual(plan, PART)
        names = self.bus.methods()
        set_index = next(i for i, c in enumerate(self.bus.calls)
                         if c[3] == "Set" and c[4].get_child_value(1).get_string() == "InitializationMode")
        create_index = names.index("CreatePartitioning")
        self.assertLess(set_index, create_index)
        mode_value = self.bus.calls[set_index][4].get_child_value(2).get_variant()
        self.assertEqual(mode_value.get_type_string(), "i")
        self.assertEqual(mode_value.unpack(), 0)
        self.assertEqual(self.bus.calls[create_index][4].unpack(), ("AUTOMATIC",))

    def test_apply_runs_configure_apply_validate_in_order(self):
        report = fixture("storage_validate_task_run")["reply"]["report"]
        self.bus.answers[(PART, "ConfigureWithTask")] = reply(TASK_CFG)
        self.bus.answers[(PART, "ValidateWithTask")] = reply(TASK_VAL)
        self.bus.answers[(TASK_VAL, "GetResult")] = reply({
            "error-messages": report["error-messages"],
            "warning-messages": report["warning-messages"],
        })
        self.succeed_on_start(TASK_CFG)
        self.succeed_on_start(TASK_VAL)
        result = self.ana.apply(PART)
        self.assertEqual(result, {"errors": report["error-messages"], "warnings": report["warning-messages"]})
        order = [c[3] for c in self.bus.calls
                 if c[3] in ("ConfigureWithTask", "Start", "ApplyPartitioning", "ValidateWithTask", "GetResult")]
        self.assertEqual(order, ["ConfigureWithTask", "Start", "ApplyPartitioning",
                                 "ValidateWithTask", "Start", "GetResult"])

    def test_apply_returns_validation_errors(self):
        self.bus.answers[(PART, "ConfigureWithTask")] = reply(TASK_CFG)
        self.bus.answers[(PART, "ValidateWithTask")] = reply(TASK_VAL)
        self.bus.answers[(TASK_VAL, "GetResult")] = reply({"error-messages": ["Pas assez d'espace"],
                                                           "warning-messages": []})
        self.succeed_on_start(TASK_CFG)
        self.succeed_on_start(TASK_VAL)
        self.assertEqual(self.ana.apply(PART), {"errors": ["Pas assez d'espace"], "warnings": []})

    def test_apply_stops_when_configure_fails(self):
        self.bus.answers[(PART, "ConfigureWithTask")] = reply(TASK_CFG)

        def fail():
            self.bus.emit(TASK_CFG, "ErrorRaised", V("(ss)", ("Le stockage est verrouillé", "")))
            self.bus.emit(TASK_CFG, "Failed")
            self.bus.emit(TASK_CFG, "Stopped")
        self.bus.on_start[TASK_CFG] = fail
        with self.assertRaises(A.AnacondaError) as ctx:
            self.ana.apply(PART)
        self.assertEqual(str(ctx.exception), "Le stockage est verrouillé")
        self.assertNotIn("ApplyPartitioning", self.bus.methods())

    def test_set_user_is_admin(self):
        self.ana.set_user("Élodie Test", "etest", PASSWORD)
        users = [c for c in self.bus.calls if c[3] == "Set" and c[4].get_child_value(1).get_string() == "Users"]
        value = users[0][4].get_child_value(2).get_variant().unpack()
        self.assertEqual(value, [{"name": "etest", "gecos": "Élodie Test", "groups": ["wheel"],
                                  "password": PASSWORD, "is-crypted": False}])

    def test_install_forwards_progress_and_success(self):
        self.bus.answers[(A.BOSS_PATH, "InstallWithTasks")] = reply([BOSS_TASK])
        self.bus.props[(BOSS_TASK, A.IFACE_TASK, "Steps")] = V("i", 49)
        progress, done = [], []
        self.ana.install(lambda step, steps, msg: progress.append((step, steps, msg)),
                         lambda ok, msg: done.append((ok, msg)))
        self.bus.emit(BOSS_TASK, "ProgressChanged", V("(is)", (1, "Installation du système")))
        self.bus.emit(BOSS_TASK, "Succeeded")
        self.bus.emit(BOSS_TASK, "Stopped")
        self.assertEqual(progress, [(1, 49, "Installation du système")])
        self.assertEqual(done, [(True, "")])
        self.assertIn("Finish", self.bus.methods())

    def test_install_failure_reports_the_error(self):
        self.bus.answers[(A.BOSS_PATH, "InstallWithTasks")] = reply([BOSS_TASK])
        self.bus.props[(BOSS_TASK, A.IFACE_TASK, "Steps")] = V("i", 49)
        done = []
        self.ana.install(lambda *a: None, lambda ok, msg: done.append((ok, msg)))
        self.bus.emit(BOSS_TASK, "ErrorRaised", V("(ss)", ("Échec du déploiement", "")))
        self.bus.emit(BOSS_TASK, "Failed")
        self.bus.emit(BOSS_TASK, "Stopped")
        self.assertEqual(done, [(False, "Échec du déploiement")])

    def test_stopped_arriving_after_start_returns_completes_the_install(self):
        self.bus.answers[(A.BOSS_PATH, "InstallWithTasks")] = reply([BOSS_TASK])
        self.bus.props[(BOSS_TASK, A.IFACE_TASK, "Steps")] = V("i", 49)
        self.succeed_on_start(BOSS_TASK)
        done = []
        self.ana.install(lambda *a: None, lambda ok, msg: done.append((ok, msg)))
        self.assertEqual(done, [])
        pump(lambda: bool(done))
        self.assertEqual(done, [(True, "")])

    def test_second_task_that_will_not_start_reports_failure(self):
        second = "/org/fedoraproject/Anaconda/Boss/Task/3"
        self.bus.answers[(A.BOSS_PATH, "InstallWithTasks")] = reply([BOSS_TASK, second])
        self.bus.props[(BOSS_TASK, A.IFACE_TASK, "Steps")] = V("i", 49)
        self.bus.props[(second, A.IFACE_TASK, "Steps")] = V("i", 3)
        self.succeed_on_start(BOSS_TASK)
        self.bus.errors[(second, "Start")] = "org.freedesktop.DBus.Error.Failed: internal detail"
        done = []
        self.ana.install(lambda *a: None, lambda ok, msg: done.append((ok, msg)))
        pump(lambda: bool(done))
        self.assertEqual(done, [(False, "Anaconda refused that request.")])

    def test_bus_error_text_is_not_shown_to_the_window(self):
        self.bus.errors[(A.BOSS_PATH, "SetLocale")] = "org.freedesktop.DBus.Error.Failed: internal detail"
        with self.assertRaises(A.AnacondaError) as ctx:
            self.ana.set_language("fr_FR.UTF-8")
        self.assertEqual(str(ctx.exception), "Anaconda refused that request.")

    def test_steps_that_cannot_be_read_reports_failure(self):
        self.bus.answers[(A.BOSS_PATH, "InstallWithTasks")] = reply([BOSS_TASK])
        self.bus.errors[(BOSS_TASK, "Steps")] = "Steps illisibles"
        done = []
        self.ana.install(lambda *a: None, lambda ok, msg: done.append((ok, msg)))
        self.assertEqual(done, [(False, "Anaconda refused that request.")])

    def test_bus_closing_during_a_task_ends_the_wait(self):
        path = "/org/fedoraproject/Anaconda/Modules/Storage/Task/2"
        self.bus.answers[(A.STORAGE_PATH, "ScanDevicesWithTask")] = reply(path)

        def drop_the_bus():
            for callback in self.bus.closed_callbacks:
                callback(self.bus)
        self.bus.on_start[path] = drop_the_bus
        saved = A.TASK_TIMEOUT_S
        A.TASK_TIMEOUT_S = 3
        try:
            with self.assertRaises(A.AnacondaError) as ctx:
                self.ana.scan()
        finally:
            A.TASK_TIMEOUT_S = saved
        self.assertEqual(str(ctx.exception), "The installer lost its connection to Anaconda.")

    def test_scan_runs_the_task_and_finishes_it(self):
        self.bus.answers[(A.STORAGE_PATH, "ScanDevicesWithTask")] = reply("/org/fedoraproject/Anaconda/Modules/Storage/Task/2")
        self.succeed_on_start("/org/fedoraproject/Anaconda/Modules/Storage/Task/2")
        self.assertIsNone(self.ana.scan())
        self.assertIn("Finish", self.bus.methods())

    def test_scan_drops_the_applied_plan_first(self):
        self.bus.answers[(A.STORAGE_PATH, "ScanDevicesWithTask")] = reply("/org/fedoraproject/Anaconda/Modules/Storage/Task/2")
        self.succeed_on_start("/org/fedoraproject/Anaconda/Modules/Storage/Task/2")
        self.ana.scan()
        methods = self.bus.methods()
        self.assertLess(methods.index("ResetPartitioning"), methods.index("ScanDevicesWithTask"))

    def test_scan_unmounts_before_the_scan_task_starts(self):
        order = []
        self.unmounter.order = order
        self.bus.answers[(A.STORAGE_PATH, "ScanDevicesWithTask")] = reply("/org/fedoraproject/Anaconda/Modules/Storage/Task/2")
        task = "/org/fedoraproject/Anaconda/Modules/Storage/Task/2"

        def run():
            order.append("scan")
            self.bus.emit(task, "Succeeded")
            self.bus.emit(task, "Stopped")
        self.bus.on_start[task] = run
        self.ana.scan()
        self.assertEqual(order, ["unmount", "scan"])

    def test_a_failed_unmount_stops_the_scan_and_names_the_partition(self):
        from sparkinstall import mounts
        self.unmounter.error = mounts.UnmountError("/dev/nvme0n1p3", "Could not unmount /dev/nvme0n1p3 (EN) | FR")
        with self.assertRaises(A.AnacondaError) as ctx:
            self.ana.scan()
        self.assertEqual(str(ctx.exception), "Could not unmount /dev/nvme0n1p3 (EN) | FR")
        self.assertNotIn("ScanDevicesWithTask", self.bus.methods())

    def test_scan_without_an_unmounter_still_scans(self):
        plain = A.Anaconda(self.bus)
        self.bus.answers[(A.STORAGE_PATH, "ScanDevicesWithTask")] = reply("/org/fedoraproject/Anaconda/Modules/Storage/Task/2")
        self.succeed_on_start("/org/fedoraproject/Anaconda/Modules/Storage/Task/2")
        self.assertIsNone(plain.scan())

    def test_usable_disks_and_select_disks_refuses_others(self):
        self.bus.answers[(A.DISK_SEL_PATH, "GetUsableDisks")] = reply(["nvme0n1", "vda"])
        self.assertEqual(self.ana.usable_disks(), ["nvme0n1", "vda"])
        with self.assertRaises(A.AnacondaError):
            self.ana.select_disks(["sda"])
        self.assertNotIn("Set", self.bus.methods())
        self.ana.select_disks(["nvme0n1"])
        sel = [c for c in self.bus.calls if c[3] == "Set" and c[4].get_child_value(1).get_string() == "SelectedDisks"]
        self.assertEqual(sel[0][4].get_child_value(2).get_variant().unpack(), ["nvme0n1"])

    def test_devices_reads_device_data_for_each_device(self):
        data = fixture("storage_get_device_data")["reply"]
        names = list(data.keys())
        self.bus.answers[(A.GLOBAL_TREE_PATH, "GetDevices")] = reply(names)
        self.bus.answers[(A.GLOBAL_TREE_PATH, "GetDeviceData")] = lambda p: reply(data[p.unpack()[0]])
        devices = self.ana.devices()
        self.assertEqual(set(devices), set(names))
        self.assertEqual(devices["nvme0n1"]["device-id"], "nvme0n1")
        self.assertTrue(devices["nvme0n1"]["is-disk"])

    def test_plan_calls_use_the_plan_device_tree(self):
        self.ana.select_disks(["nvme0n1"])
        self.bus.answers[(TREE, "GetActions")] = reply(fixture("storage_get_actions")["reply"])
        self.assertTrue(self.ana.is_shrinkable(PART, "nvme0n1p3"))
        self.ana.shrink(PART, "nvme0n1p3", 21474836480)
        self.ana.remove(PART, "nvme0n1p4")
        actions = self.ana.actions(PART)
        self.assertEqual(actions, fixture("storage_get_actions")["reply"])
        shrink = next(c for c in self.bus.calls if c[3] == "ShrinkDevice")
        self.assertEqual(shrink[1], TREE)
        self.assertEqual(shrink[4].unpack(), ("nvme0n1p3", 21474836480))
        self.assertEqual(self.bus.methods().count("GetDeviceTree"), 1)

    def test_devices_on_a_selected_disk_can_change(self):
        self.ana.select_disks(["nvme0n1"])
        self.assertTrue(self.ana.is_shrinkable(PART, "nvme0n1p3"))
        self.ana.shrink(PART, "nvme0n1p3", 1048576)
        self.ana.remove(PART, "nvme0n1p4")
        self.assertEqual(self.bus.methods().count("RemoveDevice"), 1)
        self.assertEqual(self.bus.methods().count("ShrinkDevice"), 1)

    def test_devices_on_an_unselected_disk_are_refused(self):
        self.ana.select_disks(["nvme0n1"])
        with self.assertRaises(A.AnacondaError):
            self.ana.is_shrinkable(PART, "vda1")
        with self.assertRaises(A.AnacondaError):
            self.ana.shrink(PART, "vda1", 1048576)
        with self.assertRaises(A.AnacondaError):
            self.ana.remove(PART, "vda1")
        self.assertNotIn("RemoveDevice", self.bus.methods())
        self.assertNotIn("ShrinkDevice", self.bus.methods())

    def test_protected_device_is_refused_even_on_a_selected_disk(self):
        self.bus.answers[(A.DISK_SEL_PATH, "GetUsableDisks")] = reply(["nvme0n1", "sda"])
        self.ana.select_disks(["nvme0n1", "sda"])
        with self.assertRaises(A.AnacondaError):
            self.ana.remove(PART, "sda1")
        self.assertNotIn("RemoveDevice", self.bus.methods())

    def test_no_device_can_change_before_a_disk_is_selected(self):
        with self.assertRaises(A.AnacondaError):
            self.ana.remove(PART, "nvme0n1p4")
        self.assertNotIn("RemoveDevice", self.bus.methods())

    def test_set_encryption_keeps_other_request_keys(self):
        self.bus.props[(PART, A.IFACE_AUTO, "Request")] = V("a{sv}", {
            "encrypted": V("b", False),
            "partitioning-scheme": V("i", 1),
        })
        self.ana.set_encryption(PART, "une phrase de passe")
        req = next(c for c in self.bus.calls if c[3] == "Set" and c[4].get_child_value(1).get_string() == "Request")
        written = req[4].get_child_value(2).get_variant().unpack()
        self.assertEqual(written, {"encrypted": True, "partitioning-scheme": 1})
        pw = next(c for c in self.bus.calls if c[3] == "SetPassphrase")
        self.assertEqual(pw[4].unpack(), ("une phrase de passe",))
        self.ana.set_encryption(PART, None)
        written = [c for c in self.bus.calls if c[3] == "Set"][-1][4].get_child_value(2).get_variant().unpack()
        self.assertFalse(written["encrypted"])

    def test_timezone_priority_is_uint16(self):
        self.ana.set_timezone("Europe/Paris")
        call = next(c for c in self.bus.calls if c[3] == "SetTimezoneWithPriority")
        self.assertEqual(call[4].get_type_string(), "(sq)")
        self.assertEqual(call[4].unpack(), ("Europe/Paris", 90))

    def test_layouts_and_language_are_set(self):
        self.ana.set_language("fr_FR.UTF-8")
        self.ana.set_layouts(["al (plisi)", "fr"])
        boss = next(c for c in self.bus.calls if c[3] == "SetLocale")
        self.assertEqual(boss[4].unpack(), ("fr_FR.UTF-8",))
        comp = next(c for c in self.bus.calls if c[3] == "SetCompositorLayouts")
        self.assertEqual(comp[4].unpack(), (["al (plisi)", "fr"], []))

    def test_keyboard_layouts_returns_the_recorded_list(self):
        recorded = fixture("localization_get_keyboard_layouts")["reply"]
        self.bus.answers[(A.LOC_PATH, "GetKeyboardLayouts")] = reply(recorded)
        layouts = self.ana.keyboard_layouts()
        self.assertEqual(len(layouts), len(recorded))
        self.assertEqual(layouts[0]["layout-id"], recorded[0]["layout-id"])

    def test_format_data_reads_each_named_device(self):
        data = fixture("storage_get_format_data")["reply"]
        self.bus.answers[(A.GLOBAL_TREE_PATH, "GetFormatData")] = lambda p: reply(data[p.unpack()[0]])
        formats = self.ana.format_data(["nvme0n1p3", "nvme0n1p4"])
        self.assertEqual(set(formats), {"nvme0n1p3", "nvme0n1p4"})
        self.assertEqual(formats["nvme0n1p3"]["type"], "ntfs")

    def test_required_size_passes_the_payload_space(self):
        # Anaconda 45 has a CalculateRequiredSpace() method, no RequiredSpace property
        self.bus.answers[(A.PAYLOADS_PATH, "CalculateRequiredSpace")] = reply(10 * 1024 ** 3)
        self.bus.answers[(A.GLOBAL_TREE_PATH, "GetRequiredDeviceSize")] = reply(13421772800)
        self.assertEqual(self.ana.required_size(), 13421772800)
        call = next(c for c in self.bus.calls if c[3] == "GetRequiredDeviceSize")
        self.assertEqual(call[4].unpack(), (10 * 1024 ** 3,))

    def test_log_paths_lists_only_existing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            present = os.path.join(tmp, "anaconda.log")
            open(present, "w").close()
            missing = os.path.join(tmp, "storage.log")
            saved = A.LOG_PATHS
            A.LOG_PATHS = (present, missing)
            try:
                self.assertEqual(self.ana.log_paths(), [present])
            finally:
                A.LOG_PATHS = saved


if __name__ == "__main__":
    unittest.main()
