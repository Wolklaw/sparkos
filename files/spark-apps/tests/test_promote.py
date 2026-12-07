import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

import gather
import promote
from sparkapps import index as index_mod

NOW = 1_800_000_000
DAY = 86400
D1 = 'sha256:' + '1' * 64
D2 = 'sha256:' + '2' * 64
D3 = 'sha256:' + '3' * 64


def cand(digest, age_days, build=True, boot=True):
    return {'digest': digest, 'created': NOW - int(age_days * DAY), 'build_ok': build,
            'boot_ok': boot}


def pick(cands, **kw):
    kw.setdefault('min_days', 3)
    return promote.select_image(cands, now=NOW, **kw)


class ImageRule(unittest.TestCase):
    def test_newest_old_enough_image(self):
        digest, _ = pick([cand(D1, 10), cand(D2, 4), cand(D3, 1)])
        self.assertEqual(digest, D2, "D3 is too young, D2 is the newest that is old enough")

    def test_exactly_the_minimum_age_counts(self):
        self.assertEqual(pick([cand(D1, 3)])[0], D1)
        self.assertIsNone(pick([cand(D1, 2.99)])[0])

    def test_failed_build_or_boot_test_is_skipped(self):
        self.assertEqual(pick([cand(D1, 10), cand(D2, 5, boot=False)])[0], D1)
        self.assertEqual(pick([cand(D1, 10), cand(D2, 5, build=False)])[0], D1)
        self.assertIsNone(pick([cand(D2, 5, boot=False)])[0])

    def test_unknown_result_counts_as_not_passed(self):
        c = cand(D1, 10)
        del c['boot_ok']
        self.assertIsNone(pick([c])[0])

    def test_open_regression_issue_blocks(self):
        digest, why = pick([cand(D1, 10)], blockers=1)
        self.assertIsNone(digest)
        self.assertIn('regression', why)

    def test_hold_blocks(self):
        self.assertIsNone(pick([cand(D1, 10)], held=True)[0])

    def test_never_goes_back(self):
        old = NOW - 20 * DAY
        self.assertIsNone(pick([cand(D1, 10)], stable_created=NOW - 10 * DAY)[0])
        self.assertEqual(pick([cand(D1, 10)], stable_created=old)[0], D1)

    def test_nothing_on_testing(self):
        self.assertIsNone(pick([])[0])

    def test_force_skips_age_and_blockers_but_not_checks(self):
        self.assertEqual(pick([cand(D1, 0.1)], force=D1, blockers=2, held=True)[0], D1)
        self.assertIsNone(pick([cand(D1, 5, boot=False)], force=D1)[0])
        self.assertIsNone(pick([cand(D1, 5)], force=D2)[0], "not on testing")
        self.assertIsNone(pick([cand(D1, 5)], force='latest')[0], "not a digest")


def run(sha, ok, at):
    return {'sha': sha, 'conclusion': 'success' if ok else 'failure', 'created': at}


def tested(*digests):
    return {'id': 1, 'created': 0, 'digests': list(digests)}


