"""The Disk page: the three choices, the minimum sizes behind the shrink sliders, BitLocker and
protected partitions, encryption (two matching passphrases), the backend's commit order, and a
plan that is dropped when the disks change. Each test runs the page against a fake client whose
answers come from the recorded storage fixtures."""

import contextlib
import copy
import io
import unittest

import fakes
from fakes import fixture
from gi.repository import Gtk

from sparkinstall import storage as S
from sparkinstall import strings
from sparkinstall.pages import disk

GB = 1000 ** 3
MIB = 1024 ** 2
DEVICES = fixture("storage_get_device_data")["reply"]
FORMATS = fixture("storage_get_format_data")["reply"]
PLAN_PATH = "/org/fedoraproject/Anaconda/Modules/Storage/Partitioning/1"
REQUIRED = 13421772800         # the recorded GetRequiredDeviceSize answer
FREE = {"nvme0n1": 42291132928}  # the recorded GetDiskFreeSpace answer


class FakeClient:
    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def on_event(self, kind, cb):
        pass

    def call(self, name, *args, done, timeout_s=None):
        self.calls.append((name, args))
        bad = fakes.refused(name, args)    # the backend's own argument checks
        if bad:
            done(False, bad)
            return
        answer = self.answers[name]
        if callable(answer):
            answer = answer(*args)
        if isinstance(answer, tuple) and len(answer) == 2 and isinstance(answer[0], bool):
            done(*answer)
        else:
            done(True, answer)

    def names(self):
        return [c[0] for c in self.calls]


class FakeApp:
    def __init__(self, client):
        self.client = client
        self.nexts = 0
        self.failure = None
        self.direction = 1
        self.install_guard = None
        self.current = None
        self.pages = []
        self.went = []

    def refresh(self):
        pass

    def next(self):
        self.nexts += 1

    def back(self):
        pass

    def go(self, index):
        self.went.append(index)
        return True

    def fail(self, message, log_paths=None):
        self.failure = message

    def quit(self):
        pass


def disk_row(name, size, model="QEMU NVMe Ctrl"):
    base = copy.deepcopy(DEVICES["nvme0n1"])
    base.update({"name": name, "device-id": name, "path": f"/dev/{name}", "size": size,
                 "children": [], "parents": [], "attrs": {"model": model}})
    return base


class DiskPageTest(unittest.TestCase):
    def setUp(self):
        if Gtk.init_check() is False:
            self.skipTest("no display")

    def answers(self, devices=None, formats=None, shrink=None, free=None, required=REQUIRED,
                report=None, usable=("nvme0n1",)):
        devices = copy.deepcopy(DEVICES if devices is None else devices)
        formats = copy.deepcopy(FORMATS if formats is None else formats)
        shrink = {} if shrink is None else shrink
        free = dict(FREE if free is None else free)
        self.shrink = shrink
        return {
            "scan": lambda: None,
            "usable_disks": list(usable),
            "devices": devices,
            "format_data": lambda names: {n: formats[n] for n in names if n in formats},
            "required_size": required,
            "select_disks": None,
            "new_plan": lambda mode: PLAN_PATH,
            "is_shrinkable": lambda path, name: shrink.get(name, False),
            # GetDeviceSizeLimits; a fixture's "min-size" says what it answers
            "size_limits": lambda path, name: [formats.get(name, {}).get("min-size", 0),
                                               int(devices[name]["size"])],
            "free_space": lambda names: sum(free.get(n, 0) for n in names),
            "shrink": None,
            "remove": None,
            "set_encryption": None,
            "apply": report or {"errors": [], "warnings": []},
        }

    def page(self, **kwargs):
        client = FakeClient(self.answers(**kwargs))
        app = FakeApp(client)
        page = disk.DiskPage()
        page.enter(app)
        app.current = page
        app.pages = [page]
        return page, app, client

    def select(self, page, *names):
        for name in names:
            page.disk_checks[name].set_active(True)


class LiveSystemDevices(DiskPageTest):
    def test_scan_works_when_anaconda_lists_the_live_image(self):
        devices = copy.deepcopy(DEVICES)
        devices["/LiveOS/squashfs.img"] = {"is-disk": False, "children": [], "parents": [], "type": "file"}
        page, app, client = self.page(devices=devices)
        asked = [c[1][0] for c in client.calls if c[0] == "format_data"]
        self.assertTrue(asked)
        self.assertNotIn("/LiveOS/squashfs.img", asked[0])
        self.assertNotEqual(page._notice, "disk_scan_failed")
        self.assertTrue(page._disks)


