import json
import os
import tempfile
import unittest

import fakes  # noqa: F401  (sets up sys.path)

from sparkinstall import checks as C


class Uefi(unittest.TestCase):
    def test_uefi_when_efi_directory_exists(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(C.uefi(sysfs=d))
            self.assertFalse(C.uefi(sysfs=os.path.join(d, "missing")))


class Memory(unittest.TestCase):
    def meminfo(self, kb):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        path = os.path.join(d.name, "meminfo")
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"MemTotal:       {kb} kB\nMemFree:        1000 kB\n")
        return path

    def test_below_threshold_is_not_ok(self):
        self.assertFalse(C.memory_ok(meminfo=self.meminfo(4999999)))

    def test_threshold_is_ok(self):
        self.assertTrue(C.memory_ok(meminfo=self.meminfo(5000000)))

    def test_unreadable_memory_is_not_a_block(self):
        # As on_gui_login.sh: no figure, no shutdown.
        self.assertTrue(C.memory_ok(meminfo="/nonexistent/meminfo"))


class BitLocker(unittest.TestCase):
    def test_bitlocker_at_top_level_and_nested(self):
        lsblk = json.dumps({"blockdevices": [
            {"name": "sda", "fstype": None, "children": [
                {"name": "sda1", "fstype": "vfat"},
                {"name": "sda3", "fstype": "BitLocker"}]},
            {"name": "sdb", "fstype": "BitLocker"},
        ]})
        self.assertEqual(C.bitlocker_parts(lsblk), ["sda3", "sdb"])

    def test_no_bitlocker(self):
        lsblk = json.dumps({"blockdevices": [{"name": "nvme0n1", "fstype": None, "children": [
            {"name": "nvme0n1p3", "fstype": "ntfs"}]}]})
        self.assertEqual(C.bitlocker_parts(lsblk), [])

    def test_bad_json_is_an_error_not_an_all_clear(self):
        with self.assertRaises(ValueError):
            C.bitlocker_parts("not json")


if __name__ == "__main__":
    unittest.main()
