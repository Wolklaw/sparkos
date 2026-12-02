"""Spark Proton: UMU-Proton with a fixed crypt32.dll, used for Battle.net.

Warcraft III: Reforged says "Please check your VPN" under UMU-Proton 11: its ClientSdk.dll asks
crypt32 for a certificate chain engine with the Windows 8 CERT_CHAIN_ENGINE_CONFIG (88 bytes),
and Proton 11's Wine only knows the Windows 7 one (80 bytes), so it refuses with E_INVALIDARG.
Wine 11.6 fixed it; Proton 11 doesn't have that fix yet.

Spark Proton is a copy of UMU-Proton 11.0-2e (the one umu-run downloads) with its two
crypt32.dll files (64 and 32-bit) swapped for ones built from the same Valve Wine source with
Wine's fix applied. They are built by files/spark-games/spark-proton/build.sh in Valve's own
build container, published as a release of the SparkOS repository, and pinned here by SHA-256.
The copy is made of hard links to the user's own UMU-Proton (so it takes almost no space), or,
if that isn't UMU-Proton 11.0-2e, from UMU-Proton's release archive, checked against its
SHA-512. Nothing is trusted before its check passes.

It lives in ~/.local/share/spark-games/runners/spark-proton-<version>/. Battle.net starts with
PROTONPATH pointing at it; if it can't be made, Battle.net starts on plain UMU-Proton as before.
SPARK_GAMES_PROTON=off turns it off; SPARK_GAMES_PROTON=<folder> uses another Proton instead.
"""

import fcntl
import hashlib
import os
import shutil
import tarfile
import tempfile
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

from . import APP_SLUG, VERSION
from .clients import CHUNK, ClientError, runners_dir, sha256_of
from .core import log, private_dir

ARCHES = ('x86_64', 'i386')
DLL = 'files/lib/wine/{arch}-windows/crypt32.dll'
MARKER = '.spark-proton'


@dataclass(frozen=True)
class Base:
    """The UMU-Proton release the fix is built for."""
    name: str                        # what its "version" file ends with
    url: str
    sha512: str
    size: int
    dlls: Dict[str, Tuple[str, int]]    # arch -> (sha256, bytes) of its own crypt32.dll


@dataclass(frozen=True)
class Fix:
    """The release archive with the two crypt32.dll files (build.sh --name)."""
    name: str
    url: str
    sha256: str
    size: int
    dlls: Dict[str, str]                # arch -> sha256 of the fixed crypt32.dll


# Pinned 2026-12-01.
BASE = Base(
    'UMU-Proton-11.0-2e',
    'https://github.com/Open-Wine-Components/umu-proton/releases/download/UMU-Proton-11.0-2e/'
    'UMU-Proton-11.0-2e-x86_64.tar.gz',
    '8409c4e85dac9f7c10cbb6b6c3e7544ca9db1ed31c5eedf5c15af1599149595c'
    '89d34de18c7e1d09a1882ff6ad3e3ffb9a1d4c02c1ce2128a49d271fb023c424', 507503745,
    {'x86_64': ('229310d92a8509d4170104fb12f237a5fdf10cb798cfd9c962e312d337a73998', 1201732),
     'i386': ('b9dbab143883222f2e1b2f44f74aa455db605530d9244bc54f39cdcea318e15f', 1104871)})
FIX = Fix(
    'spark-proton-crypt32-11.0-2e-1',
    'https://github.com/Wolklaw/sparkos/releases/download/spark-proton-crypt32-11.0-2e-1/'
    'spark-proton-crypt32-11.0-2e-1.tar.xz',
    '78e0a1fd99cad995d4ae50f0e796240fb2d551e0ba80a71d159e6e27be399453', 488824,
    {'x86_64': '3c272371bcff921901d46af04de7b6904bea066799b5bbb93a5b7a5059eaa613',
     'i386': '31b6b198a77878867906ba510ed3ec9e0697fed91b233b82416efe468e4d722a'})

_lock = threading.Lock()


def tree() -> str:
    return os.path.join(runners_dir(), 'spark-proton-' + FIX.name.split('crypt32-', 1)[1])


