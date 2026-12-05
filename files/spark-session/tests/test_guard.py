"""The way back when Spark does not start: counting failed starts, the up markers, the boot health
check greenboot runs, and spark-wl-session's end hook. Pure Python and shell, no display, no
GTK; safe on a desktop."""

import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))

from sparksession import guard  # noqa: E402

ME = os.getuid()
OTHER = ME + 1
DEP = 'default/aaa111/0'
NEW = 'default/bbb222/0'
SESSION_SCRIPT = os.path.join(HERE, '..', '..', 'system', 'usr', 'bin', 'spark-wl-session')
CHECK = os.path.join(HERE, '..', 'system', 'usr', 'lib', 'greenboot', 'check', 'required.d',
                     '20_spark_signin.sh')


class Dirs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.state = os.path.join(self.tmp, 'state')
        os.makedirs(self.state)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)


class DeploymentTests(unittest.TestCase):
    def test_reads_the_ostree_argument(self):
        line = 'BOOT_IMAGE=(hd0,gpt2)/vmlinuz root=UUID=1 ostree=/ostree/boot.1/default/aaa111/0 rw'
        self.assertEqual(guard.deployment_id(line), DEP)

    def test_boot_0_and_dotted_forms(self):
        self.assertEqual(guard.deployment_id('ostree=/ostree/boot.0/default/aaa111/0'), DEP)
        self.assertEqual(guard.deployment_id('x ostree=/ostree/boot.0.1/default/aaa111/0 y'), DEP)

    def test_none_when_not_an_image(self):
        self.assertEqual(guard.deployment_id('root=/dev/sda2 rw quiet'), '')
        self.assertEqual(guard.deployment_id(''), '')


