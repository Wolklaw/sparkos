"""The command line. Links and .torrent files given here go to the window that is already open,
or open one. --version and --self-test never load a window and never touch your downloads."""

import argparse
import os
import queue
import sys
import tempfile
from typing import List, Optional

from . import APP_NAME, APP_SLUG, VERSION


def self_test() -> int:
    from . import links, text
    failures: List[str] = []
    try:
        sys.stdout.reconfigure(errors='replace')
    except (AttributeError, ValueError):
        pass
    print(f"{APP_NAME} {VERSION} self-test")
    print(f"python:     {sys.version.split()[0]}")
    try:
        import tkinter
        print(f"tkinter:    Tk {tkinter.TkVersion}")
    except ImportError as exc:
        print(f"tkinter:    MISSING ({exc})")
        failures.append("tkinter")
    try:
        import libtorrent as lt
        print(f"libtorrent: {lt.__version__}")
    except ImportError as exc:
        lt = None
        print(f"libtorrent: MISSING ({exc})")
        failures.append("libtorrent")
    missing = [k for k in text.EN if k not in text.FR]
    print(f"text:       {len(text.EN)} strings, French "
          f"{'complete' if not missing else 'missing ' + ', '.join(missing)}")
    if missing:
        failures.append("text")

    magnet = 'magnet:?xt=urn:btih:' + 'ab' * 20 + '&dn=Test'
    ok = (links.classify(magnet).kind == 'magnet' and
          links.classify('magnet:?dn=x').reason == 'no_hash' and
          links.classify('https://example.org/a.torrent').reason == 'web' and
          links.find_in_text('see ' + magnet + ' here') == magnet)
    print(f"links:      {'ok' if ok else 'WRONG'}")
    if not ok:
        failures.append("links")

    if lt is not None:
        # a tiny torrent made and read back in a temporary folder, with no network
        with tempfile.TemporaryDirectory(prefix='spark-torrent-selftest-') as tmp:
            try:
                from .core import DEFAULTS
                from .engine import Engine
                data = os.path.join(tmp, 'file.bin')
                with open(data, 'wb') as f:
                    f.write(os.urandom(40_000))
                fs = lt.file_storage()
                lt.add_files(fs, data)
                ct = lt.create_torrent(fs, 16 * 1024)
                lt.set_piece_hashes(ct, tmp)
                path = os.path.join(tmp, 'file.torrent')
                with open(path, 'wb') as f:
                    f.write(lt.bencode(ct.generate()))
                engine = Engine(os.path.join(tmp, 'data'), dict(DEFAULTS), test=True)
                try:
                    peek = engine.peek('file', path)
                    ok = peek.name == 'file.bin' and peek.size == 40_000 and len(peek.id) == 40
                finally:
                    engine.close()
                print(f"engine:     {'ok' if ok else 'WRONG'} (made and read a torrent)")
            except Exception as exc:          # noqa: BLE001 - the self-test reports anything
                ok = False
                print(f"engine:     FAILED ({exc})")
            if not ok:
                failures.append("engine")
    if failures:
        print("FAILED: " + ", ".join(failures))
        return 1
    print("self-test passed")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog=APP_SLUG, description=f"{APP_NAME}: download "
                                     "magnet links and .torrent files.")
    parser.add_argument('links', nargs='*', help="magnet links or .torrent files to add")
    parser.add_argument('--self-test', action='store_true',
                        help="check the install; needs no display and no network")
    parser.add_argument('--version', action='version', version=f"{APP_NAME} {VERSION}")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()

    from . import ipc, links
    # paths are made absolute here: the window that receives them has its own folder
    items = [i.value for i in links.classify_all(args.links)]
    if ipc.send(items):
        return 0
    try:
        import tkinter as tk
    except ImportError as exc:
        print(f"{APP_NAME} needs Python's tkinter: {exc}", file=sys.stderr)
        return 1
    try:
        import libtorrent  # noqa: F401
    except ImportError as exc:
        print(f"{APP_NAME} needs libtorrent for Python (rb_libtorrent-python3): {exc}",
              file=sys.stderr)
        return 1
    from . import core
    core.setup_logging()
    inbox: 'queue.Queue[List[str]]' = queue.Queue()
    server: Optional[ipc.Server] = ipc.Server(inbox.put)
    try:
        if not server.start():
            # another copy opened between the send and now: hand the links to it
            return 0 if ipc.send(items) else 1
    except OSError as exc:
        core.log.warning("couldn't open the hand-over socket: %s", exc)
        server = None
    from .app import App
    try:
        try:
            app = App(items, inbox=inbox)
        except tk.TclError as exc:
            print(f"{APP_NAME} needs a display: {exc}", file=sys.stderr)
            return 1
        app.run()
    finally:
        if server is not None:
            server.stop()
    return 0
