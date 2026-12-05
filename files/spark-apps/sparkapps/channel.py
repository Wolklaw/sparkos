"""Which channel this PC follows: stable or testing.

The image channel is the tag of the image the PC runs (ghcr.io/wolklaw/sparkos:stable). The app
channel follows it: a PC on the stable image reads the stable app index, every other tag
(testing, latest, a branch build, a pinned digest) reads the testing one. /etc/sparkos/update.conf
can override that with apps_channel = stable or testing (auto, the default, follows the image).

Pure functions plus one reader of the booted image; tests give the reader a fake runner.
"""

import json
import subprocess
from typing import Callable, Optional

from . import INDEX_URLS

CHANNELS = ("stable", "testing")
DEFAULT = "testing"


def image_tag(ref: str) -> str:
    """The tag of an image reference, any transport prefix allowed:
    'ostree-image-signed:docker://ghcr.io/wolklaw/sparkos:stable' -> 'stable'.
    '' for a reference without a tag or with a digest only."""
    if not isinstance(ref, str):
        return ""
    ref = ref.strip()
    if "://" in ref:
        ref = ref.split("://", 1)[1]
    elif ref.startswith("ostree-unverified-registry:"):
        ref = ref.split(":", 1)[1]
    ref = ref.split("@", 1)[0]
    last = ref.rsplit("/", 1)[-1]
    return last.split(":", 1)[1] if ":" in last else ""


def channel_of_ref(ref: str) -> str:
    """'stable' for the stable tag; 'testing' for everything else."""
    return "stable" if image_tag(ref) == "stable" else "testing"


def resolve(setting: str, ref: str) -> str:
    """The app channel to use: the setting when it is stable or testing, else the image's."""
    setting = (setting or "").strip().lower()
    return setting if setting in CHANNELS else channel_of_ref(ref)


def index_url(channel: str) -> str:
    return INDEX_URLS.get(channel, INDEX_URLS[DEFAULT])


def conf_value(conf_text: str, key: str = "apps_channel") -> str:
    """The value of a key = value line of update.conf ('' when missing)."""
    for raw in conf_text.splitlines():
        line = raw.split("#", 1)[0].strip()
        k, sep, v = line.partition("=")
        if sep and k.strip().lower() == key:
            return v.strip().strip("\"'").lower()
    return ""


def _run(cmd) -> Optional[str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60,
                              stdin=subprocess.DEVNULL, env={"PATH": "/usr/bin:/bin"})
    except (OSError, subprocess.TimeoutExpired):
        return None
    return proc.stdout if proc.returncode == 0 else None


def booted_ref(run: Callable = _run) -> str:
    """The image reference the PC booted from, '' when it can't be read (a container, a
    build). bootc first (this runs as root), then rpm-ostree."""
    out = run(["bootc", "status", "--json"])
    if out:
        try:
            ref = json.loads(out)["status"]["booted"]["image"]["image"]["image"]
            if isinstance(ref, str) and ref:
                return ref
        except (ValueError, KeyError, TypeError):
            pass
    out = run(["rpm-ostree", "status", "--json"])
    if out:
        try:
            for dep in json.loads(out).get("deployments", []):
                if dep.get("booted") and dep.get("container-image-reference"):
                    return str(dep["container-image-reference"])
        except (ValueError, AttributeError, TypeError):
            pass
    return ""
