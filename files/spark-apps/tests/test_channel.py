import json
import os
import unittest

from helpers import HAVE_OPENSSL, NOW, Fixture, app_files, bundle_bytes, entry_for, signed_index
from sparkapps import INDEX_URLS, channel, store
from test_store import FakeNet

STABLE_REF = 'ostree-image-signed:docker://ghcr.io/wolklaw/sparkos:stable'
LATEST_REF = 'ostree-image-signed:docker://ghcr.io/wolklaw/sparkos:latest'


class ChannelParsing(unittest.TestCase):
    def test_tag_of_a_reference(self):
        for ref, tag in [
            (STABLE_REF, 'stable'),
            (LATEST_REF, 'latest'),
            ('ostree-image-signed:docker://ghcr.io/wolklaw/sparkos-nvidia:stable', 'stable'),
            ('ostree-unverified-registry:ghcr.io/wolklaw/sparkos:testing', 'testing'),
            ('ghcr.io/wolklaw/sparkos:20261204-45', '20261204-45'),
            ('ghcr.io/wolklaw/sparkos', ''),
            ('localhost:5000/sparkos', ''),
            ('ghcr.io/wolklaw/sparkos:stable@sha256:' + 'a' * 64, 'stable'),
            ('ghcr.io/wolklaw/sparkos@sha256:' + 'a' * 64, ''),
            ('', ''), (None, ''),
        ]:
            self.assertEqual(channel.image_tag(ref), tag, ref)

    def test_stable_image_is_stable_everything_else_testing(self):
        self.assertEqual(channel.channel_of_ref(STABLE_REF), 'stable')
        for ref in (LATEST_REF, '', 'ghcr.io/wolklaw/sparkos:testing',
                    'ghcr.io/wolklaw/sparkos:br-x-45', 'ghcr.io/wolklaw/sparkos:stable-old'):
            self.assertEqual(channel.channel_of_ref(ref), 'testing', ref)

    def test_setting_overrides_the_image(self):
        self.assertEqual(channel.resolve('', STABLE_REF), 'stable')
        self.assertEqual(channel.resolve('auto', LATEST_REF), 'testing')
        self.assertEqual(channel.resolve('testing', STABLE_REF), 'testing')
        self.assertEqual(channel.resolve('STABLE', LATEST_REF), 'stable')
        self.assertEqual(channel.resolve('nonsense', STABLE_REF), 'stable')

    def test_each_channel_has_its_own_index(self):
        self.assertNotEqual(INDEX_URLS['stable'], INDEX_URLS['testing'])
        self.assertIn('/apps-index-stable/', channel.index_url('stable'))
        self.assertIn('/apps-index/', channel.index_url('testing'))
        self.assertEqual(channel.index_url('weird'), channel.index_url('testing'))

    def test_conf_value(self):
        text = '# c\nautomatic = yes\napps_channel = "Stable"  # x\n'
        self.assertEqual(channel.conf_value(text), 'stable')
        self.assertEqual(channel.conf_value('automatic = yes\n'), '')

    def test_booted_ref_from_bootc_then_rpm_ostree(self):
        bootc = json.dumps({'status': {'booted': {'image': {'image': {'image': STABLE_REF}}}}})
        self.assertEqual(channel.booted_ref(lambda cmd: bootc), STABLE_REF)
        rpm = json.dumps({'deployments': [{'booted': False, 'container-image-reference': 'x'},
                                          {'booted': True,
                                           'container-image-reference': LATEST_REF}]})
        self.assertEqual(channel.booted_ref(lambda cmd: rpm if cmd[0] == 'rpm-ostree' else None),
                         LATEST_REF)
        self.assertEqual(channel.booted_ref(lambda cmd: None), '')
        self.assertEqual(channel.booted_ref(lambda cmd: 'not json'), '')


@unittest.skipUnless(HAVE_OPENSSL, 'needs /usr/bin/openssl')
class ChannelStore(Fixture):
    slug = 'spark-calc'

    def setUp(self):
        super().setUp()
        self.image_app(self.slug, '1.0.0', 1)

    def index_for(self, version, serial):
        data = bundle_bytes(app_files(self.slug, version, 1))
        e = entry_for(self.slug, version, data, 1)
        return signed_index(self.priv, {self.slug: e}, serial=serial), e['url'], data

    def test_conf_decides_the_channel(self):
        os.makedirs(os.path.dirname(self.paths.conf), exist_ok=True)
        self.assertEqual(store.configured_channel(self.paths, STABLE_REF), 'stable')
        self.assertEqual(store.configured_channel(self.paths, LATEST_REF), 'testing')
        with open(self.paths.conf, 'w') as f:
            f.write('apps_channel = testing\n')
        self.assertEqual(store.configured_channel(self.paths, STABLE_REF), 'testing')
        with open(self.paths.conf, 'w') as f:
            f.write('apps_channel = auto\n')
        self.assertEqual(store.configured_channel(self.paths, STABLE_REF), 'stable')

    def run_on(self, ch, files):
        net = FakeNet(files)
        store.run_update(self.paths, channel=ch, now=NOW, fetcher=net, compile_pyc=False)
        return net

    def test_stable_reads_the_stable_index(self):
        idx, url, data = self.index_for('1.0.1', 1)
        net = self.run_on('stable', {INDEX_URLS['stable']: idx, url: data})
        self.assertEqual(net.asked[0], INDEX_URLS['stable'])
        net = self.run_on('testing', {INDEX_URLS['testing']: idx, url: data})
        self.assertEqual(net.asked[0], INDEX_URLS['testing'])

    def test_serials_are_kept_per_channel(self):
        # testing is at serial 40, stable's index counts from 1: switching is not a rollback
        idx40, url, data = self.index_for('1.0.1', 40)
        self.run_on('testing', {INDEX_URLS['testing']: idx40, url: data})
        idx2, _, _ = self.index_for('1.0.1', 2)
        self.run_on('stable', {INDEX_URLS['stable']: idx2, url: data})
        state = store.load_state(self.paths)
        self.assertEqual(state['last_result'], 'ok')
        self.assertEqual(state['serials'], {'testing': 40, 'stable': 2})
        self.assertEqual(state['channel'], 'stable')
        # within a channel the serial still can't drop
        idx1, _, _ = self.index_for('1.0.1', 1)
        self.run_on('stable', {INDEX_URLS['stable']: idx1})
        self.assertEqual(store.load_state(self.paths)['last_result'], 'refused')

    def test_old_state_serial_belongs_to_testing(self):
        state = store.new_state()
        state.pop('serials')
        state['serial'] = 7
        self.assertEqual(store.last_serial(state, 'testing'), 7)
        self.assertEqual(store.last_serial(state, 'stable'), 0)


if __name__ == '__main__':
    unittest.main()