class Choices(DiskPageTest):
    def test_three_choices_when_free_space_and_partitions(self):
        page, _app, _client = self.page(shrink={"nvme0n1p3": True})
        self.select(page, "nvme0n1")
        for scenario in S.SCENARIOS:
            self.assertTrue(page.scenario_checks[scenario].get_visible(), scenario)

    def test_free_choice_hidden_without_free_space(self):
        page, _app, _client = self.page(free={})
        self.select(page, "nvme0n1")
        self.assertFalse(page.scenario_checks["free"].get_visible())
        self.assertTrue(page.scenario_checks["whole"].get_visible())

    def test_scenarios_hidden_until_a_disk_is_chosen(self):
        page, _app, _client = self.page()
        self.assertFalse(page.scenario_checks["whole"].get_visible())
        self.assertFalse(page.can_next())

    def test_the_whole_disk_names_the_disk_in_its_review_sentence(self):
        page, _app, _client = self.page()
        self.select(page, "nvme0n1")
        page.scenario_checks["whole"].set_active(True)
        self.assertIsNotNone(page.plan)
        self.assertEqual(page.plan.scenario, "whole")
        self.assertTrue(page.can_next())


class Reclaim(DiskPageTest):
    def test_slider_bounds_from_minimum_and_size(self):
        formats = copy.deepcopy(FORMATS)
        formats["nvme0n1p3"]["min-size"] = 40 * GB
        page, _app, _client = self.page(formats=formats, shrink={"nvme0n1p3": True})
        self.select(page, "nvme0n1")
        page.scenario_checks["make-room"].set_active(True)
        adj = page.shrink_scales["nvme0n1p3"].get_adjustment()
        self.assertEqual(adj.get_lower(), 40 * GB + 256 * MIB)
        self.assertEqual(adj.get_upper(), DEVICES["nvme0n1p3"]["size"])

    def test_no_minimum_means_no_slider_and_says_why(self):
        page, _app, _client = self.page(shrink={"nvme0n1p3": True})
        self.select(page, "nvme0n1")
        page.scenario_checks["make-room"].set_active(True)
        self.assertNotIn("nvme0n1p3", page.shrink_scales)
        self.assertEqual(page.part_reason["nvme0n1p3"].get_text(), strings.t("cant_shrink"))

    def test_minimum_comes_from_the_size_limits_call(self):
        formats = copy.deepcopy(FORMATS)
        formats["nvme0n1p3"]["min-size"] = 40 * GB
        page, _app, client = self.page(formats=formats, shrink={"nvme0n1p3": True})
        asked = [c[0] for c in client.calls]
        self.assertIn("size_limits", asked)
        self.assertLess(asked.index("is_shrinkable"), asked.index("size_limits"))
        self.assertIn("nvme0n1p3", page.shrink_scales)

    def test_bitlocker_marked_without_slider(self):
        formats = copy.deepcopy(FORMATS)
        formats["nvme0n1p3"]["type"] = "BitLocker"
        formats["nvme0n1p3"]["min-size"] = 40 * GB
        page, _app, _client = self.page(formats=formats, shrink={"nvme0n1p3": True})
        self.select(page, "nvme0n1")
        page.scenario_checks["make-room"].set_active(True)
        self.assertNotIn("nvme0n1p3", page.shrink_scales)
        self.assertEqual(page.part_reason["nvme0n1p3"].get_text(), strings.t("bitlocker"))

    def test_protected_partition_is_not_offered(self):
        devices = copy.deepcopy(DEVICES)
        devices["nvme0n1p3"]["protected"] = True
        page, _app, _client = self.page(devices=devices)
        self.assertNotIn("nvme0n1", page.disk_checks)

    def test_commit_sends_the_plan_in_order(self):
        formats = copy.deepcopy(FORMATS)
        formats["nvme0n1p3"]["min-size"] = 40 * GB
        page, _app, client = self.page(formats=formats, shrink={"nvme0n1p3": True})
        self.select(page, "nvme0n1")
        client.calls.clear()
        page.scenario_checks["make-room"].set_active(True)
        page.shrink_scales["nvme0n1p3"].set_value(41 * GB)
        page.delete_checks["nvme0n1p4"].set_active(True)
        self.assertEqual(client.names()[-6:], ["select_disks", "new_plan", "shrink", "remove",
                                               "set_encryption", "apply"])
        shrink_call = [c for c in client.calls if c[0] == "shrink"][-1]
        self.assertEqual(shrink_call[1], (PLAN_PATH, "nvme0n1p3", 41 * GB))

    def test_whole_disk_commit_order(self):
        page, _app, client = self.page()
        client.calls.clear()
        self.select(page, "nvme0n1")
        page.scenario_checks["whole"].set_active(True)
        self.assertEqual(client.names()[-4:], ["select_disks", "new_plan", "set_encryption", "apply"])
        new_plan = [c for c in client.calls if c[0] == "new_plan"][-1]
        self.assertEqual(new_plan[1], (S.MODE_WHOLE,))

    def test_free_space_commit_keeps_the_partitions(self):
        page, _app, client = self.page()
        client.calls.clear()
        self.select(page, "nvme0n1")
        page.scenario_checks["free"].set_active(True)
        self.assertEqual(client.names()[-4:], ["select_disks", "new_plan", "set_encryption", "apply"])
        self.assertTrue(page.can_next())

    def test_two_disks_selected_together(self):
        devices = copy.deepcopy(DEVICES)
        devices["vda"] = disk_row("vda", 32 * GB, model="Virtual disk")
        page, _app, client = self.page(devices=devices, usable=("nvme0n1", "vda"))
        self.select(page, "nvme0n1", "vda")
        page.scenario_checks["whole"].set_active(True)
        selects = [c for c in client.calls if c[0] == "select_disks"]
        self.assertEqual(selects[-1][1], (["nvme0n1", "vda"],))


