"""Real inotify plus temporary sysfs/procfs-shaped trees; run with python3 -m unittest."""
import importlib.machinery
import importlib.util
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

script = Path(__file__).with_name('ds-inhibit')
spec = importlib.util.spec_from_loader('ds_inhibit', importlib.machinery.SourceFileLoader('ds_inhibit', str(script)))
ds = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ds)


class InotifyTests(unittest.TestCase):
    def test_create_and_device_lifecycle_with_fake_sys_proc(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            dev, sysroot, proc = base / 'dev', base / 'sys', base / 'proc'
            dev.mkdir()
            device = sysroot / 'class/hidraw/hidraw7/device'
            inp = device / 'input/input2'
            inp.mkdir(parents=True)
            (inp / 'mouse0').mkdir()
            (device / 'driver').symlink_to('/drivers/sony')
            inhibited = inp / 'inhibited'
            inhibited.write_text('0\n')
            steamfd = proc / '123/fd'
            steamfd.mkdir(parents=True)
            (steamfd / '3').symlink_to(dev / 'hidraw7')
            (proc / '123/comm').write_text('steam\n')

            server = ds.InhibitionServer()
            server._inotify.close()
            server._inotify = ds.Inotify()
            server._inotify.add_watch(str(dev), ds.IN_CREATE)
            with patch.object(ds, 'DEV_ROOT', str(dev)), patch.object(ds, 'SYS_ROOT', str(sysroot)), \
                    patch.object(ds, 'PROC_ROOT', str(proc)), patch.object(ds.os, 'access', return_value=True):
                node = dev / 'hidraw7'
                node.touch()
                events = server._inotify.read_events()
                self.assertTrue(any(mask & ds.IN_CREATE and name == 'hidraw7' for _, mask, name in events))
                server._event(*next((wd, mask, name) for wd, mask, name in events if mask & ds.IN_CREATE))
                self.assertEqual(inhibited.read_text(), '1\n')
                (steamfd / '3').unlink()
                server._check(str(node))
                self.assertEqual(inhibited.read_text(), '0\n')
                node.unlink()
                for wd, mask, name in server._inotify.read_events():
                    server._event(wd, mask, name)
                self.assertNotIn(str(node), server._inotify.paths.values())
            server._inotify.close()


if __name__ == '__main__':
    unittest.main()
