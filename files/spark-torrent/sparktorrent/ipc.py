"""One window per user. The first start listens on a socket in XDG_RUNTIME_DIR; a later start
(a click on a second magnet link) sends its links there and exits, and the window shows them.

The socket is in a folder only you can read, and a message is one line of JSON:
{"items": ["magnet:?...", "/path/x.torrent"]}. Anything else is ignored."""

import fcntl
import json
import os
import socket
import threading
from typing import Callable, List, Optional

from . import APP_SLUG
from .core import log, runtime_dir

MAX_MESSAGE = 1024 * 1024


def socket_path() -> str:
    return os.path.join(runtime_dir(), f'{APP_SLUG}.sock')


def send(items: List[str], path: Optional[str] = None, timeout: float = 3.0) -> bool:
    """Hand links to the window already open. False when no window is listening."""
    path = path or socket_path()
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(path)
            s.sendall(json.dumps({'items': list(items)}).encode('utf-8') + b'\n')
            s.shutdown(socket.SHUT_WR)
            return s.recv(16).startswith(b'ok')
    except OSError:
        return False


class Server:
    """Listens for later starts. on_items runs on the server's thread: hand off to the UI."""

    def __init__(self, on_items: Callable[[List[str]], None], path: Optional[str] = None):
        self.path = path or socket_path()
        self.on_items = on_items
        self.sock: Optional[socket.socket] = None
        self._stop = threading.Event()

    def start(self) -> bool:
        """Take the socket. False when another window already has it (send there instead)."""
        lock_path = self.path + '.lock'
        with open(lock_path, 'w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if send([], self.path, timeout=1.0):
                return False                       # a window is listening
            try:
                os.unlink(self.path)               # left over from a crash
            except FileNotFoundError:
                pass
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            old = os.umask(0o177)
            try:
                sock.bind(self.path)
            finally:
                os.umask(old)
            sock.listen(8)
        sock.settimeout(0.5)
        self.sock = sock
        threading.Thread(target=self._serve, name='spark-torrent-ipc', daemon=True).start()
        return True

    def _serve(self):
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                try:
                    conn.settimeout(3.0)
                    data = b''
                    while len(data) <= MAX_MESSAGE:
                        chunk = conn.recv(65536)
                        if not chunk:
                            break
                        data += chunk
                    message = json.loads(data.decode('utf-8')) if data else {}
                    items = message.get('items', []) if isinstance(message, dict) else []
                    items = [i for i in items if isinstance(i, str)][:100]
                    conn.sendall(b'ok\n')
                except (OSError, ValueError, UnicodeDecodeError) as exc:
                    log.warning("ignored a message on the socket: %s", exc)
                    continue
            if items:
                self.on_items(items)

    def stop(self):
        self._stop.set()
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            try:
                os.unlink(self.path)
            except OSError:
                pass
            self.sock = None
