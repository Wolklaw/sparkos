"""Pure storage model for the Spark Install disk page: no D-Bus, no GTK, no I/O.

Data in (the backend's device, format and size answers, shaped as the Anaconda calls return them),
decisions out: which disks may be offered, what each partition can do and why not, the plan the
user picked, the sentences for the review page (destructive first), and whether a plan still
matches the disks it was made for.

Sizes are bytes. Decimal units (1 GB = 10**9 bytes), shown through `lang.local_units`.
"""

import hashlib
from dataclasses import dataclass, field

import lang

GB = 1000 ** 3
MB = 1000 ** 2

SCENARIOS = ("whole", "free", "make-room")
# Anaconda's InitializationMode: CLEAR_PARTITIONS_ALL is 1, CLEAR_PARTITIONS_NONE is 0.
MODE_WHOLE = 1
MODE_KEEP = 0
LOCKED_FORMATS = ("crypto_LUKS",)

TEXT = {
    "en": {
        "erase": "Erases everything on {disk} ({size})",
        "install_whole": "Installs SparkOS on {disk}",
        "install_free": "Installs SparkOS in the free space on {disk}",
        "shrink": "Shrinks {part} on {disk} from {old} to {new}",
        "delete": "Deletes {part} on {disk} ({size})",
        "encrypt": "Encrypts SparkOS with your passphrase. A lost passphrase means lost data.",
        "too_little": "Not enough space for SparkOS. It needs {required}; this choice leaves {free}.",
        "cant_shrink": "Windows says this partition can't shrink further.",
        "bitlocker": "BitLocker is on this partition. Turn off BitLocker in Windows first.",
        "locked": "This partition is encrypted and locked. Unlock it first.",
        "in_use": "The installer is on this partition.",
    },
    "fr": {
        "erase": "Efface tout sur {disk} ({size})",
        "install_whole": "Installe SparkOS sur {disk}",
        "install_free": "Installe SparkOS dans l'espace libre sur {disk}",
        "shrink": "Réduit {part} sur {disk} de {old} à {new}",
        "delete": "Supprime {part} sur {disk} ({size})",
        "encrypt": "Chiffre SparkOS avec votre phrase secrète. Une phrase perdue signifie des données perdues.",
        "too_little": "Pas assez de place pour SparkOS. Il faut {required} ; ce choix en laisse {free}.",
        "cant_shrink": "Windows indique que cette partition ne peut pas être réduite davantage.",
        "bitlocker": "BitLocker est activé sur cette partition. Désactivez BitLocker dans Windows d'abord.",
        "locked": "Cette partition est chiffrée et verrouillée. Déverrouillez-la d'abord.",
        "in_use": "L'installateur se trouve sur cette partition.",
    },
}


@dataclass(frozen=True)
class Part:
    name: str
    label: str = ""
    fstype: str = ""
    size: int = 0
    min_size: int = 0
    shrinkable: bool = False
    why_not: str = ""
    bitlocker: bool = False
    protected: bool = False


@dataclass(frozen=True)
class Disk:
    name: str
    model: str
    size: int
    partitions: list = field(default_factory=list)


@dataclass
class Plan:
    scenario: str
    disks: list = field(default_factory=list)
    shrink: dict = field(default_factory=dict)   # partition name -> new size in bytes
    delete: set = field(default_factory=set)     # partition names
    encrypt: bool = False
    fingerprint: str = ""

    def __post_init__(self):
        if self.scenario not in SCENARIOS:
            raise ValueError(f"unknown scenario {self.scenario!r}")

    def mode(self):
        """The Anaconda InitializationMode this plan needs."""
        return MODE_WHOLE if self.scenario == "whole" else MODE_KEEP

    def blocking(self, free, required, lang="en"):
        """Empty when the space left is enough; otherwise the sentence that keeps Next disabled."""
        if free >= required:
            return ""
        text = TEXT[lang]["too_little"].format(required=_size(required), free=_size(free))
        return _local(text, lang)


def _size(n):
    """Decimal bytes as a short English amount: 86 GB, 1.5 GB, 537 MB."""
    if n >= GB:
        gigabytes = n / GB
        return f"{gigabytes:.0f} GB" if gigabytes >= 10 else f"{gigabytes:.1f} GB"
    return f"{n / MB:.0f} MB"


def _local(text, language):
    return lang.local_units(text, language)


def fingerprint(disk_list):
    """A stable digest of the disks a plan was made for: names, sizes and partitions."""
    rows = [(d.name, d.size, [(p.name, p.size) for p in d.partitions])
            for d in sorted(disk_list, key=lambda d: d.name)]
    return hashlib.sha256(repr(rows).encode("utf-8")).hexdigest()


