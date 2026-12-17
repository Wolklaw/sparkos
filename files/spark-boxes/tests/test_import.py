"""Bringing an existing system into Spark Boxes: this PC's identity in the XML, a drive of this PC
used in place (found in a made-up sysfs), a disk image converted into the pool (the root copy is
faked; the image checks run the real qemu-img when it is there), and the guards around them: no
start while the drive is mounted, no snapshots, a delete never touches the drive. Nothing here
touches a real disk or a real machine. Run: python3 -m unittest tests.test_import -v"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

os.environ['SPARK_BOXES_URI'] = 'test:///default'
# A conf that keeps D: read-only, so D: is a protected drive here (the image's own conf has none)
_CONF = tempfile.NamedTemporaryFile('w', suffix='.conf', delete=False)
_CONF.write('D ro\n* rw\n')
_CONF.close()
os.environ['SPARKOS_WINDOWS_DRIVES_CONF'] = _CONF.name
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sparkboxes import cli, core, hostdisk, xmlgen  # noqa: E402

try:
    import libvirt  # noqa: F401
    HAVE_LIBVIRT = True
except ImportError:
    HAVE_LIBVIRT = False
HAVE_QEMU_IMG = shutil.which('qemu-img') is not None

SYSINFO = """<sysinfo type='smbios'>
  <bios>
    <entry name='vendor'>American Megatrends Inc.</entry>
    <entry name='version'>1813</entry>
    <entry name='date'>2024-03-01</entry>
    <entry name='release'>5.27</entry>
  </bios>
  <system>
    <entry name='manufacturer'>ASUS</entry>
    <entry name='product'>System &amp; Product</entry>
    <entry name='serial'></entry>
    <entry name='uuid'>1B0B8E37-D8A7-BF6B-3933-C87F545CB397</entry>
    <entry name='colour'>red</entry>
  </system>
  <baseBoard>
    <entry name='manufacturer'>ASUSTeK COMPUTER INC.</entry>
    <entry name='product'>PRIME X670-P WIFI</entry>
  </baseBoard>
  <processor><entry name='family'>Zen</entry></processor>