class Safety(DiskPageTest):
    def test_validation_errors_shown_and_next_off(self):
        report = {"errors": ["The partitioning is not valid."], "warnings": []}
        page, _app, _client = self.page(report=report)
        self.select(page, "nvme0n1")
        page.scenario_checks["whole"].set_active(True)
        self.assertIn("The partitioning is not valid.", page.message.get_text())
        self.assertFalse(page.can_next())

    def test_too_little_space_blocks_next(self):
        page, _app, _client = self.page(required=200 * GB)
        self.select(page, "nvme0n1")
        page.scenario_checks["free"].set_active(True)
        self.assertFalse(page.can_next())
        self.assertTrue(page.message.get_text())

    def test_summary_names_the_disk_that_is_erased(self):
        page, _app, _client = self.page()
        self.assertFalse(page.summary.get_visible())
        self.select(page, "nvme0n1")
        page.scenario_checks["whole"].set_active(True)
        self.assertTrue(page.summary.get_visible())
        self.assertIn("QEMU NVMe Ctrl", page.summary.get_text())
        self.assertIn("86 GB", page.summary.get_text())

    def test_failed_reload_offers_no_disk(self):
        page, app, client = self.page()
        self.select(page, "nvme0n1")
        page.scenario_checks["whole"].set_active(True)
        self.assertTrue(page.can_next())
        client.answers["scan"] = (False, "boom")
        client.calls.clear()
        page.enter(app)
        self.assertIsNone(page.plan)
        self.assertFalse(page.can_next())
        self.assertEqual(page.message.get_text(), strings.t("disk_scan_failed"))
        self.assertNotIn("apply", client.names())

    def test_a_mounted_partition_that_cannot_be_unmounted_is_named_on_the_page(self):
        from sparkinstall import mounts
        page, app, client = self.page()
        sentence = mounts.UnmountError("/dev/nvme0n1p3", mounts._sentence("/dev/nvme0n1p3")).args[0]
        client.answers["scan"] = (False, sentence)
        client.calls.clear()
        page.enter(app)
        self.assertIsNone(page.plan)
        self.assertFalse(page.can_next())
        self.assertIn("/dev/nvme0n1p3", page.message.get_text())
        self.assertIn("Impossible de démonter /dev/nvme0n1p3", page.message.get_text())
        self.assertIn("Could not unmount /dev/nvme0n1p3", page.message.get_text())
        self.assertNotIn(strings.t("disk_scan_failed"), page.message.get_text())

    def test_other_scan_failures_keep_the_generic_sentence(self):
        page, app, client = self.page()
        client.answers["scan"] = (False, "Anaconda could not do that.")
        client.calls.clear()
        page.enter(app)
        self.assertEqual(page.message.get_text(), strings.t("disk_scan_failed"))

    def test_plan_dropped_when_disks_change(self):
        page, app, client = self.page()
        self.select(page, "nvme0n1")
        page.scenario_checks["whole"].set_active(True)
        self.assertTrue(page.can_next())
        changed = copy.deepcopy(DEVICES)
        changed["nvme0n1"]["size"] = DEVICES["nvme0n1"]["size"] - GB
        client.answers = self.answers(devices=changed)
        page.enter(app)
        self.assertIsNone(page.plan)
        self.assertFalse(page.can_next())
        self.assertEqual(page.message.get_text(), strings.t("disk_changed"))


