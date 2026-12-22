"""Tests for installer/system_files/shared/usr/libexec/sparkos-pick-image.

Run: python3 -I -m unittest discover -s installer/tests -v"""

import importlib.machinery
import importlib.util
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', 'system_files', 'shared', 'usr', 'libexec', 'sparkos-pick-image')
_loader = importlib.machinery.SourceFileLoader('sparkos_pick_image', SCRIPT)
_spec = importlib.util.spec_from_loader('sparkos_pick_image', _loader)
pick_image = importlib.util.module_from_spec(_spec)
_loader.exec_module(pick_image)

Dev = pick_image.Device
AMD_GPU = Dev(0x1002, 0x73bf, 0x030000)        # Radeon RX 6800
INTEL_IGPU = Dev(0x8086, 0xa780, 0x030000)     # Raptor Lake UHD 770
RTX_3070 = Dev(0x10de, 0x2484, 0x030000)
RTX_4090 = Dev(0x10de, 0x2684, 0x030000)
RTX_5080 = Dev(0x10de, 0x2c02, 0x030000)
GTX_1660 = Dev(0x10de, 0x2184, 0x030000)       # Turing without RT cores: open driver works
TU102 = Dev(0x10de, 0x1e02, 0x030000)          # first Turing ID (Titan RTX)
LAPTOP_RTX_3060 = Dev(0x10de, 0x2560, 0x030200)  # 3D controller class on hybrid laptops
GTX_1080 = Dev(0x10de, 0x1b80, 0x030000)       # Pascal: open driver doesn't support it
GT_710 = Dev(0x10de, 0x128b, 0x030000)         # Kepler
NV_AUDIO = Dev(0x10de, 0x228b, 0x040300)       # the HDMI audio function of an RTX 3070
NV_USB_C = Dev(0x10de, 0x1ad8, 0x0c0330)       # Turing's USB-C controller
VIRTIO_GPU = Dev(0x1af4, 0x1050, 0x030000)


class PickTest(unittest.TestCase):
    def assertPicks(self, devices, image, cmdline=''):
        got, _reason = pick_image.pick(devices, cmdline)
        self.assertEqual(got, image)

    def test_amd_or_intel_gets_main_image(self):
        self.assertPicks([AMD_GPU], 'sparkos')
        self.assertPicks([INTEL_IGPU], 'sparkos')

    def test_vm_gets_main_image(self):
        self.assertPicks([VIRTIO_GPU], 'sparkos')
        self.assertPicks([], 'sparkos')

    def test_turing_and_newer_get_nvidia_image(self):
        for gpu in (RTX_3070, RTX_4090, RTX_5080, GTX_1660, TU102):
            with self.subTest(gpu=hex(gpu.device)):
                self.assertPicks([gpu, NV_AUDIO], 'sparkos-nvidia')

    def test_hybrid_laptop_gets_nvidia_image(self):
        self.assertPicks([INTEL_IGPU, LAPTOP_RTX_3060], 'sparkos-nvidia')

    def test_older_nvidia_gets_main_image(self):
        # Nvidia's open kernel modules start at Turing; the main image's nouveau drives these
        self.assertPicks([GTX_1080], 'sparkos')
        self.assertPicks([GT_710], 'sparkos')

    def test_nvidia_functions_that_are_not_graphics_do_not_count(self):
        self.assertPicks([AMD_GPU, NV_AUDIO, NV_USB_C], 'sparkos')

    def test_old_and_new_nvidia_together_gets_nvidia_image(self):
        self.assertPicks([GTX_1080, RTX_3070], 'sparkos-nvidia')

    def test_kernel_argument_overrides(self):
        self.assertPicks([AMD_GPU], 'sparkos-nvidia', 'quiet rd.live.image sparkos.image=sparkos-nvidia')
        self.assertPicks([RTX_3070], 'sparkos', 'sparkos.image=sparkos quiet')

    def test_unknown_kernel_argument_value_is_ignored(self):
        self.assertPicks([RTX_3070], 'sparkos-nvidia', 'sparkos.image=bazzite')

    def test_reason_names_the_choice(self):
        _image, reason = pick_image.pick([RTX_3070], '')
        self.assertIn('Nvidia', reason)
        _image, reason = pick_image.pick([GTX_1080], '')
        self.assertIn('GTX 16', reason)