def _why_not(fstype, protected, shrinkable, bitlocker, lang):
    """Why a partition can't be shrunk or deleted, in plain words; empty when it can be shrunk."""
    texts = TEXT[lang]
    if protected:
        return texts["in_use"]
    if bitlocker:
        return texts["bitlocker"]
    if fstype in LOCKED_FORMATS:
        return texts["locked"]
    if not shrinkable:
        return texts["cant_shrink"]
    return ""


def disks_from(devices, usable, formats=None, shrinkable=None, min_sizes=None, lang="en"):
    """The disks the page may offer, with their partitions.

    devices: name -> GetDeviceData. usable: the GetUsableDisks list. Only usable, unprotected
    disks are offered, and only their unprotected partitions are listed.
    formats: name -> GetFormatData (gives the filesystem type and label).
    shrinkable: name -> IsDeviceShrinkable answer. min_sizes: name -> the smallest size it can
    shrink to. Both are optional: a partition without an answer is shown as not shrinkable.
    lang: the language of the reasons in Part.why_not.
    """
    formats = formats or {}
    shrinkable = shrinkable or {}
    min_sizes = min_sizes or {}
    usable = set(usable)
    offered = []
    for name, dev in devices.items():
        if name not in usable or not dev.get("is-disk") or dev.get("protected"):
            continue
        parts = []
        for child in dev.get("children", []):
            data = devices.get(child)
            if not data or data.get("is-disk"):
                continue
            fmt = formats.get(child, {})
            fstype = fmt.get("type", "")
            protected = bool(data.get("protected"))
            bitlocker = fstype == "BitLocker"
            can_shrink = (bool(shrinkable.get(child, False)) and not protected
                          and not bitlocker and fstype not in LOCKED_FORMATS)
            parts.append(Part(
                name=child,
                label=fmt.get("attrs", {}).get("label", ""),
                fstype=fstype,
                size=int(data.get("size", 0)),
                min_size=int(min_sizes.get(child, 0)),
                shrinkable=can_shrink,
                why_not=_why_not(fstype, protected, can_shrink, bitlocker, lang),
                bitlocker=bitlocker,
                protected=protected,
            ))
        model = dev.get("attrs", {}).get("model") or dev.get("description") or name
        offered.append(Disk(name=name, model=model, size=int(dev.get("size", 0)), partitions=parts))
    return offered


def _part_index(disks):
    return {p.name: (d, p) for d in disks for p in d.partitions}


def plan_valid(plan, disks):
    """False once the disks have changed since the plan was made, or the plan no longer fits them."""
    if not plan.disks or fingerprint(disks) != plan.fingerprint:
        return False
    by_name = {d.name: d for d in disks}
    if any(name not in by_name for name in plan.disks):
        return False
    if plan.scenario in ("whole", "free") and (plan.shrink or plan.delete):
        return False
    if set(plan.shrink) & set(plan.delete):
        return False
    parts = _part_index(disks)
    for name, new_size in plan.shrink.items():
        if name not in parts:
            return False
        owner, part = parts[name]
        if owner.name not in plan.disks or not part.shrinkable:
            return False
        if not max(part.min_size, 1) <= new_size < part.size:
            return False
    for name in plan.delete:
        if name not in parts:
            return False
        owner, part = parts[name]
        if owner.name not in plan.disks or part.protected:
            return False
    return True


def review_lines(plan, disks, lang="en"):
    """The review page's sentences as (destructive, text), destructive lines first."""
    by_name = {d.name: d for d in disks}
    parts = _part_index(disks)
    texts = TEXT[lang]
    destructive, safe = [], []
    for name in plan.disks:
        if name not in by_name:
            raise ValueError(f"unknown disk {name!r}")
    for name in plan.disks:
        disk = by_name[name]
        if plan.scenario == "whole":
            destructive.append((True, texts["erase"].format(disk=disk.model, size=_size(disk.size))))
    for name in sorted(plan.shrink):
        owner, part = parts[name]
        destructive.append((True, texts["shrink"].format(
            part=part.label or part.name, disk=owner.model,
            old=_size(part.size), new=_size(plan.shrink[name]))))
    for name in sorted(plan.delete):
        owner, part = parts[name]
        destructive.append((True, texts["delete"].format(
            part=part.label or part.name, disk=owner.model, size=_size(part.size))))
    if plan.encrypt:
        safe.append((False, texts["encrypt"]))
    for name in plan.disks:
        disk = by_name[name]
        key = "install_whole" if plan.scenario == "whole" else "install_free"
        safe.append((False, texts[key].format(disk=disk.model)))
    return [(flag, _local(text, lang)) for flag, text in destructive + safe]