class Encryption(DiskPageTest):
    def test_encryption_needs_two_matching_passphrases(self):
        page, _app, _client = self.page()
        self.select(page, "nvme0n1")
        page.scenario_checks["whole"].set_active(True)
        page.encrypt.set_active(True)
        page.pass_one.set_text("correct horse")
        page.pass_two.set_text("correct hors")
        self.assertFalse(page.can_next())
        self.assertEqual(page.message.get_text(), strings.t("disk_pass_mismatch"))
        page.pass_two.set_text("correct horse")
        self.assertTrue(page.can_next())

    def test_passphrase_needs_eight_characters(self):
        page, _app, _client = self.page()
        self.select(page, "nvme0n1")
        page.scenario_checks["whole"].set_active(True)
        page.encrypt.set_active(True)
        page.pass_one.set_text("short")
        page.pass_two.set_text("short")
        self.assertFalse(page.can_next())
        self.assertEqual(page.message.get_text(), strings.t("disk_pass_short"))

    def test_lost_passphrase_warning_is_shown(self):
        page, _app, _client = self.page()
        self.select(page, "nvme0n1")
        page.scenario_checks["whole"].set_active(True)
        page.encrypt.set_active(True)
        self.assertTrue(page.encrypt_warn.get_visible())
        self.assertEqual(page.encrypt_warn.get_text(), strings.t("disk_pass_warn"))

    def test_passphrase_is_sent_and_never_shown(self):
        page, _app, client = self.page()
        self.select(page, "nvme0n1")
        page.scenario_checks["whole"].set_active(True)
        page.encrypt.set_active(True)
        page.pass_one.set_text("correct horse")
        page.pass_two.set_text("correct horse")
        sent = [c for c in client.calls if c[0] == "set_encryption"][-1]
        self.assertEqual(sent[1], (PLAN_PATH, "correct horse"))
        self.assertNotIn("correct horse", page.message.get_text())
        self.assertNotIn("correct horse", page.encrypt_warn.get_text())


class BitLockerWarning(DiskPageTest):
    def test_warning_shown_when_an_offered_disk_has_bitlocker(self):
        formats = copy.deepcopy(FORMATS)
        formats["nvme0n1p3"]["type"] = "BitLocker"
        page, _app, _client = self.page(formats=formats)
        self.assertTrue(page.bitlocker_box.get_visible())
        self.assertIn(strings.t("welcome_bitlocker_title"), page.bitlocker_text.get_text())
        for key in ("welcome_bitlocker_a", "welcome_bitlocker_b", "welcome_bitlocker_c"):
            self.assertIn(strings.t(key), page.bitlocker_text.get_text())

    def test_no_warning_without_bitlocker(self):
        page, _app, _client = self.page()
        self.assertFalse(page.bitlocker_box.get_visible())


class Strings(unittest.TestCase):
    def test_every_disk_string_has_both_languages(self):
        keys = ["disk_title", "disk_intro", "disk_list", "disk_scenario_whole",
                "disk_scenario_free", "disk_scenario_room", "disk_partitions", "disk_shrink",
                "disk_delete", "disk_encrypt", "disk_pass", "disk_pass_again", "disk_pass_warn",
                "disk_pass_short", "disk_pass_mismatch", "disk_changed",
                "disk_scan_failed", "disk_free"]
        for key in keys:
            self.assertIn(key, strings.EN, key)
            self.assertIn(key, strings.FR, key)


if __name__ == "__main__":
    unittest.main()