class CountingTests(Dirs):
    def end(self, status, seconds, deployment=DEP, uid=ME, log=''):
        return guard.record_end(uid, status, seconds, self.state, deployment, log_tail=log)

    def test_normal_ends_are_not_abnormal(self):
        for status in (0, 129, 130, 143):
            self.assertFalse(guard.is_abnormal(status), status)
        for status in (1, 2, 127, 134, 137, 139):
            self.assertTrue(guard.is_abnormal(status), status)

    def test_a_quick_crash_counts_and_two_in_a_row_trip(self):
        self.assertEqual(self.end(139, 3), 1)
        self.assertEqual(guard.tripped(self.state, DEP), [])
        self.assertEqual(self.end(1, 8), 2)
        self.assertEqual(guard.tripped(self.state, DEP), [(ME, 2)])

    def test_a_logout_resets_the_count(self):
        self.end(139, 3)
        self.assertEqual(self.end(0, 5), 0)          # a quick but normal end (logout)
        self.assertEqual(guard.read_count(ME, self.state, DEP), 0)
        self.assertEqual(self.end(139, 3), 1)

    def test_a_session_that_lived_resets_the_count_even_if_it_crashed(self):
        self.end(139, 3)
        self.assertEqual(self.end(139, guard.SHORT + 1), 0)
        self.assertEqual(guard.tripped(self.state, DEP), [])

    def test_the_limit_is_the_short_window(self):
        self.assertEqual(self.end(1, guard.SHORT - 0.1), 1)
        self.assertEqual(self.end(1, guard.SHORT), 0)

    def test_signals_from_greetd_are_a_logout_not_a_failure(self):
        self.assertEqual(self.end(143, 1), 0)
        self.assertEqual(self.end(129, 1), 0)

    def test_a_count_from_another_version_is_not_held_against_this_one(self):
        self.end(139, 3, deployment=DEP)
        self.end(139, 3, deployment=DEP)
        self.assertEqual(guard.tripped(self.state, NEW), [])
        self.assertEqual(self.end(139, 3, deployment=NEW), 1)    # starts again at 1

    def test_counts_are_per_user(self):
        self.end(1, 2)
        self.end(1, 2)
        # a file for another uid, written by this one, is not believed
        with open(os.path.join(self.state, f'{OTHER}.json'), 'w') as handle:
            json.dump({'fails': 9, 'deployment': DEP}, handle)
        self.assertEqual(guard.read_count(OTHER, self.state, DEP), 0)
        self.assertEqual(guard.tripped(self.state, DEP), [(ME, 2)])

    def test_garbage_is_zero(self):
        path = os.path.join(self.state, f'{ME}.json')
        for text in ('', 'not json', '[]', '{"fails": "x"}', '{"fails": -4, "deployment": "%s"}' % DEP):
            with open(path, 'w') as handle:
                handle.write(text)
            self.assertEqual(guard.read_count(ME, self.state, DEP), 0, text)

    def test_junk_names_in_the_folder_are_ignored(self):
        for name in ('x.json', '1.json.tmp', '..json', 'notes'):
            with open(os.path.join(self.state, name), 'w') as handle:
                handle.write('{"fails": 5}')
        self.assertEqual(guard.tripped(self.state, DEP), [])

    def test_bad_arguments_do_not_raise(self):
        self.assertEqual(guard.record_end(ME, 'x', 'y', self.state, DEP), 0)
        self.assertEqual(guard.record_end(ME, None, None, self.state, DEP), 0)

    def test_missing_state_folder_is_made_and_a_read_only_one_is_survived(self):
        folder = os.path.join(self.tmp, 'new', 'state')
        self.assertEqual(guard.record_end(ME, 1, 1, folder, DEP), 1)
        locked = os.path.join(self.tmp, 'locked')
        os.makedirs(locked)
        os.chmod(locked, 0o500)
        self.addCleanup(os.chmod, locked, 0o700)
        guard.record_end(ME, 1, 1, locked, DEP)                  # must not raise

    def test_the_log_tail_is_kept_and_cleared_with_the_count(self):
        self.end(1, 2, log='line one\nline two\n')
        self.assertEqual(guard.read_log(ME, self.state), 'line one\nline two\n')
        self.end(0, 200)
        self.assertEqual(guard.read_log(ME, self.state), '')

    def test_read_log_returns_only_the_last_lines(self):
        self.end(1, 2, log=''.join(f'l{i}\n' for i in range(100)))
        text = guard.read_log(ME, self.state, lines=3)
        self.assertEqual(text, 'l97\nl98\nl99\n')

    def test_tripped_orders_worst_first(self):
        for uid, times in ((ME, 2), (ME + 5, 3)):
            for _ in range(times):
                # write as this user but name the file for uid: only ME is believed
                guard.record_end(uid, 1, 1, self.state, DEP)
        self.assertEqual(guard.tripped(self.state, DEP), [(ME, 2)])

    def test_the_count_survives_a_new_process(self):
        env = dict(os.environ, SPARK_GUARD_STATE_DIR=self.state, PYTHONPATH=os.path.join(HERE, '..'))
        for _ in range(2):
            done = subprocess.run([sys.executable, '-m', 'sparksession.guard', 'end', '139', '2'],
                                  env=env, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
        # the child reads the same /proc/cmdline as we do
        self.assertEqual(guard.tripped(self.state, guard.deployment_id()), [(ME, 2)])


class MarkerTests(Dirs):
    def test_mark_writes_the_file(self):
        run = os.path.join(self.tmp, 'run')
        self.assertTrue(guard.mark(guard.GREETER_UP, run))
        self.assertTrue(os.path.exists(os.path.join(run, 'greeter-up')))

    def test_mark_in_an_unwritable_place_says_no(self):
        self.assertFalse(guard.mark('x', '/proc/nope'))

    def test_session_up_goes_to_the_runtime_folder(self):
        runtime = os.path.join(self.tmp, 'user')
        os.makedirs(runtime)
        self.assertTrue(guard.mark_session_up(runtime))
        self.assertTrue(os.path.exists(os.path.join(runtime, guard.SESSION_UP)))

    def test_only_known_names_may_be_marked_from_the_command_line(self):
        env = dict(os.environ, SPARK_GUARD_RUN_DIR=os.path.join(self.tmp, 'run'))
        self.assertEqual(guard.main(['mark', '../evil']), 2)
        self.assertEqual(guard.main(['mark']), 2)
        self.assertEqual(guard.main([]), 2)
        old = os.environ.get('SPARK_GUARD_RUN_DIR')
        os.environ.update(env)
        try:
            self.assertEqual(guard.main(['mark', 'greeter-up']), 0)
        finally:
            if old is None:
                os.environ.pop('SPARK_GUARD_RUN_DIR', None)
            else:
                os.environ['SPARK_GUARD_RUN_DIR'] = old
        self.assertTrue(os.path.exists(os.path.join(self.tmp, 'run', 'greeter-up')))


class HealthTests(Dirs):
    def setUp(self):
        super().setUp()
        self.root = os.path.join(self.tmp, 'root')
        self.run = os.path.join(self.tmp, 'run')
        self.users = os.path.join(self.tmp, 'users')
        for path in (self.run, self.users, os.path.join(self.root, 'etc/systemd/system'),
                     os.path.join(self.root, 'etc/greetd')):
            os.makedirs(path)
        os.symlink('/usr/lib/systemd/system/greetd.service',
                   os.path.join(self.root, 'etc/systemd/system/display-manager.service'))

    def look(self, deployment=DEP):
        return guard.health(self.root, self.run, self.users, deployment)

    def flag(self, text):
        with open(os.path.join(self.root, 'etc/greetd/spark-fallback'), 'w') as handle:
            handle.write(text + '\n')

    def test_waits_until_the_sign_in_screen_is_up(self):
        self.assertEqual(self.look()[0], 'wait')
        guard.mark(guard.GREETER_UP, self.run)
        self.assertEqual(self.look()[0], 'ok')

    def test_a_running_session_counts(self):
        os.makedirs(os.path.join(self.users, str(ME)))
        guard.mark(guard.SESSION_UP, os.path.join(self.users, str(ME)))
        self.assertEqual(self.look()[0], 'ok')

    def test_a_session_marker_in_someone_elses_folder_does_not(self):
        os.makedirs(os.path.join(self.users, str(OTHER)))
        guard.mark(guard.SESSION_UP, os.path.join(self.users, str(OTHER)))
        self.assertEqual(self.look()[0], 'wait')

    def test_the_text_sign_in_chosen_by_hand_is_good(self):
        guard.mark(guard.TEXT_UP, self.run)
        self.assertEqual(self.look()[0], 'ok')

    def test_a_fallback_on_this_version_is_bad_even_with_the_text_sign_in_up(self):
        self.flag(DEP)
        guard.mark(guard.TEXT_UP, self.run)
        state, why = self.look()
        self.assertEqual(state, 'fail')
        self.assertIn('fell back', why)

    def test_a_fallback_flag_from_another_version_is_ignored(self):
        self.flag(NEW)
        guard.mark(guard.GREETER_UP, self.run)
        self.assertEqual(self.look()[0], 'ok')

    def test_an_unknown_version_with_a_flag_is_bad(self):
        self.flag('')
        guard.mark(guard.GREETER_UP, self.run)
        self.assertEqual(self.look('')[0], 'fail')

    def test_nothing_to_check_when_greetd_is_not_the_sign_in(self):
        os.unlink(os.path.join(self.root, 'etc/systemd/system/display-manager.service'))
        self.assertEqual(self.look()[0], 'ok')
        os.symlink('/usr/lib/systemd/system/sddm.service',
                   os.path.join(self.root, 'etc/systemd/system/display-manager.service'))
        self.assertEqual(self.look()[0], 'ok')


class WaitTests(unittest.TestCase):
    """wait_healthy with a fake clock: it must not really wait."""

    def run_wait(self, answers, timeout=90):
        clock = {'now': 0.0}
        slept = []
        calls = iter(answers)

        def check():
            try:
                return next(calls)
            except StopIteration:
                return ('wait', 'still waiting')

        def sleep(seconds):
            slept.append(seconds)
            clock['now'] += seconds

        out = io.StringIO()
        code = guard.wait_healthy(timeout, 0.5, check, sleep, lambda: clock['now'], out)
        return code, slept, out.getvalue()

    def test_good_boot_returns_at_once(self):
        code, slept, out = self.run_wait([('ok', 'the sign-in screen is up')])
        self.assertEqual((code, slept), (0, []))
        self.assertIn('good', out)

    def test_waits_then_passes(self):
        code, slept, _ = self.run_wait([('wait', 'x')] * 3 + [('ok', 'up')])
        self.assertEqual(code, 0)
        self.assertEqual(len(slept), 3)

    def test_fail_returns_at_once(self):
        code, slept, out = self.run_wait([('fail', 'fell back')])
        self.assertEqual((code, slept), (1, []))
        self.assertIn('fell back', out)

    def test_times_out_as_a_bad_boot(self):
        code, slept, out = self.run_wait([], timeout=10)
        self.assertEqual(code, 1)
        self.assertEqual(sum(slept), 10)
        self.assertIn('after 10 s', out)


class GreenbootCheckTests(Dirs):
    def test_check_is_executable_and_calls_health(self):
        self.assertTrue(os.stat(CHECK).st_mode & stat.S_IXUSR)
        with open(CHECK) as handle:
            text = handle.read()
        self.assertTrue(text.startswith('#!/bin/sh'))
        self.assertIn('/usr/libexec/spark-session-guard health', text)


FAKE_COMPOSITOR = '''#!/bin/bash
# stands in for spark-compositor: exits with $FAKE_STATUS after $FAKE_SECONDS
sleep "${FAKE_SECONDS:-0}"
exit "${FAKE_STATUS:-0}"
'''
FAKE_GUARD = '''#!/bin/bash
echo "$*" >> "$FAKE_GUARD_LOG"
'''


class SessionScriptTests(Dirs):
    """spark-wl-session with a fake compositor and a fake guard (HOME is a temp folder, so the
    dev-bin override picks the fake compositor)."""

    def setUp(self):
        super().setUp()
        self.home = os.path.join(self.tmp, 'home')
        bin_dir = os.path.join(self.home, '.local/share/spark-dev/bin')
        os.makedirs(bin_dir)
        self.put(os.path.join(bin_dir, 'spark-compositor'), FAKE_COMPOSITOR)
        self.put(os.path.join(bin_dir, 'spark-wl-startup'), '#!/bin/sh\n')
        self.guard_path = self.put(os.path.join(self.tmp, 'fake-guard'), FAKE_GUARD)
        self.log = os.path.join(self.tmp, 'guard.log')
        self.env = dict(os.environ, HOME=self.home, XDG_STATE_HOME=os.path.join(self.home, 'state'),
                        SPARK_SESSION_GUARD=self.guard_path, FAKE_GUARD_LOG=self.log,
                        SPARK_SESSION_UP_AFTER='1')
        self.env.pop('XDG_RUNTIME_DIR', None)

    @staticmethod
    def put(path, text):
        with open(path, 'w') as handle:
            handle.write(text)
        os.chmod(path, 0o755)
        return path

    def session(self, **extra):
        env = dict(self.env, **extra)
        return subprocess.run(['bash', SESSION_SCRIPT], env=env, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=60)

    def guard_calls(self):
        try:
            with open(self.log) as handle:
                return handle.read().splitlines()
        except OSError:
            return []

    def test_a_crash_is_reported_with_its_status_and_the_log(self):
        done = self.session(FAKE_STATUS='139')
        self.assertEqual(done.returncode, 139)
        calls = [c for c in self.guard_calls() if c.startswith('end')]
        self.assertEqual(len(calls), 1, self.guard_calls())
        parts = calls[0].split()
        self.assertEqual(parts[:2], ['end', '139'])
        self.assertLess(int(parts[2]), 5)
        self.assertTrue(parts[3].endswith('.log'))
        self.assertTrue(os.path.exists(parts[3]))

    def test_a_clean_exit_is_reported_as_zero(self):
        done = self.session(FAKE_STATUS='0')
        self.assertEqual(done.returncode, 0)
        self.assertEqual([c.split()[:2] for c in self.guard_calls() if c.startswith('end')],
                         [['end', '0']])

    def test_the_up_marker_comes_after_the_delay_only_if_still_running(self):
        self.session(FAKE_STATUS='0', FAKE_SECONDS='3')
        self.assertIn('up', self.guard_calls())
        os.unlink(self.log)
        self.session(FAKE_STATUS='1', FAKE_SECONDS='0')
        self.assertNotIn('up', self.guard_calls())

    def test_without_a_guard_the_session_still_runs(self):
        done = self.session(FAKE_STATUS='7', SPARK_SESSION_GUARD=os.path.join(self.tmp, 'missing'))
        self.assertEqual(done.returncode, 7)
        self.assertEqual(self.guard_calls(), [])

    def test_a_failing_guard_does_not_change_the_exit_status(self):
        failing = self.put(os.path.join(self.tmp, 'bad-guard'), '#!/bin/sh\nexit 9\n')
        done = self.session(FAKE_STATUS='3', SPARK_SESSION_GUARD=failing)
        self.assertEqual(done.returncode, 3)


if __name__ == '__main__':
    unittest.main()
