"""The libtorrent side: one session, the list of downloads, and what survives a restart.

Each download keeps a resume file (torrents/<hash>.resume, with the torrent's metadata inside),
so the list comes back after a restart, without checking every byte again. meta.json keeps what
libtorrent has no field for: when it was added, whether sharing stopped at the ratio limit, and
whether a magnet link still waits for you to choose its files.

A magnet link starts with every file left out: once peers send the file list, the window asks
which files to get. Nothing is written to the disk before that.

The engine never runs on its own thread: the window calls tick() once a second."""

import os
import time
from typing import Dict, List, NamedTuple, Optional, Tuple

import libtorrent as lt

from . import APP_NAME, VERSION
from .core import PORT, log, ratio_limit, write_json
from .links import magnet_hashes

SHUTDOWN_WAIT = 5.0


class BadTorrent(Exception):
    """The link or file is not something libtorrent can add."""


class Snapshot(NamedTuple):
    id: str
    name: str
    size: int              # bytes wanted; 0 while a magnet link waits for its file list
    done: int
    progress: float        # 0..1
    state: str             # error, paused, done, checking, metadata, choose, downloading, seeding
    down: int              # bytes/s
    up: int
    eta: Optional[float]   # seconds, None when unknown
    ratio: float
    peers: int
    seeds: int
    folder: str
    error: str
    added: float


class Peek(NamedTuple):
    """What the add box shows before anything starts."""
    id: str
    name: str
    size: Optional[int]    # None for a magnet link: known once peers send the file list
    files: int
    file_list: Tuple[Tuple[str, int], ...] = ()     # (path, bytes) of each file, in order


class TorrentFile(NamedTuple):
    path: str              # inside the save folder, with the torrent's own folder first
    size: int
    wanted: bool
    done: int              # bytes already on the disk


def _key(info_hashes) -> str:
    return str(info_hashes.get_best())


def _flag_off(flags, flag):
    return flags & ~flag


def _real(ti) -> List[int]:
    """libtorrent's numbers of the files you can see: newer torrents add hidden pad files."""
    fs = ti.files()
    pad = lt.file_storage.flag_pad_file
    return [i for i in range(fs.num_files()) if not fs.file_flags(i) & pad]


def _file_list(ti) -> Tuple[Tuple[str, int], ...]:
    fs = ti.files()
    return tuple((fs.file_path(i), fs.file_size(i)) for i in _real(ti))


def _priorities(ti, wanted) -> List[int]:
    """wanted counts only the files you can see; pad files are never fetched."""
    real = _real(ti)
    keep = {real[n] for n in wanted if 0 <= n < len(real)}
    return [WANT if i in keep else SKIP for i in range(ti.files().num_files())]


def _size(ti) -> int:
    return sum(size for _path, size in _file_list(ti))


WANT, SKIP = 4, 0            # libtorrent's default priority, and "don't download"