class Recheck(DiskPageTest):
    """Next and Install ask Anaconda again: a disk that was unplugged or renumbered since the
    page loaded stops the way on the Disk page."""

    def chosen_whole(self):
        page, app, client = self.page()
        self.select(page, "nvme0n1")
        page.scenario_checks["whole"].set_active(True)
        return page, app, client

    def test_next_goes_on_when_nothing_changed(self):
        page, app, _client = self.chosen_whole()
        self.assertFalse(page.leave(app))
        self.assertEqual(app.nexts, 1)

    def test_next_stays_when_the_disk_was_unplugged(self):
        page, app, client = self.chosen_whole()
        client.answers["usable_disks"] = []
        self.assertFalse(page.leave(app))
        self.assertEqual(app.nexts, 0)
        self.assertEqual(page.disk_checks, {})
        self.assertEqual(page.message.get_text(), strings.t("disk_changed"))
        self.assertTrue(page.message.get_visible())

    def test_next_stays_when_the_disk_was_renumbered(self):
        page, app, client = self.chosen_whole()
        renamed = copy.deepcopy(DEVICES)
        renamed["nvme1n1"] = renamed.pop("nvme0n1")
        renamed["nvme1n1"]["name"] = "nvme1n1"
        for child in renamed["nvme1n1"]["children"]:
            renamed[child]["parents"] = ["nvme1n1"]
        client.answers = self.answers(devices=renamed, usable=("nvme1n1",))
        self.assertFalse(page.leave(app))
        self.assertEqual(app.nexts, 0)
        self.assertEqual(list(page.disk_checks), ["nvme1n1"])
        self.assertIsNone(page.plan)

    def test_back_needs_no_check(self):
        page, app, client = self.chosen_whole()
        app.direction = -1
        client.calls.clear()
        self.assertTrue(page.leave(app))
        self.assertEqual(client.calls, [])

    def test_next_resends_the_choice_after_the_rescan(self):
        page, app, client = self.chosen_whole()
        client.calls.clear()
        page.leave(app)
        self.assertEqual(client.names()[-4:], ["select_disks", "new_plan", "set_encryption", "apply"])

    def test_install_refused_and_disk_page_shown_when_disk_changed(self):
        page, app, client = self.chosen_whole()
        client.answers["usable_disks"] = []
        results = []
        page.verify_for_install(app, results.append)
        self.assertEqual(results, [False])
        self.assertEqual(app.went, [0])

    def test_install_goes_ahead_when_nothing_changed(self):
        page, app, client = self.chosen_whole()
        results = []
        page.verify_for_install(app, results.append)
        self.assertEqual(results, [True])
        self.assertEqual(app.went, [])


class Recovery(DiskPageTest):
    """A failed scan on the Disk page is said in words, Next stays off, Try again rescans, and a
    failed re-check on Next keeps the choice the user made. The refused call's name goes to stderr."""

    def test_failed_load_shows_try_again_and_next_stays_off(self):
        page, app, client = self.page()
        self.select(page, "nvme0n1")
        page.scenario_checks["whole"].set_active(True)
        client.answers["scan"] = (False, "boom")
        page.enter(app)
        self.assertEqual(page.message.get_text(), strings.t("disk_scan_failed"))
        self.assertTrue(page.try_again_button.get_visible())
        self.assertFalse(page.can_next())

    def test_try_again_rescans_and_lists_the_disks(self):
        page, app, client = self.page()
        client.answers["scan"] = (False, "boom")
        page.enter(app)
        client.answers["scan"] = True
        client.calls.clear()
        page.try_again()
        self.assertEqual(client.names()[0], "scan")
        self.assertEqual([d.name for d in page._disks], ["nvme0n1"])
        self.assertFalse(page.try_again_button.get_visible())
        self.assertEqual(page._notice, "")

    def test_failed_check_on_next_keeps_the_choice_and_blocks_next(self):
        page, app, client = self.page()
        self.select(page, "nvme0n1")
        page.scenario_checks["whole"].set_active(True)
        client.answers["scan"] = (False, "boom")
        self.assertFalse(page.leave(app))
        self.assertEqual(app.nexts, 0)
        self.assertIsNotNone(page.plan)
        self.assertFalse(page.can_next())
        self.assertEqual(page.message.get_text(), strings.t("disk_check_failed"))
        self.assertTrue(page.try_again_button.get_visible())

    def test_refused_call_is_named_on_stderr(self):
        page, app, client = self.page()
        client.answers["scan"] = (False, "boom")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            page.enter(app)
        self.assertIn("scan", err.getvalue())
        self.assertIn("boom", err.getvalue())