class Candidates(unittest.TestCase):
    def images(self):
        return {'aaaaaaa': {'tag': 'aaaaaaa-45', 'digest': D1, 'created': 100},
                'bbbbbbb': {'tag': 'bbbbbbb-45', 'digest': D2, 'created': 200}}

    def test_pass_needs_build_and_a_boot_test_of_that_image(self):
        builds = [run('a' * 40, True, 100), run('b' * 40, True, 200)]
        boots = [tested(D1)]
        got = {c['tag']: c for c in promote.make_candidates(builds, boots, self.images())}
        self.assertTrue(got['aaaaaaa-45']['build_ok'] and got['aaaaaaa-45']['boot_ok'])
        self.assertTrue(got['bbbbbbb-45']['build_ok'])
        self.assertFalse(got['bbbbbbb-45']['boot_ok'])

    def test_boot_test_of_an_older_build_does_not_count(self):
        # the commit was built again at 300 (daily schedule): its tag is D3 now, D1 was tested
        builds = [run('a' * 40, True, 100), run('a' * 40, True, 300)]
        images = {'aaaaaaa': {'tag': 'aaaaaaa-45', 'digest': D3, 'created': 300}}
        self.assertFalse(promote.make_candidates(builds, [tested(D1)], images)[0]['boot_ok'])
        self.assertTrue(promote.make_candidates(builds, [tested(D1), tested(D3)],
                                                images)[0]['boot_ok'])

    def test_boot_test_of_another_image_does_not_count(self):
        # a's test started when b was already main's newest commit, so GitHub files it under b
        builds = [run('a' * 40, True, 100), run('b' * 40, True, 200)]
        boots = [dict(tested(D1), sha='b' * 40, conclusion='success', created=250)]
        got = {c['tag']: c for c in promote.make_candidates(builds, boots, self.images())}
        self.assertTrue(got['aaaaaaa-45']['boot_ok'])
        self.assertFalse(got['bbbbbbb-45']['boot_ok'])

    def test_run_without_a_record_passes_nothing(self):
        got = promote.make_candidates([run('a' * 40, True, 100)], [tested()], self.images())
        self.assertFalse(any(c['boot_ok'] for c in got))

    def test_failed_or_missing_build(self):
        got = promote.make_candidates([run('a' * 40, False, 100)], [tested(D1)],
                                      self.images())
        self.assertFalse(any(c['build_ok'] or c['boot_ok'] for c in got))

    def test_feeds_the_selection(self):
        builds = [run('a' * 40, True, NOW - 9 * DAY)]
        boots = [tested(D1)]
        images = {'aaaaaaa': {'tag': 'aaaaaaa-45', 'digest': D1, 'created': NOW - 9 * DAY}}
        cands = promote.make_candidates(builds, boots, images)
        self.assertEqual(pick(cands)[0], D1)


class BootTests(unittest.TestCase):
    def test_digests_come_from_the_artifacts_of_passed_runs(self):
        at = '2026-12-06T20:08:40Z'
        listed = [{'databaseId': 11, 'conclusion': 'success', 'createdAt': at},
                  {'databaseId': 12, 'conclusion': 'failure', 'createdAt': at},
                  {'databaseId': 13, 'conclusion': 'success', 'createdAt': at},
                  {'databaseId': 14, 'conclusion': '', 'createdAt': at}]
        artifacts = {11: ['boot-test-results', 'boot-tested-' + '1' * 64],
                     13: ['boot-test-results', 'boot-tested-123', 'x-boot-tested-' + '3' * 64]}

        def fake(cmd):
            if cmd[:3] == ['gh', 'run', 'list']:
                return json.dumps(listed)
            # a run that didn't pass isn't in artifacts, so asking about one fails here
            return '\n'.join(artifacts[int(cmd[2].split('/runs/')[1].split('/')[0])]) + '\n'
        with mock.patch.object(gather, 'run', fake):
            got = gather.boot_tests('o/r', 9)
        self.assertEqual([(t['id'], t['digests']) for t in got], [(11, [D1]), (13, [])])


def entry(slug, version):
    return {'version': version, 'system_api': 1, 'sha256': 'a' * 64, 'size': 10,
            'url': f'https://github.com/Wolklaw/sparkos/releases/download/app-{slug}-{version}/'
                   f'{slug}-{version}.tar.gz'}


def payload(apps, serial=1, issued=NOW - DAY):
    return {'type': 'sparkos-app-index', 'format': 1, 'serial': serial,
            'issued': index_mod.format_date(issued),
            'expires': index_mod.format_date(issued + 30 * DAY), 'apps': apps}


def build(testing, stable, ages, **kw):
    kw.setdefault('min_days', 3)
    return promote.stable_payload(testing, stable, ages, now=NOW, **kw)


