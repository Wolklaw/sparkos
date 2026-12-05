"""Start the previous version once: reading the boot entries, picking the one before the running
version, the boot loader command, and the helper's argument checking. Pure Python, no root: the
boot entries are fake files and the commands are fakes."""

import io
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))

from sparksession import bootprev  # noqa: E402

SYSTEM = os.path.join(HERE, '..', 'system')
CUR = 'ostree=/ostree/boot.1/default/ccc333/0'
OLD = 'ostree=/ostree/boot.0/default/bbb222/0'
OLDER = 'ostree=/ostree/boot.1/default/aaa111/0'


def entry_text(version, options, title='SparkOS'):
    return (f'title {title} ({version})\nversion {version}\nlinux /vmlinuz\ninitrd /initramfs\n'
            f'options root=UUID=1 rw {options}\n')


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.entries = os.path.join(self.tmp, 'entries')
        os.makedirs(self.entries)
        self.add('ostree-3-sparkos', 3, CUR)
        self.add('ostree-2-sparkos', 2, OLD)
        self.add('ostree-1-sparkos', 1, OLDER)
        self.calls = []

    def add(self, name, version, options):
        with open(os.path.join(self.entries, name + '.conf'), 'w') as handle:
            handle.write(entry_text(version, options))

    def run_fake(self, command, **kwargs):
        self.calls.append(list(command))
        return subprocess.CompletedProcess(command, 0, '', '')

    @staticmethod
    def which(known):
        return lambda tool: f'/usr/sbin/{tool}' if tool in known else None

    def helper(self, argv, cmdline='ro ' + CUR, known=('grub2-reboot',), run=None):
        out, err = io.StringIO(), io.StringIO()
        code = bootprev.main(argv, entries_dir=self.entries, cmdline=cmdline,
                             run=run or self.run_fake, which=self.which(known), out=out, err=err)
        return code, out.getvalue(), err.getvalue()


class EntryTests(Fixture):
    def test_entries_come_newest_first(self):
        ids = [e['id'] for e in bootprev.list_entries(self.entries)]
        self.assertEqual(ids, ['ostree-3-sparkos', 'ostree-2-sparkos', 'ostree-1-sparkos'])

    def test_the_numbers_sort_as_numbers(self):
        self.add('ostree-10-sparkos', 10, 'ostree=/ostree/boot.0/default/ddd444/0')
        self.assertEqual(bootprev.list_entries(self.entries)[0]['id'], 'ostree-10-sparkos')

    def test_files_that_are_not_ostree_entries_are_skipped(self):
        with open(os.path.join(self.entries, 'windows.conf'), 'w') as handle:
            handle.write('title Windows\nversion 9\noptions quiet\n')
        with open(os.path.join(self.entries, 'notes.txt'), 'w') as handle:
            handle.write('hello')
        self.assertEqual(len(bootprev.list_entries(self.entries)), 3)

    def test_a_missing_folder_is_a_readable_error(self):
        with self.assertRaises(bootprev.BootError):
            bootprev.list_entries(os.path.join(self.tmp, 'nope'))

    def test_previous_is_the_entry_after_the_running_one(self):
        entries = bootprev.list_entries(self.entries)
        self.assertEqual(bootprev.previous_entry(entries, 'default/ccc333/0')['id'], 'ostree-2-sparkos')
        self.assertEqual(bootprev.previous_entry(entries, 'default/bbb222/0')['id'], 'ostree-1-sparkos')

    def test_the_oldest_has_no_previous(self):
        with self.assertRaises(bootprev.BootError) as caught:
            bootprev.previous_entry(bootprev.list_entries(self.entries), 'default/aaa111/0')
        self.assertIn('no previous version', str(caught.exception))

    def test_a_version_that_is_not_in_the_menu_is_refused(self):
        with self.assertRaises(bootprev.BootError):
            bootprev.previous_entry(bootprev.list_entries(self.entries), 'default/zzz/0')

    def test_not_an_image_is_refused(self):
        with self.assertRaises(bootprev.BootError):
            bootprev.previous_entry(bootprev.list_entries(self.entries), '')


class LoaderTests(unittest.TestCase):
    which = staticmethod(Fixture.which)

    def test_grub2_first_then_grub_then_bootctl(self):
        self.assertEqual(bootprev.loader_command('e1', self.which(('grub2-reboot', 'bootctl'))),
                         ['/usr/sbin/grub2-reboot', 'e1'])
        self.assertEqual(bootprev.loader_command('e1', self.which(('grub-reboot',))),
                         ['/usr/sbin/grub-reboot', 'e1'])
        self.assertEqual(bootprev.loader_command('e1', self.which(('bootctl',))),
                         ['/usr/sbin/bootctl', 'set-oneshot', 'e1.conf'])

    def test_no_tool_is_a_readable_error(self):
        with self.assertRaises(bootprev.BootError):
            bootprev.loader_command('e1', self.which(()))

    def test_bad_entry_names_are_refused(self):
        for bad in ('', '-x', '--default', 'a b', 'a/b', '../x', 'a;b', 'a\nb', None):
            self.assertFalse(bootprev.valid_id(bad), repr(bad))
            with self.assertRaises(bootprev.BootError):
                bootprev.loader_command(bad, self.which(('grub2-reboot',)))
        for good in ('ostree-3-sparkos', 'ostree-1-fedora-4.2+x'):
            self.assertTrue(bootprev.valid_id(good), good)