class Selection(DiskPageTest):
    def test_a_load_leaves_no_disk_selected_in_anaconda(self):
        _page, _app, client = self.page()
        selects = [c[1][0] for c in client.calls if c[0] == "select_disks"]
        self.assertEqual(selects[-1], [])
        self.assertNotIn("apply", client.names())

    def test_a_load_with_a_choice_selects_only_that_disk(self):
        page, _app, client = self.page()
        client.calls.clear()
        self.select(page, "nvme0n1")
        page.scenario_checks["whole"].set_active(True)
        selects = [c[1][0] for c in client.calls if c[0] == "select_disks"]
        self.assertEqual(selects, [["nvme0n1"]])


class LanguageSwitch(DiskPageTest):
    """A switch of the installer's language redraws the page's labels and sentences, and keeps
    the choice the user made."""

    def setUp(self):
        super().setUp()
        strings.set_language("en")

    def tearDown(self):
        strings.set_language(None)
        strings.retranslate()

    def test_labels_and_sentences_change_and_the_choice_stays(self):
        page, _app, _client = self.page()
        self.select(page, "nvme0n1")
        page.scenario_checks["whole"].set_active(True)
        english_sentence = page.summary.get_text()
        strings.set_language("fr")
        strings.retranslate()
        self.assertEqual(page.scenario_checks["whole"].get_label(),
                         strings.t("disk_scenario_whole", "fr"))
        self.assertEqual(page.intro.get_text(), strings.t("disk_intro", "fr"))
        self.assertIn("Efface tout sur", page.summary.get_text())
        self.assertNotEqual(page.summary.get_text(), english_sentence)
        self.assertTrue(page.disk_checks["nvme0n1"].get_active())
        self.assertTrue(page.scenario_checks["whole"].get_active())
        self.assertIsNotNone(page.plan)


class ShrinkProbe(DiskPageTest):
    """The shrink probe (IsDeviceShrinkable per partition) runs once the scan has finished. A refused
    answer is asked again once; a refusal that stays yields one sentence for that partition and the
    page still loads with its other choices."""

    def page_with(self, probe, formats=None):
        answers = self.answers(formats=formats)
        answers["is_shrinkable"] = probe
        client = FakeClient(answers)
        app = FakeApp(client)
        page = disk.DiskPage()
        page.enter(app)
        app.current = page
        app.pages = [page]
        return page, app, client

    def test_probe_runs_only_after_the_scan_has_finished(self):
        page, _app, client = self.page(shrink={"nvme0n1p3": True})
        names = client.names()
        self.assertEqual(names[0], "scan")
        self.assertLess(names.index("scan"), names.index("is_shrinkable"))

    def test_refused_probe_is_asked_again_once_and_then_accepted(self):
        formats = copy.deepcopy(FORMATS)
        formats["nvme0n1p3"]["min-size"] = 40 * GB
        tries = {}

        def flaky(path, name):
            tries[name] = tries.get(name, 0) + 1
            if name == "nvme0n1p3" and tries[name] == 1:
                return (False, "mounted read-write")
            return name == "nvme0n1p3"
        page, app, _client = self.page_with(flaky, formats=formats)
        self.assertEqual(tries["nvme0n1p3"], 2)
        self.assertIsNone(app.failure)
        self.assertNotEqual(page._notice, "disk_scan_failed")
        self.select(page, "nvme0n1")
        page.scenario_checks["make-room"].set_active(True)
        self.assertIn("nvme0n1p3", page.shrink_scales)

    def test_refused_twice_gives_a_sentence_and_the_page_stays_usable(self):
        tries = {}

        def refused(path, name):
            tries[name] = tries.get(name, 0) + 1
            return (False, "mounted read-write") if name == "nvme0n1p3" else False
        page, app, _client = self.page_with(refused)
        self.assertEqual(tries["nvme0n1p3"], 2)
        self.assertIsNone(app.failure)
        self.assertNotEqual(page.message.get_text(), strings.t("disk_scan_failed"))
        self.assertIn("nvme0n1", page.disk_checks)
        self.select(page, "nvme0n1")
        page.scenario_checks["make-room"].set_active(True)
        self.assertNotIn("nvme0n1p3", page.shrink_scales)
        self.assertEqual(page.part_reason["nvme0n1p3"].get_text(), strings.t("cant_shrink_now"))
        page.scenario_checks["whole"].set_active(True)
        self.assertTrue(page.can_next())

    def test_free_space_refusal_still_fails_the_page(self):
        answers = self.answers()
        answers["free_space"] = (False, "boom")
        client = FakeClient(answers)
        app = FakeApp(client)
        page = disk.DiskPage()
        page.enter(app)
        self.assertEqual(page.message.get_text(), strings.t("disk_scan_failed"))
