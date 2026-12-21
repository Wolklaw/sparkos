"""Start-of-installer checks: UEFI, memory and BitLocker. Pure apart from reading the paths given.

The paths are arguments so tests can point them at fixtures. The thresholds match the old
on_gui_login.sh and the %pre BitLocker warning this replaces.
"""

import json
import os
import re

MEMORY_MIN_KB = 5000000  # 8 GB as the kernel counts it, as on_gui_login.sh


def uefi(sysfs="/sys/firmware/efi"):
    return os.path.isdir(sysfs)


def memory_ok(meminfo="/proc/meminfo"):
    """True when there is enough memory. No figure at all is not a reason to stop the install."""
    try:
        with open(meminfo, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return True
    match = re.search(r"^MemTotal:\s+(\d+)\s+kB", text, re.MULTILINE)
    if not match:
        return True
    return int(match.group(1)) >= MEMORY_MIN_KB


def bitlocker_parts(lsblk_json):
    """Names of every BitLocker device in `lsblk --json -o NAME,FSTYPE` output, nested ones included.

    Bad JSON raises ValueError: a failed scan must not read as "no BitLocker".
    """
    data = json.loads(lsblk_json)
    found = []

    def walk(nodes):
        for node in nodes or []:
            if node.get("fstype") == "BitLocker":
                found.append(node.get("name", ""))
            walk(node.get("children"))

    walk(data.get("blockdevices"))
    return found