def _override() -> Optional[str]:
    return os.environ.get('SPARK_GAMES_PROTON') or None


def _good(path: str) -> bool:
    """A finished Spark Proton tree: marker written last, and both fixed DLLs in place."""
    try:
        with open(os.path.join(path, MARKER), encoding='utf-8') as f:
            if f.read().strip() != FIX.name:
                return False
        return all(sha256_of(os.path.join(path, DLL.format(arch=a))) == FIX.dlls[a]
                   for a in ARCHES)
    except OSError:
        return False


def find() -> Optional[str]:
    """The Spark Proton folder if it is ready, else None."""
    override = _override()
    if override:
        return None if override == 'off' else (override if os.path.isdir(override) else None)
    path = tree()
    return path if _good(path) else None


def compat_dirs() -> List[str]:
    """Where umu-run keeps the Proton it downloads (umu_consts.STEAM_COMPAT)."""
    if os.environ.get('UMU_FOLDERS_PATH'):
        return [os.path.join(os.environ['UMU_FOLDERS_PATH'], 'Steam', 'compatibilitytools.d')]
    xdg = os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share')
    return [os.path.join(xdg, 'Steam', 'compatibilitytools.d')]


def local_base() -> Optional[str]:
    """The user's own UMU-Proton, if it is exactly the release the fix was built for."""
    for folder in compat_dirs():
        for name in (BASE.name + '-x86_64', BASE.name):
            path = os.path.join(folder, name)
            if _is_base(path):
                return path
    return None


def _is_base(path: str) -> bool:
    try:
        with open(os.path.join(path, 'version'), encoding='utf-8') as f:
            if f.read().split()[-1:] != [BASE.name]:
                return False
        if not os.path.isfile(os.path.join(path, 'proton')):
            return False
        for arch in ARCHES:
            dll = os.path.join(path, DLL.format(arch=arch))
            sha, size = BASE.dlls[arch]
            if os.path.getsize(dll) != size or sha256_of(dll) != sha:
                return False
        return True
    except (OSError, IndexError):
        return False