class Engine:
    def __init__(self, data_dir: str, settings: Dict, test: bool = False):
        self.dir = os.path.join(data_dir, 'torrents')
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        self.meta_path = os.path.join(data_dir, 'meta.json')
        self.meta: Dict[str, Dict] = self._load_meta()
        self.handles: Dict[str, 'lt.torrent_handle'] = {}
        self.test = test
        self.limit: Optional[float] = 1.0
        # ('finished'|'error'|'ratio', name) or ('choose', id)
        self.events: List[Tuple[str, str]] = []
        self.ses = lt.session(self._pack(settings))
        self.apply(settings)
        self._restore()

    # ── settings ──

    def _pack(self, settings: Dict) -> Dict:
        pack = {
            'user_agent': f'{APP_NAME}/{VERSION} libtorrent/{lt.__version__}',
            'alert_mask': (lt.alert_category.error | lt.alert_category.status
                           | lt.alert_category.storage),
            'enable_dht': True,
            'enable_lsd': True,
            'enable_upnp': True,
            'enable_natpmp': True,
            'listen_interfaces': f'0.0.0.0:{PORT},[::]:{PORT}',
        }
        if self.test:
            pack.update({
                'enable_dht': False, 'enable_lsd': False, 'enable_upnp': False,
                'enable_natpmp': False, 'listen_interfaces': '127.0.0.1:0',
                'allow_multiple_connections_per_ip': True,
            })
        return pack

    def apply(self, settings: Dict) -> None:
        self.limit = ratio_limit(settings.get('ratio', '1'))
        self.ses.apply_settings({
            'download_rate_limit': int(settings.get('down_kb', 0)) * 1024,
            'upload_rate_limit': int(settings.get('up_kb', 0)) * 1024,
        })

    def port(self) -> int:
        return self.ses.listen_port()

    # ── meta.json ──

    def _load_meta(self) -> Dict[str, Dict]:
        import json
        try:
            with open(self.meta_path, encoding='utf-8') as f:
                raw = json.load(f)
            return {k: v for k, v in raw.items() if isinstance(v, dict)}
        except (OSError, ValueError, AttributeError):
            return {}

    def _save_meta(self) -> None:
        try:
            write_json(self.meta_path, self.meta)
        except OSError as exc:
            log.warning("could not save meta.json: %s", exc)

    def _resume_path(self, tid: str) -> str:
        return os.path.join(self.dir, f'{tid}.resume')

    # ── adding ──

    def _restore(self) -> None:
        for name in sorted(os.listdir(self.dir)):
            if not name.endswith('.resume'):
                continue
            path = os.path.join(self.dir, name)
            try:
                with open(path, 'rb') as f:
                    atp = lt.read_resume_data(f.read())
                atp.flags = _flag_off(atp.flags, lt.torrent_flags.auto_managed)
                handle = self.ses.add_torrent(atp)
            except Exception as exc:                     # a broken file: keep it, skip it
                log.warning("could not restore %s: %s", name, exc)
                continue
            tid = _key(handle.info_hashes())
            self.handles[tid] = handle
            self.meta.setdefault(tid, {'added': os.path.getmtime(path)})
        log.info("restored %d downloads", len(self.handles))

    def _params_magnet(self, uri: str):
        if not magnet_hashes(uri):
            raise BadTorrent('no_hash')
        try:
            return lt.parse_magnet_uri(uri)
        except Exception as exc:
            raise BadTorrent(str(exc)) from exc

    def _params_file(self, path: str):
        try:
            ti = lt.torrent_info(path)
        except Exception as exc:
            raise BadTorrent(str(exc)) from exc
        atp = lt.add_torrent_params()
        atp.ti = ti
        return atp

    def peek(self, kind: str, value: str) -> Peek:
        if kind == 'magnet':
            atp = self._params_magnet(value)
            return Peek(_key(atp.info_hashes), atp.name or '', None, 0)
        atp = self._params_file(value)
        ti = atp.ti
        files = _file_list(ti)
        return Peek(_key(ti.info_hashes()), ti.name(), _size(ti), len(files), files)

    def add(self, kind: str, value: str, folder: str,
            wanted: Optional[List[int]] = None) -> Tuple[str, bool]:
        """Start a download. Returns (id, True) or (id, False) when it is already in the list.

        wanted: the file numbers to get from a .torrent file (None: all of them). A magnet link
        gets none until choose() is called, since its file list isn't known yet."""
        atp = self._params_magnet(value) if kind == 'magnet' else self._params_file(value)
        tid = _key(atp.ti.info_hashes() if kind == 'file' else atp.info_hashes)
        if tid in self.handles:
            return tid, False
        os.makedirs(folder, exist_ok=True)
        atp.save_path = folder
        atp.flags = _flag_off(_flag_off(atp.flags, lt.torrent_flags.auto_managed),
                              lt.torrent_flags.paused)
        meta: Dict = {'added': time.time()}
        if kind == 'magnet':
            atp.flags |= lt.torrent_flags.default_dont_download
            meta['choose'] = True
        elif wanted is not None:
            atp.file_priorities = _priorities(atp.ti, wanted)
        try:
            handle = self.ses.add_torrent(atp)
        except Exception as exc:
            raise BadTorrent(str(exc)) from exc
        self.handles[tid] = handle
        self.meta[tid] = meta
        self._save_meta()
        self._ask_resume(handle)
        log.info("added %s (%s) to %s", tid[:12], kind, folder)
        return tid, True

    # ── actions ──

    def pause(self, tid: str) -> None:
        handle = self.handles.get(tid)
        if handle is not None:
            handle.pause()
            self._ask_resume(handle)

    def resume(self, tid: str) -> None:
        handle = self.handles.get(tid)
        if handle is None:
            return
        meta = self.meta.setdefault(tid, {})
        if meta.pop('ratio_stopped', False):
            meta['keep_seeding'] = True      # you asked for more sharing: no more limit
            self._save_meta()
        handle.resume()
        self._ask_resume(handle)

    def files(self, tid: str) -> List[TorrentFile]:
        """Every file of a download, or [] while a magnet link waits for its file list."""
        handle = self.handles.get(tid)
        if handle is None or not handle.is_valid():
            return []
        ti = handle.torrent_file()
        if ti is None:
            return []
        prio = handle.get_file_priorities()
        done = handle.file_progress()
        choosing = self.meta.get(tid, {}).get('choose', False)
        fs = ti.files()
        return [TorrentFile(fs.file_path(i), fs.file_size(i),
                            not choosing and i < len(prio) and prio[i] > 0,
                            done[i] if i < len(done) else 0)
                for i in _real(ti)]

    def needs_choice(self, tid: str) -> bool:
        """True when the file list is here and you haven't said which files to get."""
        handle = self.handles.get(tid)
        return (bool(self.meta.get(tid, {}).get('choose')) and handle is not None
                and handle.is_valid() and handle.torrent_file() is not None)

    def choose(self, tid: str, wanted: List[int]) -> None:
        """Get these files (by number) and leave the others out."""
        handle = self.handles.get(tid)
        ti = handle.torrent_file() if handle is not None else None
        if ti is None:
            return
        handle.prioritize_files(_priorities(ti, wanted))
        self.meta.setdefault(tid, {}).pop('choose', None)
        self._save_meta()
        self._ask_resume(handle)
        log.info("chose %d of %d files in %s", len(set(wanted)), len(_real(ti)), tid[:12])

    def remove(self, tid: str, delete_files: bool = False) -> None:
        handle = self.handles.pop(tid, None)
        if handle is None:
            return
        flags = lt.options_t.delete_files if delete_files else 0
        self.ses.remove_torrent(handle, flags)
        self.meta.pop(tid, None)
        self._save_meta()
        try:
            os.unlink(self._resume_path(tid))
        except FileNotFoundError:
            pass
        log.info("removed %s%s", tid[:12], " and its files" if delete_files else "")

    def location(self, tid: str) -> Tuple[str, bool]:
        """(path, is_file): the downloaded file itself, or the torrent's folder."""
        handle = self.handles.get(tid)
        if handle is None:
            return '', False
        st = handle.status()
        ti = handle.torrent_file()
        real = _real(ti) if ti is not None else []
        if len(real) == 1:
            return os.path.join(st.save_path, ti.files().file_path(real[0])), True
        if st.name:
            path = os.path.join(st.save_path, st.name)
            if os.path.isdir(path):
                return path, False
        return st.save_path, False

    # ── state ──

    @staticmethod
    def _state(st, choosing: bool = False) -> str:
        S = lt.torrent_status.states
        if st.errc.value():
            return 'error'
        if choosing and st.has_metadata:
            return 'choose'
        if st.flags & lt.torrent_flags.paused:
            return 'done' if st.is_finished else 'paused'
        if st.state in (S.checking_files, S.checking_resume_data):
            return 'checking'
        if st.state == S.downloading_metadata or not st.has_metadata:
            return 'metadata'
        if st.is_finished:
            return 'seeding'
        return 'downloading'

    def snapshot(self, tid: str) -> Optional[Snapshot]:
        handle = self.handles.get(tid)
        if handle is None or not handle.is_valid():
            return None
        st = handle.status()
        meta = self.meta.get(tid, {})
        wanted, have = st.total_wanted, st.total_wanted_done
        state = self._state(st, bool(meta.get('choose')))
        if state == 'choose':
            ti = handle.torrent_file()
            wanted, have = (_size(ti) if ti is not None else 0), 0
        eta = None
        if state == 'downloading' and st.download_rate > 0 and wanted:
            eta = (wanted - have) / st.download_rate
        return Snapshot(
            id=tid, name=st.name or tid[:16], size=wanted if st.has_metadata else 0, done=have,
            progress=st.progress, state=state,
            down=st.download_rate if state in ('downloading', 'metadata') else 0,
            up=st.upload_rate if state in ('downloading', 'seeding') else 0,
            eta=eta, ratio=st.all_time_upload / wanted if wanted and state != 'choose' else 0.0,
            peers=st.num_peers, seeds=st.num_seeds, folder=st.save_path,
            error=st.errc.message() if state == 'error' else '',
            added=float(meta.get('added', 0)))

    def list(self) -> List[Snapshot]:
        snaps = [s for s in (self.snapshot(t) for t in list(self.handles)) if s is not None]
        return sorted(snaps, key=lambda s: s.added)

    def totals(self) -> Tuple[int, int, int]:
        """(active, bytes/s down, bytes/s up) for the header."""
        snaps = self.list()
        active = sum(1 for s in snaps if s.state in ('downloading', 'metadata', 'seeding',
                                                       'checking'))
        return active, sum(s.down for s in snaps), sum(s.up for s in snaps)

    # ── the clock ──

    def _ask_resume(self, handle) -> None:
        try:
            handle.save_resume_data(lt.save_resume_flags_t.save_info_dict)
        except Exception as exc:
            log.warning("save_resume_data failed: %s", exc)

    def _write_resume(self, alert) -> None:
        tid = _key(alert.handle.info_hashes())
        if tid not in self.handles:
            return                                     # removed meanwhile
        try:
            data = lt.write_resume_data_buf(alert.params)
            tmp = self._resume_path(tid) + '.tmp'
            with open(tmp, 'wb') as f:
                f.write(data)
            os.replace(tmp, self._resume_path(tid))
        except OSError as exc:
            log.warning("could not write resume data for %s: %s", tid[:12], exc)

    def _alerts(self) -> int:
        """Handle what libtorrent reported. Returns how many resume files were written."""
        written = 0
        for alert in self.ses.pop_alerts():
            if isinstance(alert, lt.save_resume_data_alert):
                self._write_resume(alert)
                written += 1
            elif isinstance(alert, lt.save_resume_data_failed_alert):
                written += 1
            elif isinstance(alert, lt.metadata_received_alert):
                self._ask_resume(alert.handle)
                tid = _key(alert.handle.info_hashes())
                if self.meta.get(tid, {}).get('choose'):
                    self.events.append(('choose', tid))
            elif isinstance(alert, lt.torrent_finished_alert):
                self._ask_resume(alert.handle)
                if self.meta.get(_key(alert.handle.info_hashes()), {}).get('choose'):
                    continue                # nothing chosen yet, so nothing has finished
                name = alert.handle.status().name
                self.events.append(('finished', name))
                log.info("finished %s", name)
            elif isinstance(alert, lt.torrent_error_alert):
                name = alert.handle.status().name
                self.events.append(('error', name))
                log.warning("error in %s: %s", name, alert.message())
            elif isinstance(alert, (lt.file_error_alert, lt.listen_failed_alert)):
                log.warning("%s", alert.message())
        return written

    def _check_ratio(self) -> None:
        if self.limit is None:
            return
        for tid, handle in list(self.handles.items()):
            meta = self.meta.setdefault(tid, {})
            if meta.get('keep_seeding') or meta.get('ratio_stopped') or meta.get('choose'):
                continue
            st = handle.status()
            if not st.is_finished or (st.flags & lt.torrent_flags.paused) or not st.total_wanted:
                continue
            if st.all_time_upload / st.total_wanted >= self.limit:
                handle.pause()
                meta['ratio_stopped'] = True
                self._save_meta()
                self._ask_resume(handle)
                self.events.append(('ratio', st.name))
                log.info("stopped sharing %s at the ratio limit", st.name)

    def tick(self) -> List[Tuple[str, str]]:
        """Run once a second. Returns what happened since the last call."""
        self._alerts()
        self._check_ratio()
        for handle in self.handles.values():
            if handle.need_save_resume_data():
                self._ask_resume(handle)
        events, self.events = self.events, []
        return events

    def close(self) -> None:
        """Stop every transfer and save where each one got to (waits up to 5 s)."""
        self.ses.pause()
        self._alerts()
        waiting = 0
        for handle in self.handles.values():
            if handle.is_valid():
                self._ask_resume(handle)
                waiting += 1
        end = time.monotonic() + SHUTDOWN_WAIT
        while waiting > 0 and time.monotonic() < end:
            self.ses.wait_for_alert(200)
            waiting -= self._alerts()
        log.info("stopped (%d resume files not written)", max(0, waiting))
        del self.ses
