import copy
import unittest

import fakes
from fakes import fixture

from sparkinstall import storage as S

DEVICES = fixture("storage_get_device_data")["reply"]
FORMATS = fixture("storage_get_format_data")["reply"]
USABLE = fixture("storage_get_usable_disks")["reply"]
GB = 1000 ** 3


def disks(devices=None, usable=None, **extra):
    return S.disks_from(DEVICES if devices is None else devices,
                        USABLE if usable is None else usable, **extra)


def fake_disk(name, size, protected=False):
    return {"name": name, "device-id": name, "path": f"/dev/{name}", "is-disk": True,
            "parents": [], "children": [], "protected": protected, "removable": False,
            "size": size, "type": "usb", "attrs": {"model": f"Stick {name}"}, "links": [],
            "description": ""}


def fake_partition(name, parent, size):
    return {"name": name, "device-id": name, "path": f"/dev/{name}", "is-disk": False,
            "parents": [parent], "children": [], "protected": False, "removable": False,
            "size": size, "type": "partition", "attrs": {}, "links": [], "description": ""}


class OnlyUsableDisks(unittest.TestCase):
    def test_only_usable_disks_offered(self):
        devices = copy.deepcopy(DEVICES)
        devices["sda"] = fake_disk("sda", 8 * GB)            # the installer stick, not usable
        devices["sdb"] = fake_disk("sdb", 500 * GB)          # usable, but protected
        devices["sdb"]["protected"] = True
        names = [d.name for d in disks(devices, USABLE + ["sdb"])]
        self.assertEqual(names, ["nvme0n1"])

    def test_partitions_come_from_the_disk_children_in_order(self):
        (disk,) = disks()
        self.assertEqual([p.name for p in disk.partitions],
                         ["nvme0n1p1", "nvme0n1p2", "nvme0n1p3", "nvme0n1p4"])
        self.assertEqual(disk.model, "QEMU NVMe Ctrl")
        self.assertEqual(disk.size, 85899345920)

    def test_partition_labels_come_from_the_format(self):
        (disk,) = disks(formats=FORMATS)
        part = next(p for p in disk.partitions if p.name == "nvme0n1p4")
        self.assertEqual(part.label, "SPIKESCRATCH")
        self.assertEqual(part.fstype, "ext4")


class PartitionFacts(unittest.TestCase):
    def test_unshrinkable_partition_has_reason(self):
        (disk,) = disks(formats=FORMATS, shrinkable={"nvme0n1p3": False})
        part = next(p for p in disk.partitions if p.name == "nvme0n1p3")
        self.assertFalse(part.shrinkable)
        self.assertIn("can't shrink further", part.why_not)

    def test_bitlocker_partition_is_marked_and_explained(self):
        formats = copy.deepcopy(FORMATS)
        formats["nvme0n1p3"]["type"] = "BitLocker"
        (disk,) = disks(formats=formats, shrinkable={"nvme0n1p3": False})
        part = next(p for p in disk.partitions if p.name == "nvme0n1p3")
        self.assertTrue(part.bitlocker)
        self.assertFalse(part.shrinkable)
        self.assertIn("BitLocker", part.why_not)

    def test_locked_luks_partition_has_reason(self):
        formats = copy.deepcopy(FORMATS)
        formats["nvme0n1p3"]["type"] = "crypto_LUKS"
        (disk,) = disks(formats=formats, shrinkable={"nvme0n1p3": False})
        part = next(p for p in disk.partitions if p.name == "nvme0n1p3")
        self.assertIn("locked", part.why_not)

    def test_shrinkable_partition_has_no_reason_and_keeps_min_size(self):
        (disk,) = disks(formats=FORMATS, shrinkable={"nvme0n1p3": True},
                        min_sizes={"nvme0n1p3": 20 * GB})
        part = next(p for p in disk.partitions if p.name == "nvme0n1p3")
        self.assertTrue(part.shrinkable)
        self.assertEqual(part.why_not, "")
        self.assertEqual(part.min_size, 20 * GB)