</sysinfo>"""
HOST_UUID = '1b0b8e37-d8a7-bf6b-3933-c87f545cb397'


def drive_spec(**kw):
    base = dict(name='Windows', preset='win11', cpus=4, memory_mb=8192, kvm=False,
                disk_path='/dev/disk/by-id/nvme-WDC_X_1234', disk_bus='nvme',
                disk_serial='1234 5678!', boot_disk_first=True, imported=True)
    base.update(kw)
    return xmlgen.VmSpec(**base)


class IdentityXmlTests(unittest.TestCase):

    def test_only_what_libvirt_accepts_is_kept(self):
        ident = xmlgen.host_identity(SYSINFO)
        self.assertEqual(ident.uuid, HOST_UUID)
        self.assertEqual(ident.entry('bios', 'version'), '1813')
        self.assertEqual(ident.entry('bios', 'date'), '')          # not mm/dd/yyyy
        self.assertEqual(ident.entry('bios', 'release'), '5.27')
        self.assertEqual(ident.entry('system', 'serial'), '')       # empty
        self.assertEqual(ident.entry('system', 'colour'), '')       # not a libvirt entry
        self.assertEqual(ident.entry('baseBoard', 'product'), 'PRIME X670-P WIFI')
        self.assertNotIn('processor', [b for b, _ in ident.blocks])

    def test_no_smbios_is_refused(self):
        for bad in ("<sysinfo type='fwcfg'/>", "<sysinfo type='smbios'><system/></sysinfo>"):
            with self.assertRaises(ValueError):
                xmlgen.host_identity(bad)

    def test_a_drive_of_this_pc_with_its_identity(self):
        x = xmlgen.build_xml(drive_spec(identity=xmlgen.host_identity(SYSINFO)))
        r = ET.fromstring(x)
        self.assertEqual(r.find('uuid').text, HOST_UUID)
        self.assertEqual(r.find('os/smbios').get('mode'), 'sysinfo')
        products = [e.text for e in r.findall("sysinfo/system/entry[@name='product']")]
        self.assertEqual(products, ['System & Product'])
        disk = r.find("devices/disk[@device='disk']")
        self.assertEqual(disk.get('type'), 'block')
        self.assertEqual(disk.find('source').get('dev'), '/dev/disk/by-id/nvme-WDC_X_1234')
        self.assertEqual(disk.find('driver').get('type'), 'raw')
        self.assertEqual(disk.find('driver').get('cache'), 'none')
        self.assertEqual(disk.find('target').get('bus'), 'nvme')
        self.assertEqual(disk.find('boot').get('order'), '1')
        self.assertEqual(r.find("devices/disk[@device='cdrom']/boot").get('order'), '2')
        self.assertEqual(r.find("devices/controller[@type='nvme']/serial").text, '12345678')
        vm = r.find(f'metadata/{{{xmlgen.NS}}}vm')
        self.assertEqual((vm.get('identity'), vm.get('imported')), ('host', 'yes'))

    def test_another_uuid_with_this_pcs_identity_is_refused(self):
        with self.assertRaises(ValueError):
            xmlgen.build_xml(drive_spec(identity=xmlgen.host_identity(SYSINFO),
                                        uuid='00000000-0000-0000-0000-000000000001'))

    def test_an_image_on_nvme_gets_a_made_up_serial(self):
        r = ET.fromstring(xmlgen.build_xml(drive_spec(
            disk_path='/var/lib/libvirt/images/w.qcow2', disk_serial='',
            uuid='abcdef01-2345-6789-abcd-ef0123456789')))
        disk = r.find("devices/disk[@device='disk']")
        self.assertEqual((disk.get('type'), disk.find('driver').get('type')), ('file', 'qcow2'))
        self.assertEqual(r.find("devices/controller[@type='nvme']/serial").text,
                         'abcdef0123456789abcd')

    def test_unknown_bus_is_refused(self):
        with self.assertRaises(ValueError):
            xmlgen.build_xml(drive_spec(disk_bus='scsi'))

    @unittest.skipUnless(shutil.which('virt-xml-validate'), 'virt-xml-validate missing')
    def test_libvirt_schema_accepts_it(self):
        for s in (drive_spec(identity=xmlgen.host_identity(SYSINFO)),
                  drive_spec(disk_path='/var/lib/libvirt/images/w.qcow2', disk_bus='sata')):
            with tempfile.NamedTemporaryFile('w', suffix='.xml') as f:
                f.write(xmlgen.build_xml(s))
                f.flush()
                done = subprocess.run(['virt-xml-validate', f.name, 'domain'],
                                      capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stderr)


class FakeTree:
    """A made-up /sys, /dev and udev database."""

    def __init__(self, test):
        self.root = tempfile.mkdtemp()
        test.addCleanup(shutil.rmtree, self.root)
        self.sysfs = os.path.join(self.root, 'sys')
        self.dev = os.path.join(self.root, 'dev')
        self.udev = os.path.join(self.root, 'udev')
        for d in (os.path.join(self.sysfs, 'class', 'block'), os.path.join(self.dev, 'disk', 'by-id'),
                  self.udev):
            os.makedirs(d, exist_ok=True)

    def _write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as f:
            f.write(text)

    def drive(self, name, numbers, parts=(), model='', serial='', sectors=2000000000, ids=()):
        """parts: (partname, numbers, fstype)"""
        real = os.path.join(self.sysfs, 'devices', 'pci', name)
        self._write(os.path.join(real, 'dev'), numbers)
        self._write(os.path.join(real, 'size'), str(sectors))
        self._write(os.path.join(real, 'device', 'model'), model + '   \n')
        os.symlink(real, os.path.join(self.sysfs, 'class', 'block', name))
        self._write(os.path.join(self.dev, name), '')
        self._write(os.path.join(self.udev, f'b{numbers}'), f"E:ID_SERIAL_SHORT={serial}\n")
        for link in ids:
            os.symlink(f'../../{name}', os.path.join(self.dev, 'disk', 'by-id', link))
        for part, pnum, fstype in parts:
            self._write(os.path.join(real, part, 'dev'), pnum)
            self._write(os.path.join(real, part, 'partition'), '1')
            os.symlink(os.path.join(real, part), os.path.join(self.sysfs, 'class', 'block', part))
            self._write(os.path.join(self.dev, part), '')
            self._write(os.path.join(self.udev, f'b{pnum}'),
                        f"E:ID_FS_TYPE={fstype}\nE:ID_PART_ENTRY_UUID=guid-{part}\n")

    def holder(self, under, name, numbers):
        holders = os.path.join(self.sysfs, 'class', 'block', under, 'holders')
        os.makedirs(holders, exist_ok=True)
        os.makedirs(os.path.join(holders, name), exist_ok=True)
        self._write(os.path.join(self.sysfs, 'devices', 'virtual', name, 'dev'), numbers)
        os.symlink(os.path.join(self.sysfs, 'devices', 'virtual', name),
                   os.path.join(self.sysfs, 'class', 'block', name))
        self._write(os.path.join(self.dev, name), '')

    def inspect(self, name, mountinfo='', protected_uuids=()):
        return hostdisk.inspect(os.path.join(self.dev, name), self.sysfs, self.dev, self.udev,
                                mountinfo, set(protected_uuids))

    def btrfs(self, fs_uuid, *members):
        for m in members:
            os.makedirs(os.path.join(self.sysfs, 'fs', 'btrfs', fs_uuid, 'devices', m), exist_ok=True)


def mountinfo(*rows):
    """rows: (numbers, mountpoint, source)"""
    return '\n'.join(f"1 2 {n} / {m} rw - fs {src} rw" for n, m, src in rows)


class HostDiskTests(unittest.TestCase):

    def setUp(self):
        self.t = FakeTree(self)
        self.t.drive('nvme0n1', '259:0', [('nvme0n1p1', '259:1', 'vfat'), ('nvme0n1p2', '259:2', ''),
                                          ('nvme0n1p3', '259:3', 'ntfs')],
                     model='WDC WDS100T2B0C', serial='212435800701',
                     ids=('nvme-eui.e8238fa6bf530001', 'nvme-WDC_WDS100T2B0C_212435800701_1',
                          'nvme-WDC_WDS100T2B0C_212435800701'))
        self.t.drive('nvme1n1', '259:4', [('nvme1n1p1', '259:5', 'vfat'), ('nvme1n1p2', '259:6', 'btrfs')])
        self.t.drive('sda', '8:0', [('sda1', '8:1', 'ntfs')])
        self.t.drive('sdb', '8:16', [('sdb1', '8:17', 'crypto_LUKS')])
        self.t.holder('sdb1', 'dm-0', '253:0')
        self.t.drive('zram0', '252:0')

    def test_a_windows_drive(self):
        d = self.t.inspect('nvme0n1')
        self.assertEqual(d.path, os.path.join(self.t.dev, 'disk', 'by-id', 'nvme-WDC_WDS100T2B0C_212435800701'))
        self.assertEqual((d.model, d.serial, d.size), ('WDC WDS100T2B0C', '212435800701', 2000000000 * 512))
        self.assertEqual(d.parts, ['nvme0n1p1', 'nvme0n1p2', 'nvme0n1p3'])
        self.assertTrue(d.nvme and d.windows_like and not d.bitlocker)
        self.assertEqual((d.refused, d.mounts), ('', []))

    def test_a_by_id_link_finds_the_same_drive(self):
        d = hostdisk.inspect(os.path.join(self.t.dev, 'disk', 'by-id', 'nvme-eui.e8238fa6bf530001'),
                             self.t.sysfs, self.t.dev, self.t.udev, '', set())
        self.assertEqual(d.name, 'nvme0n1')

    def test_partitions_and_odd_devices_are_refused(self):
        for name in ('nvme0n1p3', 'zram0', 'nothere'):
            with self.assertRaises(ValueError):
                self.t.inspect(name)
        with self.assertRaises(ValueError):
            hostdisk.inspect('/etc/passwd', self.t.sysfs, self.t.dev, self.t.udev, '', set())

    def test_mounted_c_is_noticed_but_not_refused(self):
        d = self.t.inspect('nvme0n1', mountinfo(('259:3', '/var/mnt/c', '/dev/nvme0n1p3')))
        self.assertEqual((d.mounts, d.refused), (['/var/mnt/c'], ''))

    def test_btrfs_system_is_found_by_its_mount_source(self):
        # a btrfs subvolume's mount has an anonymous device number: only the source names the disk
        src = '/dev/nvme1n1p2'
        d = self.t.inspect('nvme1n1', mountinfo(('0:35', '/sysroot', src), ('0:36', '/var/home', src)))
        self.assertEqual(d.refused, 'system')
        self.assertIn('/var/home', d.mounts)

    def test_an_open_but_unmounted_luks_counts_as_in_use(self):
        d = self.t.inspect('sdb')
        self.assertEqual((d.refused, d.mounts), ('', ['[used by dm-0]']))
        self.assertIn('Close what holds it', hostdisk.mounted_message(d, '/nonexistent'))

    def test_the_other_device_of_a_btrfs_system_is_refused(self):
        self.t.drive('sdd', '8:48', [('sdd1', '8:49', 'btrfs')])
        self.t.btrfs('a671ba9a', 'nvme1n1p2', 'sdd1')
        d = self.t.inspect('sdd', mountinfo(('0:35', '/sysroot', '/dev/nvme1n1p2')))
        self.assertEqual(d.refused, 'system')

    def test_d_is_known_even_when_it_is_not_mounted(self):
        d = self.t.inspect('sda', '', protected_uuids={'guid-sda1'})
        self.assertEqual((d.refused, d.mounts), ('protected', []))

    def test_d_partuuids_come_from_both_files(self):
        drives_json = os.path.join(self.t.root, 'drives.json')
        letters_json = os.path.join(self.t.root, 'letters.json')
        with open(drives_json, 'w') as f:
            json.dump([{'letter': 'D', 'partuuid': 'AAAA'}, {'letter': 'C', 'partuuid': 'cccc'}], f)
        with open(letters_json, 'w') as f:
            json.dump({'C': 'cccc', 'D': 'bbbb'}, f)
        self.assertEqual(hostdisk.protected_partuuids({'D'}, drives_json, letters_json), {'aaaa', 'bbbb'})
        self.assertEqual(hostdisk.protected_partuuids({'D'}, '/nonexistent', '/nonexistent'), set())
        self.assertEqual(hostdisk.protected_partuuids(set(), drives_json, letters_json), set())

    def test_luks_system_is_found_through_its_holder(self):
        d = self.t.inspect('sdb', mountinfo(('253:0', '/', '/dev/mapper/luks')))
        self.assertEqual(d.refused, 'system')

    def test_d_is_refused(self):
        d = self.t.inspect('sda', mountinfo(('8:1', '/var/mnt/d', '/dev/sda1')))
        self.assertEqual(d.refused, 'protected')

    def test_bitlocker(self):
        self.t.drive('sdc', '8:32', [('sdc1', '8:33', 'vfat'), ('sdc2', '8:34', 'BitLocker')])
        d = self.t.inspect('sdc')
        self.assertTrue(d.bitlocker and d.windows_like)

    def test_the_list_skips_what_isnt_a_drive(self):
        found = [d.name for d in hostdisk.drives(self.t.sysfs, self.t.dev, self.t.udev, '', set())]
        self.assertEqual(found, ['nvme0n1', 'nvme1n1', 'sda', 'sdb'])

    def test_mounted_message_names_the_windows_letter(self):
        letters = os.path.join(self.t.root, 'windows-drives.json')
        with open(letters, 'w') as f:
            json.dump([{'letter': 'C', 'mountpoint': '/var/mnt/c'}, {'letter': 'E', 'mountpoint': '/var/mnt/e'}], f)
        d = self.t.inspect('nvme0n1', mountinfo(('259:3', '/var/mnt/c', '/dev/nvme0n1p3')))
        text = hostdisk.mounted_message(d, letters)
        self.assertIn('  C off', text)
        self.assertNotIn('E off', text)
        self.assertIn('sparkos-windows-drives', text)
        d.mounts = ['/run/media/me/X']
        self.assertIn('sudo umount /run/media/me/X', hostdisk.mounted_message(d, letters))


def fake_drive(name='nvme0n1', mounts=(), refused='', fs=None):
    return hostdisk.HostDrive(name=name, path=f'/dev/disk/by-id/nvme-TEST_{name}', model='TEST',
                              serial='SER1', size=10 ** 12, parts=[f'{name}p1'], mounts=list(mounts),
                              fs_types=fs if fs is not None else {'p1': 'vfat', 'p3': 'ntfs'},
                              refused=refused)


@unittest.skipUnless(HAVE_LIBVIRT, 'python3-libvirt missing')
class ImportTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        os.environ['XDG_STATE_HOME'] = self.tmp
        os.environ['XDG_CACHE_HOME'] = self.tmp
        self.m = core.Manager('test:///default')
        self.m.connect()
        self.addCleanup(self.m.close)
        self.m.msdm_path = os.path.join(self.tmp, 'no-msdm')
        # the test driver's own SMBIOS has no system UUID: use a real-looking one
        self.m.host_identity = lambda: xmlgen.host_identity(SYSINFO)
        self.drives = {}
        self.m.inspect_drive = lambda path: self.drives[os.path.basename(path).split('_')[-1]]
        self.deleted = []
        self.m._delete_path = self.deleted.append
        self.names = []

    def tearDown(self):
        for name in self.names:
            try:
                dom = self.m.conn.lookupByName(name)
                if dom.isActive():
                    dom.destroy()
                dom.undefine()
            except Exception:
                pass

    def import_drive(self, drive, **kw):
        self.drives[drive.name] = drive
        kw.setdefault('name', 'win-' + drive.name)
        self.names.append(kw['name'])
        return self.m.import_machine(f'/dev/{drive.name}', **kw)

    def test_a_windows_drive_gets_this_pcs_identity_and_nvme(self):
        vm, notes = self.import_drive(fake_drive())
        root = self.m.xml_of(self.m.lookup(vm.name), inactive=True)
        self.assertEqual(core.host_drives_of(root), ['/dev/disk/by-id/nvme-TEST_nvme0n1'])
        self.assertEqual(root.find("devices/disk[@type='block']/target").get('bus'), 'nvme')
        self.assertEqual(root.find('os/smbios').get('mode'), 'sysinfo')
        self.assertEqual(vm.uuid, HOST_UUID)
        self.assertEqual(root.find("sysinfo/baseBoard/entry[@name='product']").text, 'PRIME X670-P WIFI')
        self.assertEqual(vm.preset, 'win11')
        self.assertTrue(any('activated' in n for n in notes))
        self.assertFalse(any('product key' in n for n in notes))

    def test_identity_is_read_from_libvirt(self):
        ident = core.Manager.host_identity(self.m)        # the test driver's own SMBIOS
        self.assertEqual(ident.entry('bios', 'vendor'), 'LENOVO')

    def test_identity_can_be_left_out(self):
        vm, _ = self.import_drive(fake_drive(), this_pc=False)
        root = self.m.xml_of(self.m.lookup(vm.name), inactive=True)
        self.assertIsNone(root.find('os/smbios'))
        self.assertNotEqual(vm.uuid, HOST_UUID)

    def test_only_one_machine_can_be_this_pc(self):
        self.import_drive(fake_drive('nvme0n1'))
        with self.assertRaisesRegex(core.BoxesError, 'identity'):
            self.import_drive(fake_drive('nvme2n1'))

    def test_one_drive_one_machine(self):
        self.import_drive(fake_drive(), this_pc=False)
        with self.assertRaisesRegex(core.BoxesError, 'already uses'):
            self.import_drive(fake_drive(), name='again', this_pc=False)

    def test_system_and_d_drives_are_refused(self):
        for refused in ('system', 'protected'):
            with self.assertRaises(core.BoxesError):
                self.import_drive(fake_drive(refused=refused))
        self.assertEqual(self.m.list_vms(), [v for v in self.m.list_vms() if v.name == 'test'])

    def test_mounted_bitlocker_and_msdm_are_told(self):
        open(os.path.join(self.tmp, 'msdm'), 'w').close()
        self.m.msdm_path = os.path.join(self.tmp, 'msdm')
        _vm, notes = self.import_drive(fake_drive(mounts=['/var/mnt/c'],
                                                  fs={'p1': 'vfat', 'p3': 'BitLocker'}))
        text = '\n'.join(notes)
        self.assertIn('/var/mnt/c', text)
        self.assertIn('recovery key', text)
        self.assertIn('product key', text)

    def test_a_drive_without_windows_partitions_is_questioned(self):
        _vm, notes = self.import_drive(fake_drive(fs={'p1': 'ext4'}), this_pc=False)
        self.assertTrue(any('is Windows on it' in n for n in notes))

    def test_start_waits_until_the_drive_is_free(self):
        vm, _ = self.import_drive(fake_drive(), this_pc=False)
        self.drives['nvme0n1'] = fake_drive(mounts=['/var/mnt/c'])
        with self.assertRaisesRegex(core.BoxesError, 'open on this PC'):
            self.m.start(vm.name)
        self.drives['nvme0n1'] = fake_drive(mounts=['/', '/var'], refused='system')
        with self.assertRaisesRegex(core.BoxesError, 'running SparkOS'):
            self.m.start(vm.name)
        self.drives['nvme0n1'] = fake_drive()
        self.m.start(vm.name)
        self.assertEqual(self.m.info(self.m.lookup(vm.name)).state, 'running')

    def test_start_refuses_a_drive_that_is_now_d(self):
        vm, _ = self.import_drive(fake_drive(), this_pc=False)
        self.drives['nvme0n1'] = fake_drive(refused='protected')
        with self.assertRaisesRegex(core.BoxesError, 'windows-drives.conf'):
            self.m.start(vm.name)

    def test_a_drive_without_a_fixed_name_is_refused(self):
        drive = fake_drive()
        drive.path = '/dev/nvme0n1'
        with self.assertRaisesRegex(core.BoxesError, 'fixed name'):
            self.import_drive(drive)

    def test_no_snapshots_on_a_drive(self):
        vm, _ = self.import_drive(fake_drive(), this_pc=False)
        with self.assertRaisesRegex(core.BoxesError, 'snapshot'):
            self.m.take_snapshot(vm.name, 'before')

    def test_deleting_the_machine_never_deletes_the_drive(self):
        vm, _ = self.import_drive(fake_drive(), this_pc=False)
        self.m.delete_vm(vm.name, delete_disks=True)
        self.assertEqual(self.deleted, [])
        self.assertFalse(self.m.vm_exists(vm.name))

    def test_an_extra_disk_next_to_nvme_goes_on_sata(self):
        vm, _ = self.import_drive(fake_drive(), this_pc=False)
        self.m.create_disk = lambda name, gb, suffix='': f'/var/lib/libvirt/images/{name}{suffix}.qcow2'
        self.m.add_disk(vm.name, 10)
        root = self.m.xml_of(self.m.lookup(vm.name), inactive=True)
        targets = [(d.find('target').get('dev'), d.find('target').get('bus'))
                   for d in root.findall("devices/disk[@device='disk']")]
        self.assertEqual(targets, [('nvme0n1', 'nvme'), ('sda', 'sata')])

    def test_bad_choices(self):
        for kw in ({'preset': 'amiga'}, {'bus': 'scsi'}, {'memory_mb': 10 ** 9}):
            with self.assertRaises(core.BoxesError):
                self.import_drive(fake_drive(), this_pc=False, **kw)

    def test_an_image_is_converted_into_the_pool(self):
        image = os.path.join(self.tmp, 'Old PC.img')
        with open(image, 'wb') as f:
            f.write(b'\0' * 65536)
        seen = []

        def convert(src, fmt, dest, progress):
            seen.append((src, fmt, dest))
            progress(10000, 10000)
        self.m.convert = convert
        got = []
        self.names.append('Old PC')
        vm, notes = self.m.import_machine(image, preset='win10', progress=lambda d, t: got.append((d, t)))
        self.assertEqual(vm.name, 'Old PC')
        self.assertEqual(seen[0][:2], (image, 'raw'))
        self.assertTrue(seen[0][2].endswith('/Old-PC.qcow2'))
        self.assertEqual(got, [(10000, 10000)])
        root = self.m.xml_of(self.m.lookup(vm.name), inactive=True)
        disk = root.find("devices/disk[@device='disk']")
        self.assertEqual((disk.get('type'), disk.find('target').get('bus')), ('file', 'sata'))
        self.assertIsNone(root.find('os/smbios'))           # an image may come from another PC

    def test_a_failed_copy_is_cleaned_up(self):
        image = os.path.join(self.tmp, 'w.img')
        open(image, 'wb').close()

        def convert(src, fmt, dest, progress):
            raise core.BoxesError('the copy failed: no space')
        self.m.convert = convert
        with self.assertRaisesRegex(core.BoxesError, 'no space'):
            self.m.import_machine(image, name='w')
        self.assertTrue(self.deleted and self.deleted[0].endswith('/w.qcow2'))
        self.assertFalse(self.m.vm_exists('w'))

    def test_a_copy_that_cannot_fit_is_refused_first(self):
        image = os.path.join(self.tmp, 'w.img')
        with open(image, 'wb') as f:
            f.write(os.urandom(4096))
        self.m.pool_free = lambda pool: 100
        self.m.convert = lambda *a: self.fail('copied anyway')
        with self.assertRaisesRegex(core.BoxesError, 'free'):
            self.m.import_machine(image, name='w')

    def test_unknown_file_kinds_are_refused(self):
        path = os.path.join(self.tmp, 'w.iso')
        open(path, 'wb').close()
        with self.assertRaisesRegex(core.BoxesError, 'vhdx'):
            self.m.import_machine(path, name='w')


@unittest.skipUnless(HAVE_QEMU_IMG, 'qemu-img missing')
class ImageCheckTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def make(self, name, *args, size='64M'):
        path = os.path.join(self.tmp, name)
        subprocess.run(['qemu-img', 'create', '-q', *args, path, size], check=True)
        return path

    def test_a_plain_image_passes(self):
        path = self.make('a.vhdx', '-f', 'vhdx')
        self.assertEqual(core.check_image(path, core.image_format(path)), (64 * 1024 * 1024, False))

    def test_a_compressed_vmdk_counts_its_whole_size(self):
        path = self.make('s.vmdk', '-f', 'vmdk', '-o', 'subformat=streamOptimized')
        self.assertEqual(core.check_image(path, 'vmdk'), (64 * 1024 * 1024, True))

    def test_a_backing_file_is_refused(self):
        base = self.make('base.qcow2', '-f', 'qcow2')
        top = self.make('top.qcow2', '-f', 'qcow2', '-F', 'qcow2', '-b', base)
        with self.assertRaisesRegex(core.BoxesError, 'changes'):
            core.check_image(top, 'qcow2')

    def test_a_split_vmdk_is_refused(self):
        path = self.make('split.vmdk', '-f', 'vmdk', '-o', 'subformat=twoGbMaxExtentSparse')
        with self.assertRaisesRegex(core.BoxesError, 'several files'):
            core.check_image(path, 'vmdk')

    def test_the_wrong_kind_is_refused(self):
        path = self.make('fake.vhdx', '-f', 'qcow2')
        with self.assertRaisesRegex(core.BoxesError, "isn't a vhdx"):
            core.check_image(path, 'vhdx')

    def test_convert_runs_qemu_img_and_reports_progress(self):
        if os.geteuid() == 0:
            self.skipTest('as root')
        src = self.make('a.vhd', '-f', 'vpc', size='16M')
        dest = os.path.join(self.tmp, 'out.qcow2')
        orig = os.environ.get('PATH', '')
        # pkexec is replaced by a script that just runs the command, so no password is asked
        bin_dir = os.path.join(self.tmp, 'bin')
        os.makedirs(bin_dir)
        with open(os.path.join(bin_dir, 'pkexec'), 'w') as f:
            f.write('#!/bin/sh\nexec "$@"\n')
        os.chmod(os.path.join(bin_dir, 'pkexec'), 0o755)
        os.environ['PATH'] = bin_dir + os.pathsep + orig
        self.addCleanup(os.environ.__setitem__, 'PATH', orig)
        seen = []
        core.convert_image(src, 'vpc', dest, lambda d, t: seen.append((d, t)))
        info = json.loads(subprocess.run(['qemu-img', 'info', '--output=json', dest],
                                         capture_output=True, text=True, check=True).stdout)
        self.assertEqual(info['format'], 'qcow2')
        self.assertEqual(seen[-1], (10000, 10000))


class CliTests(unittest.TestCase):

    def test_import_options(self):
        o = cli.parse(['--import', '/dev/nvme0n1', '--system', 'win10', '--no-this-pc',
                       '--disk-bus', 'sata', '--memory', '8192'])
        self.assertEqual((o.import_source, o.system, o.this_pc, o.disk_bus, o.memory),
                         ('/dev/nvme0n1', 'win10', False, 'sata', 8192))
        o = cli.parse(['--import', 'w.vhdx'])
        self.assertEqual((o.this_pc, o.system, o.disk_bus), (None, 'win11', ''))
        self.assertTrue(cli.parse(['--drives']).drives)


if __name__ == '__main__':
    unittest.main()
