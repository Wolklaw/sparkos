# Post-migration fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the Spark Games, Spark Files and Spark Welcome bugs found while moving a real PC from Windows to SparkOS.

**Architecture:** Changes stay inside each app's existing module: Spark Games' launcher recipes (`launchers.py`), Spark Files' sidebar places (`places.py`), Spark Welcome's drive step (`drives.py`) and step list (`app.py`, `windows.py`). No new packages.

**Tech Stack:** Python 3 stdlib, Tk, Gio (`gi.repository`, already in the image), unittest.

**Spec:** `docs/superpowers/specs/2026-12-18-post-migration-fixes-design.md`

## Global Constraints

- Tests run per app from its folder: `python3 -m unittest discover -s tests` (CI: under Xvfb, in English and with `LANG=fr_CA.UTF-8`). No `xvfb-run` on the dev PC: run against the session's display (`DISPLAY=:0`), and CI on the pull request.
- Every user-facing string has English and French in the app's `strings.py`; Welcome's `tests/langcheck.py` must stay clean.
- Copy: plain verbs, honest about what is untested.
- Bump versions: Spark Games 0.3.7 → 0.4.0 (`spark-app.json` and `sparkgames/__init__.py`), Spark Files 1.3.0 → 1.3.1, Spark Welcome 1.3.0 → 1.4.0 (same two files each).
- `gi` is imported inside the function that needs it (Welcome's CI container has no python3-gobject).
- One commit per task, message `<app>: <what changed>` ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. A PC that already has a Wine Jagex record in `stores.json` (the old recipe): the native recipe must not try to run that `.exe` as a Linux program. Test in Task 2.
2. EA installs two versions side by side after an update: the newest folder wins (`13.10…` over `13.9…`, natural order). Test in Task 1.
3. RSI's `latest.yml` missing a field, or a download whose SHA-512 doesn't match: the job fails with `err_installer_bad`, nothing left behind. Test in Task 3.
4. `/run/sparkos/windows-drives.json` lists a drive that isn't mounted (mode `off`, or a failed mount): Spark Files doesn't show it. Test in Task 4.
5. A damaged `/etc/fstab` (non-UTF-8 bytes, as the user's had): Welcome's drive list still loads. Test in Task 5.

---

### Task 1: Spark Games finds launchers in version folders (EA app)

**Files:**
- Modify: `files/spark-games/sparkgames/launchers.py` (`LAUNCHERS['ea']['exes']`, `detect_exe`)
- Test: `files/spark-games/tests/test_stores.py` (class `LauncherTests`)

**Interfaces:**
- Produces: `detect_exe(slug: str, prefix: str) -> str` — an `exes` entry may contain `*` (one path segment); matches are tried newest first.

- [ ] **Step 1: Write the failing tests** in `LauncherTests`:

```python
def test_ea_app_found_in_its_version_folder(self):
    base = os.path.join(launchers.prefix_dir('ea'), 'drive_c', 'Program Files', 'Electronic Arts', 'EA Desktop')
    for v in ('13.9.0.1', '13.847.2.6362'):
        exe = os.path.join(base, v, 'EA Desktop', 'EADesktop.exe')
        os.makedirs(os.path.dirname(exe), exist_ok=True)
        open(exe, 'w').close()
    self.assertEqual(launchers.detect_exe('ea', launchers.prefix_dir('ea')),
                     os.path.join(base, '13.847.2.6362', 'EA Desktop', 'EADesktop.exe'))

def test_ea_app_old_layout_still_found(self):
    exe = os.path.join(launchers.prefix_dir('ea'), 'drive_c', 'Program Files', 'Electronic Arts',
                       'EA Desktop', 'EA Desktop', 'EADesktop.exe')
    os.makedirs(os.path.dirname(exe)); open(exe, 'w').close()
    self.assertEqual(launchers.detect_exe('ea', launchers.prefix_dir('ea')), exe)

def test_stale_record_is_found_again(self):
    registry.add_launcher('ea', {'prefix': launchers.prefix_dir('ea'), 'exe': '/gone/EADesktop.exe', 'via': 'spark'})
    self.test_ea_app_found_in_its_version_folder()
    self.assertTrue(launchers.known('ea')['exe'].endswith('13.847.2.6362/EA Desktop/EADesktop.exe'))
```

- [ ] **Step 2: Run** `cd files/spark-games && python3 -m unittest tests.test_stores.LauncherTests -v` — Expected: the version-folder tests FAIL.
- [ ] **Step 3: Implement.** EA `exes` = `('drive_c/Program Files/Electronic Arts/EA Desktop/*/EA Desktop/EADesktop.exe', 'drive_c/Program Files/Electronic Arts/EA Desktop/EA Desktop/EADesktop.exe')`. In `detect_exe`, an entry with `*` goes through `glob.glob` (escape the prefix with `glob.escape`), sorted by a natural key (digit runs as ints) descending, first file wins.
- [ ] **Step 4: Run** the same command — Expected: PASS, whole `test_stores` still passes.
- [ ] **Step 5: Commit** `spark-games: find the EA app in its version folder`.

### Task 2: Spark Games installs the native Jagex Launcher (AppImage)

**Files:**
- Modify: `files/spark-games/sparkgames/launchers.py` (`LAUNCHERS['jagex']`, `download_installer` header check, `perform`, `scan`, `known`, `plan`, module docstring)
- Modify: `files/spark-games/README.md` (lines 82 and 93: Jagex is native now, RuneLite installs on first Play, settings in `~/.runelite`)
- Test: `files/spark-games/tests/test_stores.py` (replace `test_jagex_launcher_found_in_its_prefix`)

**Interfaces:**
- Consumes: `detect_exe` (Task 1).
- Produces: recipe keys `'appimage': True` (download is the program itself) and `'tile': True` (a native launcher that gets its own tile). `prefix_dir('jagex')` = `<data_dir>/jagex-launcher`; program = `<prefix_dir>/jagex-launcher.AppImage`.

- [ ] **Step 1: Write the failing tests:**

```python
def test_jagex_is_the_native_appimage(self):
    info = launchers.LAUNCHERS['jagex']
    self.assertEqual(info['url'], 'https://rs-launcher-updates.runescape.com/production/linux/x64/latest/'
                                  'jagex-launcher-beta-linux-x86_64.AppImage')
    self.assertTrue(launchers.native('jagex'))
    self.assertTrue(launchers.host_allowed('jagex', info['url']))
    self.assertFalse(launchers.host_allowed('jagex', 'https://runescape.com.evil.example/x'))
    with self.assertRaises(launchers.InstallerError) as ctx:
        self.download('jagex', b'MZ' + b'\0' * launchers.MIN_SIZE)
    self.assertEqual(ctx.exception.kind, 'header')

def test_jagex_install_tile_and_launch(self):
    def fake_download(slug, dest, progress=None, cancel=None, url=None, **kw):
        os.makedirs(dest, exist_ok=True)
        p = os.path.join(dest, 'jagex-installer.AppImage')
        with open(p, 'wb') as f: f.write(b'\x7fELF' + b'\0' * 64)
        return p
    with mock.patch.object(launchers, 'real_which', lambda n: None), \
            mock.patch.object(launchers, 'download_installer', fake_download):
        job_id, code = self.run_job(kind='launcher', store='jagex', key='jagex:launcher',
                                    title='Jagex Launcher', path=launchers.prefix_dir('jagex'))
    self.assertEqual((code, jobs.read_job(job_id)['state']), (0, 'done'))   # no umu needed
    exe = os.path.join(launchers.prefix_dir('jagex'), 'jagex-launcher.AppImage')
    self.assertTrue(os.access(exe, os.X_OK))
    tiles = [g for g in launchers.scan(self.home, []) if g.source == 'jagex']
    self.assertEqual([(g.key, g.launch['exe']) for g in tiles], [('jagex:launcher', exe)])
    self.assertEqual(launch.plan(tiles[0], which=fake_which()).argv, [exe])   # no umu-run

def test_old_wine_jagex_record_is_not_run_natively(self):
    old = self.fake_wine_jagex()   # makes prefixes/jagex/drive_c/.../JagexLauncher.exe, registers it
    self.assertIsNone(launchers.known('jagex'))
    self.assertTrue(os.path.isfile(old))          # left alone, not deleted
```

```python
def test_jagex_appimage_already_in_applications_gets_a_tile(self):
    mine = os.path.join(self.home, 'Applications', 'jagex-launcher-beta-linux-x86_64.AppImage')
    os.makedirs(os.path.dirname(mine)); open(mine, 'wb').write(b'\x7fELF'); os.chmod(mine, 0o755)
    rec = launchers.known('jagex')
    self.assertEqual((rec['exe'], rec['via']), (mine, 'user'))
    launchers.remove('jagex')
    self.assertTrue(os.path.isfile(mine))          # the user's own copy is never deleted
```

(`fake_wine_jagex` is a small helper in the test class: create the old `.exe` under `os.path.join(data_dir(), 'prefixes', 'jagex', ...)` and `registry.add_launcher('jagex', {...})`.)

*Requested 2026-12-18:* the user installed the AppImage by hand (Spark's "Add to app menu" moves it to `~/Applications`). Recipe key `'user_copies': ('Applications/jagex-launcher*.AppImage',)` — globs under the home folder, checked by `known()` after Spark Games' own copy; an executable match is recorded with `'via': 'user'`, so `remove()` never deletes it.

- [ ] **Step 2: Run** `python3 -m unittest tests.test_stores.LauncherTests -v` — Expected: the three Jagex tests FAIL.
- [ ] **Step 3: Implement.**
  - `LAUNCHERS['jagex']` = name `Jagex Launcher`, the URL above, `hosts: ('runescape.com', 'jagex.com')`, `native: True`, `appimage: True`, `tile: True`, `header: b'\x7fELF'`, `ext: '.AppImage'`, `exes: ('jagex-launcher.AppImage',)`, `lutris` unchanged.
  - `download_installer`: keep the first 8 bytes and compare `first[:len(header)]` with the recipe header.
  - `perform`: for an `appimage` recipe, recreate `prefix_dir`, move the download to `exes[0]` there, `chmod 0o755`, then `_found`.
  - `known`: for a native slug, a record whose `exe` isn't inside `prefix_dir(slug)` is ignored (not removed).
  - `scan`: native recipes with `tile` get a tile like Wine launchers, `launch['native'] = True`.
  - `plan`: when `native(slug)`, return `Plan(gamemode + [exe], env={'MANGOHUD': '1'} if options.get('mangohud') else {}, cwd=dirname(exe))` with no umu check and no `own_frames`.
- [ ] **Step 4: Run** the whole `test_stores` — Expected: PASS (Minecraft still has no tile).
- [ ] **Step 5: Update** README lines 82/93 and the module docstring to say Jagex is the native beta AppImage and RuneLite installs on first Play.
- [ ] **Step 6: Commit** `spark-games: Jagex Launcher is Jagex's native Linux AppImage`.

### Task 3: Spark Games adds the RSI Launcher (Star Citizen)

**Files:**
- Modify: `files/spark-games/sparkgames/__init__.py` (`ADDED_LAUNCHERS` gets `"rsi"` before `"minecraft"`; `VERSION = "0.4.0"`), `files/spark-games/spark-app.json` (0.4.0)
- Modify: `files/spark-games/sparkgames/launchers.py` (`LAUNCHERS['rsi']`, `latest_installer`, `download_installer`, `umu_env`, `perform`)
- Modify: `files/spark-games/sparkgames/strings.py` (EN+FR: every key that exists for `jagex` — `src_rsi` = `RSI`, `launcher_rsi` = `RSI Launcher`)
- Modify: `files/spark-games/README.md` (launcher list; RSI is checked against RSI's SHA-512; runs with umu's `umu-starcitizen` fixes; first install untested on a real PC; Star Citizen needs `vm.max_map_count` ≥ 1048576 and 16 GB RAM)
- Test: `files/spark-games/tests/test_stores.py`

**Interfaces:**
- Produces: `latest_installer(slug: str, fetch: Callable[[str], bytes] = <https GET of the feed>) -> Tuple[str, int, str]` → `(installer_url, size, sha512_base64)`; raises `InstallerError('bad')` on a missing field. `download_installer(..., size: int = 0, sha512: str = '')` checks exact size and SHA-512 when given. Recipe keys: `feed`, `gameid`, `silent` (installer args), `max_size`.

- [ ] **Step 1: Write the failing tests:**

```python
FEED = (b"version: 2.19.3\nfiles:\n  - url: RSI Launcher-Setup-2.19.3.exe\n    sha512: c2hh\n    size: 411505512\n"
        b"path: RSI Launcher-Setup-2.19.3.exe\nsha512: c2hh\nreleaseDate: '2026-12-17T16:22:17.435Z'\n")

def test_rsi_feed_names_the_installer(self):
    self.assertEqual(launchers.latest_installer('rsi', fetch=lambda url: FEED),
                     ('https://install.robertsspaceindustries.com/rel/2/RSI%20Launcher-Setup-2.19.3.exe', 411505512, 'c2hh'))
    with self.assertRaises(launchers.InstallerError):
        launchers.latest_installer('rsi', fetch=lambda url: b"version: 2\n")

def test_rsi_download_checked_against_its_sha512(self):
    data = b'MZ' + b'\0' * (launchers.MIN_SIZE + 10)
    good = base64.b64encode(hashlib.sha512(data).digest()).decode()
    self.assertTrue(os.path.isfile(self.download('rsi', data, sha512=good, size=len(data))))
    with self.assertRaises(launchers.InstallerError) as ctx:
        self.download('rsi', data, sha512=base64.b64encode(b'x' * 64).decode(), size=len(data))
    self.assertEqual(ctx.exception.kind, 'header')   # mapped to err_installer_bad
    self.assertFalse([n for n in os.listdir(os.path.join(self.tmp, 'dl')) if n.startswith('rsi')])

def test_rsi_runs_with_star_citizen_fixes(self):
    env = launchers.umu_env('rsi', '/p')
    self.assertEqual(env['GAMEID'], 'umu-starcitizen')
    self.assertEqual(launchers.umu_env('ea', '/p')['GAMEID'], 'umu-ea')
    self.assertGreaterEqual(launchers.LAUNCHERS['rsi']['max_size'], 411505512)
```

Extend `self.download(slug, data, url=None, **kw)` to pass `**kw` through; extend the existing install-job test (umu-run stub) to assert RSI's installer is started with `/S`.

- [ ] **Step 2: Run** `python3 -m unittest tests.test_stores -v` — Expected: the RSI tests FAIL.
- [ ] **Step 3: Implement.**
  - `LAUNCHERS['rsi']`: name `RSI Launcher`, `url`/`feed` `https://install.robertsspaceindustries.com/rel/2/latest.yml`, `hosts: ('robertsspaceindustries.com',)`, `gameid: 'umu-starcitizen'`, `silent: ('/S',)`, `max_size: 1024 * 1024 * 1024`, `exes: ('drive_c/Program Files/Roberts Space Industries/RSI Launcher/RSI Launcher.exe',)`, `lutris: ('star-citizen', 'rsi-launcher')`.
  - `latest_installer`: read top-level `path:` and `sha512:` and the first `size:` with line regexes (no PyYAML in the image); URL = feed folder + `urllib.parse.quote(path)`; the URL must pass `host_allowed`.
  - `download_installer`: size limit `LAUNCHERS[slug].get('max_size', MAX_SIZE)`; with `size`, the byte count must equal it (`'size'`); with `sha512`, compare `base64(sha512 digest)` and raise `InstallerError('header')` on mismatch; log the SHA-512 too.
  - `perform`: a recipe with `feed` calls `latest_installer` first (failure → `err_installer_bad`), then downloads with its url/size/sha512; Popen argv = `[umu, installer, *recipe.get('silent', ())]`.
  - `umu_env`: `GAMEID = LAUNCHERS.get(slug, {}).get('gameid') or f'umu-{slug}'`.
- [ ] **Step 4: Run** `python3 -m unittest discover -s tests` and `LANG=fr_CA.UTF-8 python3 -m unittest discover -s tests` — Expected: PASS.
- [ ] **Step 5: Run** `python3 spark_games.py --self-test` (or the app's self-test entry named in `.github/workflows/spark-games.yml`) — Expected: exit 0.
- [ ] **Step 6: Commit** `spark-games 0.4.0: RSI Launcher for Star Citizen`.

### Task 4: Spark Files lists every Windows drive the service mounted

**Files:**
- Modify: `files/spark-files/sparkfiles/places.py` (`windows_drives`), `files/spark-files/sparkfiles/__init__.py` + `spark-app.json` (1.3.1)
- Test: `files/spark-files/tests/test_spark_files.py`

**Interfaces:**
- Produces: `windows_drives(t, mounts_root: str = '/var/mnt', state: str = STATE) -> List[Place]`, `STATE = os.environ.get('SPARKOS_WINDOWS_DRIVES_STATE', '/run/sparkos/windows-drives.json')`. Place ids stay `drive-<letter lower>`.

- [ ] **Step 1: Write the failing tests** (state file in a temp dir; patch `os.path.ismount` / `_mounts` so `/tmp/x/e` and `/tmp/x/games` count as mounted):

```python
def test_drives_come_from_the_service_report(self):
    entries = [{"letter": "D", "label": "Scrap", "device": "/dev/sda2", "mountpoint": d_dir, "mode": "rw", "problem": ""},
               {"letter": "games", "label": "Games", "device": "/dev/nvme1n1p1", "mountpoint": games_dir, "mode": "rw", "problem": ""},
               {"letter": "F", "label": "Off", "device": "/dev/sdc1", "mountpoint": f_dir, "mode": "off", "problem": ""}]
    places = places_mod.windows_drives(t, state=state_file)
    self.assertEqual([(p.id, p.path) for p in places], [('drive-d', d_dir), ('drive-games', games_dir)])
    self.assertEqual(places[0].text, t('place.drive', letter='D') + ' Scrap')
    self.assertEqual(places[1].text, 'Games')

def test_drives_fall_back_to_folders_without_a_report(self):
    # no state file: today's one-letter folder scan
```

- [ ] **Step 2: Run** `cd files/spark-files && python3 -m unittest tests.test_spark_files -v` — Expected: FAIL.
- [ ] **Step 3: Implement**: read the JSON (list of dicts); keep entries whose `mountpoint` is mounted; text = `t('place.drive', letter=L)` + label for a one-letter entry, else the label (or the letter when no label); on a missing/unreadable file, the current scan.
- [ ] **Step 4: Run** the app's tests in EN and FR — Expected: PASS.
- [ ] **Step 5: Commit** `spark-files 1.3.1: list every drive the Windows drives service mounted`.

### Task 5: Spark Welcome adds drives through Gio, not the gdbus tool

**Files:**
- Modify: `files/spark-welcome/sparkwelcome/drives.py` (`list_other_drives`, `add_command` → `fstab_details` + `_udisks_add`, `add_drive`)
- Modify: `files/spark-welcome/sparkwelcome/strings.py` (EN+FR `drives.err.not_written`)
- Test: `files/spark-welcome/tests/test_spark_welcome.py` (replace the test asserting `'fsname': <b'UUID=ABCD-1234'>`)

**Interfaces:**
- Produces: `fstab_details(drive: OtherDrive, point: str, opts: str) -> Dict[str, Any]` — `fsname`, `dir`, `type`, `opts` as NUL-terminated `bytes`, `freq`/`passno` = 0. `_udisks_add(block_name: str, details: Dict[str, Any]) -> None` — Gio system-bus call to `/org/freedesktop/UDisks2/block_devices/<name>`, `org.freedesktop.UDisks2.Block.AddConfigurationItem`, `(sa{sv})` item `('fstab', …)` + empty options, `ALLOW_INTERACTIVE_AUTHORIZATION`, 300 000 ms; raises `RuntimeError(message)` on failure.

- [ ] **Step 1: Write the failing tests:**

```python
def test_fstab_details_are_nul_terminated_bytes(self):
    d = drives.fstab_details(self.DRIVE, '/var/mnt/photos', 'nosuid,nodev')
    self.assertEqual(d['fsname'], b'UUID=ABCD-1234\0')
    self.assertEqual(d['dir'], b'/var/mnt/photos\0')
    self.assertEqual((d['freq'], d['passno']), (0, 0))

def test_add_drive_checks_the_line_landed(self):
    # SPARK_WELCOME_FSTAB -> temp file; _udisks_add patched to append nothing
    where, problem = drives.add_drive(drive, '/var/mnt/photos')
    self.assertEqual((where, problem), ('', t('drives.err.not_written')))
    # _udisks_add patched to append a correct line -> problem == ''

def test_damaged_fstab_still_lists_drives(self):
    # fstab containing b'\xd0\x27\xf7S\xddU btrfs ...' (the user's real bytes) -> list_other_drives() returns drives, no exception
```

- [ ] **Step 2: Run** `cd files/spark-welcome && python3 -m unittest tests.test_spark_welcome -v` — Expected: FAIL.
- [ ] **Step 3: Implement.** `list_other_drives` opens fstab with `errors='replace'`. `_udisks_add` imports `gi`/`Gio`/`GLib` inside, wraps bytes as `GLib.Variant('ay', …)`, ints as `GLib.Variant('i', …)`. `add_drive` calls `_udisks_add(drive.name, fstab_details(...))`; on `RuntimeError` → `explain_error(str(exc))`; then re-reads fstab and returns `('', t('drives.err.not_written'))` unless `in_fstab(drive, text)`. Delete `add_command`/`_bytes`. Comment above `_udisks_add`: why not the gdbus CLI (GLib 2.90.2 corrupts `<b'…'>` arguments; see the spec).
- [ ] **Step 4: Run** tests EN + FR and `python3 tests/langcheck.py` — Expected: PASS, no language findings.
- [ ] **Step 5: Commit** `spark-welcome: add drives through Gio (the gdbus tool corrupted fstab)`.

### Task 6: Spark Welcome doesn't offer another system's partitions

**Files:**
- Modify: `files/spark-welcome/sparkwelcome/drives.py` (`parse_other_drives`)
- Test: `files/spark-welcome/tests/test_spark_welcome.py`

**Interfaces:**
- Produces: `ESP_TYPE = 'c12a7328-f81f-11d2-ba4b-00a0c93ec93b'`; partitions whose disk (lsblk parent) has a child with that `parttype` are skipped when their fstype is ext2/3/4, btrfs, xfs or f2fs.

- [ ] **Step 1: Write the failing test** with an lsblk JSON fixture shaped like the user's second NVMe (`nvme1n1`: p1 ntfs "Games", p2 vfat ESP, p3 ext4 `bazzite_xboot`, p4 btrfs `sparkos`) plus a plain USB disk with one ext4 partition: `parse_other_drives` returns only the USB partition.
- [ ] **Step 2: Run** — Expected: FAIL (p3 and p4 listed).
- [ ] **Step 3: Implement** in `parse_other_drives`: per disk, note whether any child has `ESP_TYPE` (case-insensitive); skip the Linux-filesystem children of such disks.
- [ ] **Step 4: Run** the app's tests — Expected: PASS.
- [ ] **Step 5: Commit** `spark-welcome: don't offer another installed system's partitions`.

### Task 7: Spark Welcome leaves out the Windows steps when there's no Windows

**Files:**
- Modify: `files/spark-welcome/sparkwelcome/windows.py` (`installed`), `app.py` (`self.pages`), `pages.py:83` (step n of total from `self.app.pages`), `__init__.py` + `spark-app.json` (1.4.0), `README.md`
- Test: `files/spark-welcome/tests/test_spark_welcome.py`

**Interfaces:**
- Produces: `windows.installed(state: str = drives.STATE) -> bool` — True when any entry in the drives report is mounted and has a `Windows/System32` folder (case-insensitive walk), or has a non-empty `problem` (locked or hibernated: can't tell, keep the steps), or the report is missing/unreadable (not sure: keep the steps). `App.pages: Tuple[str, ...]` = `PAGES` without `'windows'` and `'erase'` when not installed; every `PAGES` use in `app.go`/next/back/the step strip/`pages.py:83` uses `self.pages`. `--page windows` still opens it.

- [ ] **Step 1: Write the failing tests:** report with D: only (no `Windows` folder) → `installed()` False and the built app's `pages` lacks `windows`/`erase`, and "Next" from `drives` goes to `games`; report with C: holding `WINDOWS/system32` → True; report with `problem: "bitlocker"` → True; no report → True.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement** as in Interfaces (reuse `windows._walk_ci` for the case-insensitive lookup).
- [ ] **Step 4: Run** EN + FR, `langcheck.py`, and `python3 spark_welcome.py --self-test` — Expected: PASS.
- [ ] **Step 5: README**: the Windows and erase steps only show when Windows is still on the PC; note the fstab fix and the skipped system partitions. Bump to 1.4.0.
- [ ] **Step 6: Commit** `spark-welcome 1.4.0: no Windows steps on a PC without Windows`.

### Task 8: Pull request

- [ ] **Step 1:** Run each changed app's full tests once more (EN and FR).
- [ ] **Step 2:** Push `post-migration-fixes`, open a PR against `main` using the repo's template: what broke on the real migration, each fix, what's untested (RSI first install, Jagex AppImage launch on another PC), the GLib `gdbus` reproduction.