def ensure(progress: Optional[Callable[[int, int], None]] = None,
           cancel: Optional[Callable[[], bool]] = None, download_base: bool = False) -> str:
    """The Spark Proton folder, made first if needed. Without download_base it is only made
    from the user's own UMU-Proton (a small download); with it, UMU-Proton's ~500 MB release
    archive is downloaded when there is no matching UMU-Proton here."""
    found = find()
    if found:
        return found
    if _override():
        raise ClientError('missing', f"SPARK_GAMES_PROTON={_override()}")
    base = local_base()
    if not base and not download_base:
        raise ClientError('missing', BASE.name)
    folder = private_dir(runners_dir())
    with _lock, open(os.path.join(folder, '.spark-proton.lock'), 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        found = find()                      # made by another Spark Games meanwhile
        if found:
            return found
        stage = tempfile.mkdtemp(prefix='.spark-proton.', dir=folder)
        try:
            return _make(stage, base, progress, cancel)
        finally:
            shutil.rmtree(stage, ignore_errors=True)


def _make(stage: str, base: Optional[str], progress, cancel) -> str:
    need = FIX.size * 4 + (0 if base else BASE.size * 4)
    try:
        if shutil.disk_usage(stage).free < need:
            raise ClientError('space', stage)
    except OSError:
        pass
    fix_dir = os.path.join(stage, 'fix')
    archive = _download(FIX.url, FIX.size, 'sha256', FIX.sha256, stage, None, cancel)
    _extract(archive, fix_dir, 'r:xz')
    fixed = {a: os.path.join(fix_dir, FIX.name, f'{a}-windows', 'crypt32.dll') for a in ARCHES}
    for arch, path in fixed.items():
        if not os.path.isfile(path) or sha256_of(path) != FIX.dlls[arch]:
            raise ClientError('mismatch', f'{FIX.name}: {arch} crypt32.dll')
    target = os.path.join(stage, 'tree')
    if base:
        log.info("Spark Proton: linking %s", base)
        _link_tree(base, target)
    else:
        log.info("Spark Proton: downloading %s", BASE.name)
        archive = _download(BASE.url, BASE.size, 'sha512', BASE.sha512, stage, progress, cancel)
        unpacked = os.path.join(stage, 'base')
        _extract(archive, unpacked, 'r:gz')
        os.unlink(archive)
        tops = os.listdir(unpacked)
        if len(tops) != 1 or not _is_base(os.path.join(unpacked, tops[0])):
            raise ClientError('mismatch', f'{BASE.name}: unexpected archive contents')
        os.rename(os.path.join(unpacked, tops[0]), target)
    for arch in ARCHES:
        dll = os.path.join(target, DLL.format(arch=arch))
        os.unlink(dll)                      # a hard link: never write through it
        shutil.copyfile(fixed[arch], dll)
        os.chmod(dll, 0o555)
    with open(os.path.join(target, MARKER), 'w', encoding='utf-8') as f:
        f.write(FIX.name + '\n')
    final = tree()
    if os.path.lexists(final):
        shutil.rmtree(final)
    os.rename(target, final)
    _remove_old(final)
    log.info("Spark Proton ready: %s (%s)", final, FIX.name)
    return final


def _download(url: str, size: int, algo: str, digest: str, folder: str,
              progress: Optional[Callable[[int, int], None]],
              cancel: Optional[Callable[[], bool]]) -> str:
    fd, part = tempfile.mkstemp(suffix='.part', dir=folder)
    h, done = hashlib.new(algo), 0
    request = urllib.request.Request(url, headers={'User-Agent': f'{APP_SLUG}/{VERSION}'})
    try:
        with os.fdopen(fd, 'wb') as out, urllib.request.urlopen(request, timeout=30) as response:
            while True:
                if cancel is not None and cancel():
                    raise ClientError('cancelled')
                block = response.read(CHUNK)
                if not block:
                    break
                done += len(block)
                if done > size:
                    raise ClientError('mismatch', f"{url} is larger than {size} bytes")
                h.update(block)
                out.write(block)
                if progress:
                    progress(done, size)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise ClientError('network', str(getattr(exc, 'reason', exc))) from exc
    if done != size or h.hexdigest() != digest:
        log.error("%s: expected %s %s, got %s", url, algo, digest, h.hexdigest())
        raise ClientError('mismatch', f"{algo} {h.hexdigest()}")
    return part


def _extract(archive: str, dest: str, mode: str) -> None:
    """Unpack a checked archive. The 'data' filter still refuses anything that would land
    outside dest, device files and absolute links."""
    try:
        with tarfile.open(archive, mode) as tar:
            tar.extractall(dest, filter='data')
    except (tarfile.TarError, OSError, EOFError) as exc:
        raise ClientError('mismatch', f"could not unpack: {exc}") from exc


def _link_tree(src: str, dst: str) -> None:
    """Copy a folder as hard links (a plain copy where linking isn't possible)."""
    for folder, dirs, files in os.walk(src):        # links to folders are in dirs, not followed
        out = os.path.normpath(os.path.join(dst, os.path.relpath(folder, src)))
        os.makedirs(out, mode=0o755, exist_ok=True)
        for name in dirs + files:
            path, target = os.path.join(folder, name), os.path.join(out, name)
            if os.path.islink(path):
                os.symlink(os.readlink(path), target)
            elif name in files:
                try:
                    os.link(path, target)
                except OSError:
                    shutil.copy2(path, target)


def _remove_old(keep: str) -> None:
    folder = os.path.dirname(keep)
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if name.startswith('spark-proton-') and path != keep and os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)


def for_launch() -> Optional[str]:
    """PROTONPATH for Battle.net, or None to start it on plain UMU-Proton."""
    try:
        return ensure()
    except ClientError as exc:
        log.warning("Spark Proton not used (%s); Battle.net starts on plain UMU-Proton", exc)
        return None
    except OSError as exc:
        log.warning("Spark Proton could not be made (%s); Battle.net starts on plain "
                    "UMU-Proton", exc)
        return None