class HelperTests(Fixture):
    def test_set_runs_the_loader_command_once_and_does_not_reboot(self):
        code, out, _ = self.helper(['set'])
        self.assertEqual(code, 0)
        self.assertEqual(self.calls, [['/usr/sbin/grub2-reboot', 'ostree-2-sparkos']])
        self.assertIn('default is unchanged', out)

    def test_no_argument_sets_then_restarts(self):
        code, _, _ = self.helper([])
        self.assertEqual(code, 0)
        self.assertEqual(self.calls[0], ['/usr/sbin/grub2-reboot', 'ostree-2-sparkos'])
        self.assertEqual(self.calls[1], ['systemctl', 'reboot'])
        self.assertEqual(len(self.calls), 2)

    def test_a_failed_set_does_not_restart(self):
        def failing(command, **kwargs):
            self.calls.append(list(command))
            return subprocess.CompletedProcess(command, 1, '', 'grub2-reboot: no grubenv\n')
        code, _, err = self.helper([], run=failing)
        self.assertEqual(code, 1)
        self.assertEqual(len(self.calls), 1)
        self.assertIn('no grubenv', err)

    def test_a_tool_that_will_not_run_does_not_restart(self):
        def missing(command, **kwargs):
            self.calls.append(list(command))
            raise FileNotFoundError('gone')
        code, _, err = self.helper([], run=missing)
        self.assertEqual(code, 1)
        self.assertEqual(len(self.calls), 1)
        self.assertIn('did not run', err)

    def test_status_changes_nothing(self):
        code, out, _ = self.helper(['status'])
        self.assertEqual(code, 0)
        self.assertIn('ostree-2-sparkos', out)
        self.assertEqual(self.calls, [])

    def test_no_previous_version_says_so_and_changes_nothing(self):
        code, _, err = self.helper([], cmdline='ro ' + OLDER)
        self.assertEqual(code, 1)
        self.assertEqual(self.calls, [])
        self.assertIn('no previous version', err)

    def test_every_extra_or_unknown_argument_is_refused(self):
        for argv in (['ostree-1-sparkos'], ['set', 'ostree-1-sparkos'], ['--default'], ['reboot', 'x'],
                     ['-h'], [''], ['SET'], ['status', 'set'], ['../../etc/passwd']):
            code, _, err = self.helper(argv)
            self.assertEqual(code, 1, argv)
            self.assertIn('usage', err, argv)
            self.assertEqual(self.calls, [], argv)

    def test_parse_args(self):
        self.assertEqual(bootprev.parse_args([]), 'reboot')
        for action in ('set', 'reboot', 'status'):
            self.assertEqual(bootprev.parse_args([action]), action)


class ShippedFilesTests(unittest.TestCase):
    def read(self, *parts):
        with open(os.path.join(SYSTEM, *parts)) as handle:
            return handle.read()

    def test_helpers_are_executable(self):
        for name in ('spark-boot-previous', 'spark-session-guard', 'spark-text-signin'):
            mode = os.stat(os.path.join(SYSTEM, 'usr/libexec', name)).st_mode
            self.assertTrue(mode & stat.S_IXUSR, name)

    def test_the_unit_takes_no_arguments_from_anyone(self):
        unit = self.read('usr/lib/systemd/system/spark-boot-previous.service')
        self.assertIn('Type=oneshot', unit)
        self.assertIn('ExecStart=/usr/libexec/spark-boot-previous reboot', unit)
        self.assertNotIn('%', unit)      # no specifiers or instance names reach the command

    def test_polkit_lets_greetd_start_only_that_unit(self):
        rule = self.read('usr/share/polkit-1/rules.d/50-spark-greeter.rules')
        self.assertIn('org.freedesktop.systemd1.manage-units', rule)
        self.assertIn('spark-boot-previous.service', rule)
        self.assertIn('"start"', rule)
        self.assertIn('subject.user !== "greetd"', rule)
        # the unit rule is not an open manage-units grant
        allowed = rule.split('var allowed = [')[1].split('];')[0]
        self.assertNotIn('manage-units', allowed)
        self.assertEqual(rule.count('systemd1.manage-units'), 1)

    def test_the_text_sign_in_note_is_valid_shell(self):
        path = os.path.join(SYSTEM, 'usr/libexec/spark-text-signin')
        done = subprocess.run(['sh', '-n', path], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(path) as handle:
            text = handle.read()
        self.assertIn('spark previous', text)
        self.assertIn('Ctrl+Alt+F3', text)


if __name__ == '__main__':
    unittest.main()
