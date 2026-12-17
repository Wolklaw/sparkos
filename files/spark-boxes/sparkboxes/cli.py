"""The command line:

    spark-boxes                  open the window
    spark-boxes NAME             open that machine's screen (starts it first when it is off)
    spark-boxes --list           print the machines and their state, no window
    spark-boxes --start NAME     turn a machine on, no window
    spark-boxes --shutdown NAME  ask a machine to shut down, no window
    spark-boxes --self-test      check what Spark Boxes needs
    spark-boxes --drives         this PC's drives, and whether a machine may use them
    spark-boxes --import SOURCE  a machine from a system that already exists: one of this PC's
                                 drives (/dev/nvme0n1, used where it is) or a disk image
                                 (VHDX, VHD, VMDK, VDI, qcow2, raw: copied into libvirt's storage)
        --name NAME  --system win11|win10|linux|other  --cpus N  --memory MB
        --disk-bus nvme|sata|virtio  --this-pc / --no-this-pc (copy this PC's SMBIOS identity;
        on by default for a Windows drive of this PC)
"""

import argparse
from typing import List, Optional

from . import APP_NAME, VERSION
from .xmlgen import DISK_BUSES, PRESETS


class Options(argparse.Namespace):
    machine: Optional[str] = None
    list: bool = False
    start: Optional[str] = None
    shutdown: Optional[str] = None
    self_test: bool = False
    version: bool = False
    drives: bool = False
    import_source: Optional[str] = None
    name: str = ''
    system: str = 'win11'
    cpus: int = 0
    memory: int = 0
    disk_bus: str = ''
    this_pc: Optional[bool] = None


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog='spark-boxes', description=f"{APP_NAME}: virtual machines.",
        epilog="Set up once with: spark virt setup (then log out and in).")
    p.add_argument('machine', nargs='?', help="open this machine's screen")
    p.add_argument('--list', action='store_true', help="print the machines and exit")
    p.add_argument('--start', metavar='NAME', help="turn a machine on and exit")
    p.add_argument('--shutdown', metavar='NAME', help="ask a machine to shut down and exit")
    p.add_argument('--version', action='store_true', help="print the version and exit")
    p.add_argument('--self-test', dest='self_test', action='store_true',
                   help="check what Spark Boxes needs, without a window")
    p.add_argument('--drives', action='store_true',
                   help="list this PC's drives and whether a machine may use them")
    g = p.add_argument_group('making a machine from an existing system')
    g.add_argument('--import', dest='import_source', metavar='SOURCE',
                   help="one of this PC's drives (/dev/...) used in place, or a disk image file "
                        "copied into libvirt's storage")
    g.add_argument('--name', default='', help="the machine's name (default: Windows, or the file's)")
    g.add_argument('--system', choices=PRESETS, default='win11', help="what is on it (default win11)")
    g.add_argument('--cpus', type=int, default=0, help="default: half of this PC's, at most 8")
    g.add_argument('--memory', type=int, default=0, metavar='MB', help="default: as for a new machine")
    g.add_argument('--disk-bus', dest='disk_bus', choices=[b for b in DISK_BUSES if b], default='',
                   help="default: nvme for an NVMe drive, sata for the rest")
    g.add_argument('--this-pc', dest='this_pc', action=argparse.BooleanOptionalAction, default=None,
                   help="give the machine this PC's SMBIOS identity and UUID (default: yes for a "
                        "Windows drive of this PC, no for an image)")
    return p


def parse(argv: List[str]) -> Options:
    return parser().parse_args(argv, namespace=Options())


def version_line() -> str:
    return f"{APP_NAME} {VERSION}"