class Review(unittest.TestCase):
    def whole(self):
        return S.Plan(scenario="whole", disks=["nvme0n1"], fingerprint=S.fingerprint(disks()))

    def test_review_whole_disk_says_erase(self):
        lines = S.review_lines(self.whole(), disks(), "en")
        self.assertEqual(lines[0], (True, "Erases everything on QEMU NVMe Ctrl (86 GB)"))
        self.assertEqual(lines[-1], (False, "Installs SparkOS on QEMU NVMe Ctrl"))

    def test_review_destructive_first(self):
        plan = S.Plan(scenario="make-room", disks=["nvme0n1"],
                      shrink={"nvme0n1p3": 30 * GB}, delete={"nvme0n1p4"}, encrypt=True,
                      fingerprint=S.fingerprint(disks()))
        lines = S.review_lines(plan, disks(formats=FORMATS, shrinkable={"nvme0n1p3": True}), "en")
        flags = [destructive for destructive, _ in lines]
        self.assertEqual(flags, sorted(flags, reverse=True), "destructive lines must come first")
        self.assertEqual(lines[0], (True, "Shrinks Data on QEMU NVMe Ctrl from 43 GB to 30 GB"))
        self.assertEqual(lines[1], (True, "Deletes SPIKESCRATCH on QEMU NVMe Ctrl (537 MB)"))
        self.assertIn((False, "Installs SparkOS in the free space on QEMU NVMe Ctrl"), lines)
        self.assertEqual(len(lines), 4)  # shrink, delete, encryption, install

    def test_review_french_uses_french_units_and_verbs(self):
        lines = S.review_lines(self.whole(), disks(), "fr")
        self.assertEqual(lines[0], (True, "Efface tout sur QEMU NVMe Ctrl (86 Go)"))
        self.assertNotIn("GB", lines[0][1])

    def test_unknown_scenario_is_rejected(self):
        with self.assertRaises(ValueError):
            S.Plan(scenario="sideways", disks=["nvme0n1"])


class PlanChecks(unittest.TestCase):
    def test_mode_numbers(self):
        self.assertEqual(S.Plan(scenario="whole", disks=["nvme0n1"]).mode(), 1)
        self.assertEqual(S.Plan(scenario="free", disks=["nvme0n1"]).mode(), 0)
        self.assertEqual(S.Plan(scenario="make-room", disks=["nvme0n1"]).mode(), 0)

    def test_plan_invalid_after_device_set_changes(self):
        before = disks()
        plan = S.Plan(scenario="free", disks=["nvme0n1"], fingerprint=S.fingerprint(before))
        self.assertTrue(S.plan_valid(plan, before))
        # The USB stick is plugged in: the device set changed, so the plan must be dropped.
        devices = copy.deepcopy(DEVICES)
        devices["sdb"] = fake_disk("sdb", 8 * GB)
        self.assertFalse(S.plan_valid(plan, disks(devices, USABLE + ["sdb"])))
        # A disk that changes size is a change too.
        resized = copy.deepcopy(DEVICES)
        resized["nvme0n1"]["size"] += GB
        self.assertFalse(S.plan_valid(plan, disks(resized)))

    def test_shrink_below_min_size_is_invalid(self):
        current = disks(formats=FORMATS, shrinkable={"nvme0n1p3": True},
                        min_sizes={"nvme0n1p3": 20 * GB})
        plan = S.Plan(scenario="make-room", disks=["nvme0n1"], shrink={"nvme0n1p3": 5 * GB},
                      fingerprint=S.fingerprint(current))
        self.assertFalse(S.plan_valid(plan, current))

    def test_shrink_of_unshrinkable_partition_is_invalid(self):
        current = disks(formats=FORMATS, shrinkable={"nvme0n1p3": False})
        plan = S.Plan(scenario="make-room", disks=["nvme0n1"], shrink={"nvme0n1p3": 30 * GB},
                      fingerprint=S.fingerprint(current))
        self.assertFalse(S.plan_valid(plan, current))

    def test_partition_of_unselected_disk_is_invalid(self):
        devices = copy.deepcopy(DEVICES)
        devices["sdb"] = fake_disk("sdb", 8 * GB)
        devices["sdb1"] = fake_partition("sdb1", "sdb", 4 * GB)
        devices["sdb"]["children"] = ["sdb1"]
        current = disks(devices, USABLE + ["sdb"])
        plan = S.Plan(scenario="make-room", disks=["nvme0n1"], delete={"sdb1"},
                      fingerprint=S.fingerprint(current))
        self.assertFalse(S.plan_valid(plan, current))

    def test_too_little_space_blocks_next(self):
        plan = S.Plan(scenario="free", disks=["nvme0n1"])
        self.assertEqual(plan.blocking(free=10 * GB, required=13 * GB),
                         "Not enough space for SparkOS. It needs 13 GB; this choice leaves 10 GB.")
        self.assertEqual(plan.blocking(free=13 * GB, required=13 * GB), "")

    def test_too_little_space_message_in_french(self):
        plan = S.Plan(scenario="free", disks=["nvme0n1"])
        message = plan.blocking(free=10 * GB, required=13 * GB, lang="fr")
        self.assertIn("13 Go", message)
        self.assertIn("10 Go", message)


