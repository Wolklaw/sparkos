"""Start the previous version of the system once, without changing the default.

SparkOS keeps the version before the running one as a second boot entry (ostree's rollback
deployment). This finds that entry and tells the boot loader to use it for the next boot only:
`grub2-reboot ID` (GRUB) or `bootctl set-oneshot ID.conf` (systemd-boot). The default entry is
not touched, so booting again afterwards returns to the current version.

The root helper (spark-boot-previous) takes no arguments from the sign-in screen: the one thing
the greetd account can start is a unit that runs it with none. Everything it uses it finds itself.
No GTK.
"""

import os
import re
import shutil
import subprocess
import sys

from . import guard

ENTRIES = '/boot/loader/entries'
ACTIONS = ('set', 'reboot', 'status')


class BootError(Exception):
    """Something the person can read: no previous version, no boot loader found."""


def parse_entry(path):
    """{'id', 'version', 'ostree', 'title'} from a BLS file, or None when it is not a usable one."""
    name = os.path.basename(path)
    if not name.endswith('.conf'):
        return None
    try:
        with open(path, errors='replace') as handle:
            text = handle.read()
    except OSError:
        return None
    fields = {}
    for line in text.splitlines():
        key, _, value = line.strip().partition(' ')
        if key and key not in fields:
            fields[key] = value.strip()
    deployment = guard.deployment_id(fields.get('options', ''))
    if not deployment:
        return None
    version = fields.get('version', '')
    match = re.match(r'\d+', version)
    return {'id': name[:-len('.conf')], 'version': int(match.group(0)) if match else -1,
            'ostree': deployment, 'title': fields.get('title', name)}


def list_entries(entries_dir=ENTRIES):
    """The ostree boot entries, newest first (GRUB's order)."""
    try:
        names = sorted(os.listdir(entries_dir))
    except OSError as err:
        raise BootError(f'cannot read {entries_dir}: {err.strerror or err}')
    found = [e for e in (parse_entry(os.path.join(entries_dir, n)) for n in names) if e]
    return sorted(found, key=lambda e: (-e['version'], e['id']))


def previous_entry(entries, booted):
    """The entry after the running one, or raise BootError. BOOTED is guard.deployment_id()."""
    if not booted:
        raise BootError("this system was not started from an image, so there is no previous version")
    for index, entry in enumerate(entries):
        if entry['ostree'] == booted:
            if index + 1 >= len(entries):
                raise BootError('there is no previous version on this PC yet (it keeps the one before an update)')
            return entries[index + 1]
    raise BootError('the running version is not in the boot menu, so the previous one cannot be found')


def valid_id(entry_id):
    """An entry id is a file name: no slashes, no spaces, no leading dash."""
    return bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]*', entry_id or ''))


def loader_command(entry_id, which=shutil.which):
    """The command that sets the one-shot entry."""
    if not valid_id(entry_id):
        raise BootError(f'not a boot entry name: {entry_id!r}')
    for tool in ('grub2-reboot', 'grub-reboot'):
        path = which(tool)
        if path:
            return [path, entry_id]
    path = which('bootctl')
    if path:
        return [path, 'set-oneshot', entry_id + '.conf']
    raise BootError('no boot loader tool found (grub2-reboot or bootctl)')


def set_previous(entries_dir=ENTRIES, cmdline=None, run=subprocess.run, which=shutil.which):
    """Set the one-shot entry. Returns the entry. Raises BootError."""
    entry = previous_entry(list_entries(entries_dir), guard.deployment_id(cmdline))
    command = loader_command(entry['id'], which)
    try:
        result = run(command, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as err:
        raise BootError(f'{command[0]} did not run: {err}')
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or '').strip().splitlines()
        raise BootError(f'{os.path.basename(command[0])} failed' + (f': {detail[-1]}' if detail else ''))
    return entry


def parse_args(argv):
    """The helper's arguments: none (set, then reboot) or one of ACTIONS. Anything else is refused,
    so a caller cannot slip in an entry name or a flag."""
    if not argv:
        return 'reboot'
    if len(argv) == 1 and argv[0] in ACTIONS:
        return argv[0]
    raise BootError('usage: spark-boot-previous [set|reboot|status]')


def main(argv=None, entries_dir=None, cmdline=None, run=subprocess.run, which=shutil.which,
         out=sys.stdout, err=sys.stderr):
    entries_dir = entries_dir or os.environ.get('SPARK_BOOT_ENTRIES') or ENTRIES
    try:
        action = parse_args(list(sys.argv[1:] if argv is None else argv))
        if action == 'status':
            entry = previous_entry(list_entries(entries_dir), guard.deployment_id(cmdline))
            print(f"previous version: {entry['title']} ({entry['id']})", file=out)
            return 0
        entry = set_previous(entries_dir, cmdline, run, which)
        print(f"next boot only: {entry['title']} ({entry['id']}); the default is unchanged", file=out)
        if action == 'reboot':
            run(['systemctl', 'reboot'], check=False)
        return 0
    except BootError as problem:
        print(f'spark-boot-previous: {problem}', file=err)
        return 1


if __name__ == '__main__':
    sys.exit(main())
