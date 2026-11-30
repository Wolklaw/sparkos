import unittest

try:
    from gi.repository import GLib
except ImportError:                                 # pragma: no cover
    GLib = None

from sparkdisks.udisks import Udisks


@unittest.skipIf(GLib is None, 'PyGObject missing')
class CreateOwnership(unittest.TestCase):
    def make(self):
        be = Udisks.__new__(Udisks)
        be.GLib = GLib
        be.calls = []
        be._call = lambda path, iface, method, sig='', args=(), *a, **k: be.calls.append(
            (method, args))
        return be

    def fmt_options(self, fstype):
        be = self.make()
        be.create_partition('/dev/sdz', 1048576, 1048576 * 8, fstype, 'X', 'gpt')
        method, args = be.calls[0]
        self.assertEqual(method, 'CreatePartitionAndFormat')
        return args[-1]

    def test_linux_file_systems_are_owned_by_the_user(self):
        for fs in ('ext4', 'btrfs', 'xfs'):
            self.assertIn('take-ownership', self.fmt_options(fs), fs)

    def test_others_are_not(self):
        for fs in ('vfat', 'ntfs', 'exfat'):
            self.assertNotIn('take-ownership', self.fmt_options(fs), fs)