class Protected(unittest.TestCase):
    def test_disk_with_a_protected_child_is_not_offered(self):
        devices = copy.deepcopy(DEVICES)
        devices["sdb"] = fake_disk("sdb", 500 * GB)
        devices["sdb1"] = fake_partition("sdb1", "sdb", 4 * GB)
        devices["sdb1"]["protected"] = True
        devices["sdb"]["children"] = ["sdb1"]
        names = [d.name for d in disks(devices, USABLE + ["sdb"])]
        self.assertEqual(names, ["nvme0n1"])

    def test_whole_plan_on_a_disk_with_a_protected_partition_is_invalid(self):
        part = S.Part(name="sdb1", size=4 * GB, protected=True)
        current = [S.Disk(name="sdb", model="Stick", size=8 * GB, partitions=[part])]
        plan = S.Plan(scenario="whole", disks=["sdb"], fingerprint=S.fingerprint(current))
        self.assertFalse(S.plan_valid(plan, current))


class MinimumSize(unittest.TestCase):
    def test_shrinkable_without_a_minimum_is_not_shrinkable(self):
        (disk,) = disks(formats=FORMATS, shrinkable={"nvme0n1p3": True})
        part = next(p for p in disk.partitions if p.name == "nvme0n1p3")
        self.assertFalse(part.shrinkable)
        self.assertIn("can't shrink further", part.why_not)

    def test_shrink_of_a_part_with_no_minimum_is_invalid(self):
        part = S.Part(name="nvme0n1p3", size=43 * GB, shrinkable=True, min_size=0)
        current = [S.Disk(name="nvme0n1", model="Disk", size=86 * GB, partitions=[part])]
        plan = S.Plan(scenario="make-room", disks=["nvme0n1"], shrink={"nvme0n1p3": 1},
                      fingerprint=S.fingerprint(current))
        self.assertFalse(S.plan_valid(plan, current))



class MinorFixes(unittest.TestCase):
    def test_fingerprint_ignores_the_order_of_partitions(self):
        one = [S.Disk(name="d", model="m", size=3, partitions=[
            S.Part(name="a", size=1), S.Part(name="b", size=2)])]
        other = [S.Disk(name="d", model="m", size=3, partitions=[
            S.Part(name="b", size=2), S.Part(name="a", size=1)])]
        self.assertEqual(S.fingerprint(one), S.fingerprint(other))

    def test_make_room_with_nothing_to_make_room_is_invalid(self):
        current = disks()
        plan = S.Plan(scenario="make-room", disks=["nvme0n1"], fingerprint=S.fingerprint(current))
        self.assertFalse(S.plan_valid(plan, current))

    def test_size_just_under_a_gigabyte_is_not_shown_as_1000_mb(self):
        self.assertEqual(S._size(999_600_000), "1.0 GB")
        self.assertEqual(S._size(999_000_000), "999 MB")


if __name__ == "__main__":
    unittest.main()
