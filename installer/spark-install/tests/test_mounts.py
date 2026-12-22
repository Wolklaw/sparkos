"""The backend unmounts mounted partitions of the disks it scans, never the live medium. Fakes only."""

import unittest

import fakes  # noqa: F401  (sets sys.path)
from sparkinstall import mounts as M

PROC = (
    "/dev/sdb1 /run/initramfs/live vfat ro 0 0\n"
    "/dev/nvme0n1p2 /boot ext4 rw 0 0\n"
    "/dev/nvme0n1p3 /run/media/liveuser/Windows\\040disk ntfs3 rw 0 0\n"
    "/dev/nvme0n1p3 /mnt/ntfs-again ntfs3 rw 0 0\n"
    "tmpfs /run tmpfs rw 0 0\n"
)

# A disk per name; partitions point at their disk the way /sys/class/block does.
DISK_OF = {"sdb1": "sdb", "sdb": "sdb", "nvme0n1p2": "nvme0n1", "nvme0n1p3": "nvme0n1",
           "nvme0n1": "nvme0n1", "vda1": "vda", "vda": "vda"}


def disk_of(source):
    return DISK_OF.get(source.rsplit("/", 1)[-1])


class ParseTest(unittest.TestCase):
    def test_parses_source_mountpoint_and_fstype_and_unescapes_spaces(self):
        rows = M.parse_mounts(PROC)
        self.assertEqual(rows[0], M.Mount("/dev/sdb1", "/run/initramfs/live", "vfat"))
        self.assertEqual(rows[2].mountpoint, "/run/media/liveuser/Windows disk")

    def test_ignores_blank_and_short_lines(self):
        self.assertEqual(M.parse_mounts("\n\nonly-two fields\n"), [])


class PlanTest(unittest.TestCase):
    def test_targets_partitions_of_scanned_disks_deepest_first_and_skips_the_live_disk(self):
        targets, live = M.unmount_plan(M.parse_mounts(PROC), disk_of)
        self.assertEqual(live, {"sdb"})
        self.assertEqual([t.mountpoint for t in targets],
                         ["/run/media/liveuser/Windows disk", "/mnt/ntfs-again", "/boot"])

    def test_never_targets_the_live_medium_even_when_its_disk_is_unknown(self):
        rows = [M.Mount("/dev/mapper/live-rw", "/", "ext4"), M.Mount("/dev/nvme0n1p1", "/boot/efi", "vfat")]
        targets, live = M.unmount_plan(rows, lambda s: None)
        self.assertEqual(targets, [])
        self.assertEqual(live, set())

    def test_a_disk_holding_the_root_mount_is_live_and_untouched(self):
        rows = [M.Mount("/dev/nvme0n1p3", "/", "ext4"), M.Mount("/dev/nvme0n1p2", "/boot", "ext4")]
        targets, live = M.unmount_plan(rows, disk_of)
        self.assertEqual(live, {"nvme0n1"})
        self.assertEqual(targets, [])

    def test_non_block_sources_are_not_targets(self):
        rows = [M.Mount("tmpfs", "/tmp", "tmpfs"), M.Mount("/dev/mapper/x", "/mnt/x", "ext4")]
        targets, _live = M.unmount_plan(rows, disk_of)
        self.assertEqual(targets, [])


class FakeKernel:
    """A mount table that changes when umount succeeds. failing: mountpoints whose umount fails."""

    def __init__(self, text, failing=()):
        self.rows = M.parse_mounts(text)
        self.failing = set(failing)
        self.argv_calls = []

    def read(self):
        return list(self.rows)

    def run(self, argv):
        self.argv_calls.append(list(argv))
        mountpoint = argv[-1]
        if mountpoint in self.failing:
            return False
        self.rows = [r for r in self.rows if r.mountpoint != mountpoint]
        return True


class UnmounterTest(unittest.TestCase):
    def test_unmounts_each_target_with_argv_only_and_never_the_live_medium(self):
        kernel = FakeKernel(PROC)
        M.Unmounter(read_mounts=kernel.read, disk_of=disk_of, run=kernel.run).clear()
        self.assertEqual(kernel.argv_calls, [
            ["/usr/bin/umount", "/run/media/liveuser/Windows disk"],
            ["/usr/bin/umount", "/mnt/ntfs-again"],
            ["/usr/bin/umount", "/boot"],
        ])
        self.assertIn("/run/initramfs/live", [r.mountpoint for r in kernel.rows])

    def test_the_run_is_logged_to_the_injected_log_with_the_plan_and_each_result(self):
        kernel = FakeKernel(PROC)
        lines = []
        M.Unmounter(read_mounts=kernel.read, disk_of=disk_of, run=kernel.run, log=lines.append).clear()
        text = "\n".join(lines)
        self.assertIn("mounts seen: 5", text)
        self.assertIn("live disks: sdb", text)
        self.assertIn("umount /run/media/liveuser/Windows disk -> ok", text)
        self.assertIn("still mounted: none", text)

    def test_a_failed_run_is_logged_as_failed(self):
        kernel = FakeKernel(PROC, failing={"/boot"})
        lines = []
        with self.assertRaises(M.UnmountError):
            M.Unmounter(read_mounts=kernel.read, disk_of=disk_of, run=kernel.run, log=lines.append).clear()
        self.assertIn("umount /boot -> failed", "\n".join(lines))

    def test_nothing_mounted_runs_nothing(self):
        kernel = FakeKernel("tmpfs /run tmpfs rw 0 0\n")
        M.Unmounter(read_mounts=kernel.read, disk_of=disk_of, run=kernel.run).clear()
        self.assertEqual(kernel.argv_calls, [])

    def test_a_failed_unmount_names_the_partition_in_english_and_french(self):
        kernel = FakeKernel(PROC, failing={"/boot"})
        with self.assertRaises(M.UnmountError) as ctx:
            M.Unmounter(read_mounts=kernel.read, disk_of=disk_of, run=kernel.run).clear()
        message = str(ctx.exception)
        self.assertEqual(ctx.exception.device, "/dev/nvme0n1p2")
        self.assertTrue(message.startswith(M.UNMOUNT_PREFIX))
        self.assertIn("/dev/nvme0n1p2", message)
        self.assertIn("Impossible de démonter /dev/nvme0n1p2", message)

    def test_stops_at_the_first_failure_and_does_not_try_the_rest(self):
        kernel = FakeKernel(PROC, failing={"/run/media/liveuser/Windows disk"})
        with self.assertRaises(M.UnmountError):
            M.Unmounter(read_mounts=kernel.read, disk_of=disk_of, run=kernel.run).clear()
        self.assertEqual(len(kernel.argv_calls), 1)

    def test_a_umount_that_reports_success_but_leaves_the_mount_is_a_failure(self):
        kernel = FakeKernel(PROC)
        kernel.run = lambda argv: True  # claims success, mount table unchanged
        with self.assertRaises(M.UnmountError) as ctx:
            M.Unmounter(read_mounts=kernel.read, disk_of=disk_of, run=kernel.run).clear()
        self.assertEqual(ctx.exception.device, "/dev/nvme0n1p3")

    def test_run_umount_is_false_when_the_command_cannot_start(self):
        self.assertFalse(M.run_umount(["/nonexistent/umount-for-test", "/x"]))


if __name__ == "__main__":
    unittest.main()