class RenderTest(unittest.TestCase):
    def test_placeholder_is_replaced_everywhere(self):
        text = 'ostreecontainer --url=@SPARKOS_IMAGE@ --x\nbootc switch @SPARKOS_IMAGE@\n'
        out = pick_image.render(text, 'ghcr.io/wolklaw/sparkos-nvidia:stable')
        self.assertNotIn('@SPARKOS_IMAGE@', out)
        self.assertEqual(out.count('ghcr.io/wolklaw/sparkos-nvidia:stable'), 2)

    def test_template_without_placeholder_is_an_error(self):
        with self.assertRaises(ValueError):
            pick_image.render('ostreecontainer --url=ghcr.io/x:y\n', 'ghcr.io/wolklaw/sparkos:stable')


def _make_root(tmp, devices, cmdline='quiet rd.live.image', payloads=None):
    for i, d in enumerate(devices):
        p = os.path.join(tmp, 'sys/bus/pci/devices', f'0000:0{i}:00.0')
        os.makedirs(p)
        for name, value, width in (('vendor', d.vendor, 4), ('device', d.device, 4), ('class', d.klass, 6)):
            with open(os.path.join(p, name), 'w') as f:
                f.write(f'0x{value:0{width}x}\n')
    os.makedirs(os.path.join(tmp, 'proc'))
    with open(os.path.join(tmp, 'proc/cmdline'), 'w') as f:
        f.write(cmdline + '\n')
    share = os.path.join(tmp, 'usr/share/sparkos-installer')
    os.makedirs(share)
    with open(os.path.join(share, 'payloads.json'), 'w') as f:
        json.dump(payloads or {'sparkos': 'ghcr.io/wolklaw/sparkos:stable',
                               'sparkos-nvidia': 'ghcr.io/wolklaw/sparkos-nvidia:stable'}, f)
    for template, target in pick_image.TEMPLATES:
        with open(os.path.join(tmp, template.lstrip('/')), 'w') as f:
            f.write(f'# {os.path.basename(target)}\nref @SPARKOS_IMAGE@\n')
        os.makedirs(os.path.dirname(os.path.join(tmp, target.lstrip('/'))), exist_ok=True)


class MainTest(unittest.TestCase):
    def run_main(self, devices, **kw):
        tmp = tempfile.mkdtemp()
        _make_root(tmp, devices, **kw)
        code = pick_image.main(tmp)
        return tmp, code

    def read(self, tmp, path):
        with open(os.path.join(tmp, path.lstrip('/'))) as f:
            return f.read()

    def test_nvidia_pc_gets_nvidia_ref_in_every_kickstart(self):
        tmp, code = self.run_main([INTEL_IGPU, RTX_4090])
        self.assertEqual(code, 0)
        for _template, target in pick_image.TEMPLATES:
            self.assertIn('ref ghcr.io/wolklaw/sparkos-nvidia:stable', self.read(tmp, target))
        state = json.loads(self.read(tmp, pick_image.STATE))
        self.assertEqual(state['image'], 'sparkos-nvidia')
        self.assertEqual(state['ref'], 'ghcr.io/wolklaw/sparkos-nvidia:stable')
        self.assertIn('Nvidia', state['reason'])

    def test_amd_pc_gets_main_ref(self):
        tmp, code = self.run_main([AMD_GPU])
        self.assertEqual(code, 0)
        for _template, target in pick_image.TEMPLATES:
            self.assertIn('ref ghcr.io/wolklaw/sparkos:stable', self.read(tmp, target))
        self.assertEqual(json.loads(self.read(tmp, pick_image.STATE))['image'], 'sparkos')

    def test_runs_twice_from_the_templates(self):
        tmp, _ = self.run_main([AMD_GPU])
        with open(os.path.join(tmp, 'proc/cmdline'), 'w') as f:
            f.write('sparkos.image=sparkos-nvidia\n')
        self.assertEqual(pick_image.main(tmp), 0)
        _template, target = pick_image.TEMPLATES[0]
        self.assertIn('ref ghcr.io/wolklaw/sparkos-nvidia:stable', self.read(tmp, target))

    def test_missing_payload_fails_without_writing_a_choice(self):
        tmp, code = self.run_main([RTX_3070], payloads={'sparkos': 'ghcr.io/wolklaw/sparkos:stable'})
        self.assertNotEqual(code, 0)
        self.assertFalse(os.path.exists(os.path.join(tmp, pick_image.STATE.lstrip('/'))))


if __name__ == '__main__':
    unittest.main()