class AppRule(unittest.TestCase):
    def test_old_enough_versions_move_up(self):
        testing = payload({'spark-calc': entry('spark-calc', '1.2.0')})
        stable = payload({'spark-calc': entry('spark-calc', '1.1.0')}, serial=4)
        out, _ = build(testing, stable, {'spark-calc-1.2.0': 5 * DAY})
        self.assertEqual(out['apps']['spark-calc']['version'], '1.2.0')
        self.assertEqual(out['serial'], 5)

    def test_young_version_keeps_the_stable_one(self):
        testing = payload({'spark-calc': entry('spark-calc', '1.2.0')})
        stable = payload({'spark-calc': entry('spark-calc', '1.1.0')}, serial=4,
                         issued=NOW - 10 * DAY)
        out, reason = build(testing, stable, {'spark-calc-1.2.0': 1 * DAY})
        self.assertEqual(out['apps']['spark-calc']['version'], '1.1.0',
                         "renewed dates, same entries")
        self.assertIn('renew', reason)

    def test_freeze_lets_nothing_new_in(self):
        testing = payload({'spark-calc': entry('spark-calc', '1.2.0')})
        stable = payload({'spark-calc': entry('spark-calc', '1.1.0')}, issued=NOW - 9 * DAY)
        out, _ = build(testing, stable, {'spark-calc-1.2.0': 9 * DAY}, freeze=True)
        self.assertEqual(out['apps']['spark-calc']['version'], '1.1.0')
        self.assertEqual(out['serial'], 2, "still signed again, so it doesn't expire")

    def test_new_app_waits_too(self):
        testing = payload({'spark-new': entry('spark-new', '0.1.0')})
        out, _ = build(testing, None, {'spark-new-0.1.0': 1 * DAY})
        self.assertEqual(out['apps'], {})
        self.assertEqual(out['serial'], 1)

    def test_nothing_to_do_when_recent_and_unchanged(self):
        testing = payload({'spark-calc': entry('spark-calc', '1.2.0')})
        stable = payload({'spark-calc': entry('spark-calc', '1.1.0')}, issued=NOW - 2 * DAY)
        self.assertIsNone(build(testing, stable, {'spark-calc-1.2.0': 1 * DAY})[0])

    def test_renewed_before_the_30_day_expiry(self):
        stable = payload({}, issued=NOW - 8 * DAY)
        out, _ = build(payload({}), stable, {})
        self.assertEqual(out['issued'], index_mod.format_date(NOW))
        self.assertEqual(out['expires'], index_mod.format_date(NOW + 30 * DAY))

    def test_never_lowers_a_version(self):
        testing = payload({'spark-calc': entry('spark-calc', '1.0.0')})
        stable = payload({'spark-calc': entry('spark-calc', '1.1.0')}, issued=NOW - 9 * DAY)
        out, _ = build(testing, stable, {'spark-calc-1.0.0': 9 * DAY})
        self.assertEqual(out['apps']['spark-calc']['version'], '1.1.0')

    def test_payload_passes_the_clients_checks(self):
        testing = payload({'spark-calc': entry('spark-calc', '1.2.0')})
        out, _ = build(testing, None, {'spark-calc-1.2.0': 9 * DAY})
        self.assertEqual(index_mod.parse_payload(out).serial, 1)

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            def write(name, obj):
                path = os.path.join(tmp, name)
                with open(path, 'w') as f:
                    json.dump(obj, f)
                return path
            testing = write('t.json', {'payload': json.dumps(
                payload({'spark-calc': entry('spark-calc', '1.2.0')}))})
            ages = write('ages.json', {'spark-calc-1.2.0': 9 * DAY})
            out = os.path.join(tmp, 'out.json')
            self.assertEqual(promote.main(['apps', '--testing', testing, '--ages', ages,
                                           '--min-days', '3', '--out', out, '--now', str(NOW)]), 0)
            with open(out) as f:
                self.assertEqual(json.load(f)['apps']['spark-calc']['version'], '1.2.0')
            builds = write('builds.json', [run('a' * 40, True, 100)])
            boots = write('boots.json', [tested(D1)])
            images = write('images.json', {'aaaaaaa': {'tag': 'aaaaaaa-45', 'digest': D1,
                                                       'created': 120}})
            with contextlib.redirect_stdout(io.StringIO()) as printed:
                self.assertEqual(promote.main(['candidates', '--builds', builds, '--boots', boots,
                                               '--images', images]), 0)
            self.assertEqual([c['digest'] for c in json.loads(printed.getvalue())
                              if c['build_ok'] and c['boot_ok']], [D1])
            cands = write('c.json', [cand(D1, 5)])
            self.assertEqual(promote.main(['image', '--candidates', cands, '--min-days', '3',
                                           '--now', str(NOW)]), 0)


if __name__ == '__main__':
    unittest.main()
