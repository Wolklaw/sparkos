# Spark Welcome: one install list and RuneLite — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** every tick on Welcome's Games and Apps pages goes on one list that you can install from the bottom bar or the last page, and an "Old School RuneScape (RuneLite)" row adds the Jagex Launcher through Spark Games.

**Architecture:** the list lives on `App` (`App.chosen`), rows read and write it, the footer and the Done page show it. A fourth catalogue kind (`games.<slug>`) installs through a new public Spark Games flag, `--add-launcher <slug>`, which reuses Spark Games' own background job.

**Tech Stack:** Python 3, Tk, `unittest`; Spark Welcome (`files/spark-welcome`), Spark Games (`files/spark-games`).

**Spec:** `docs/superpowers/specs/2026-12-18-welcome-one-list-design.md`

## Global Constraints

- Every sentence in `strings.py`, English and French next to each other; `python3 tests/langcheck.py` passes.
- Copy: plain verbs, not corny, honest about what is installed or waiting. Nothing installs without an Install button or a yes at Close.
- Versions: Spark Welcome 1.5.0 (`sparkwelcome/__init__.py`, `spark-app.json`), Spark Games 0.4.1.
- Tests: `cd files/<app> && DISPLAY=:0 /usr/bin/python3 -m unittest <modules>` after `bash ../spark-common/vendor.sh .` (vendored files are git-ignored). Known env failure on this PC: spark-games `test_extras.WindowTests.test_settings_lists_controllers` when a gamepad is plugged in.
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. An app ticked on Apps, then installed from the Your files page's own Install button: it must leave the list (not be counted, not be queued twice). Test in Task 3.
2. Spark Games missing, or `--has-launcher` hanging: the RuneLite row shows not installed and Welcome still opens. Test in Task 2.
3. `--add-launcher` while the Stores page already runs the same launcher job: no second job, Welcome waits on the existing one. Test in Task 1.
4. A cancelled Jagex job (cancelled in Spark Games while Welcome waits): Welcome must not mark RuneLite installed. Test in Task 1.
5. The French footer at the minimum window size: "n à installer · Installer maintenant" next to Back and Next must not push Next off screen. Check in Task 3 (French test run, widths through the existing text-width checks).

---

### Task 1: Spark Games adds a launcher for another program

**Files:**
- Modify: `files/spark-games/sparkgames/jobs.py`, `files/spark-games/sparkgames/app.py` (`main`), `files/spark-games/sparkgames/__init__.py` + `spark-app.json` (0.4.1), `files/spark-games/README.md` (one paragraph: the two flags, for Spark Welcome)
- Test: `files/spark-games/tests/test_stores.py`

**Interfaces:**
- Produces: `jobs.add_launcher(slug: str, poll: float = 1.0, sleep: Callable[[float], None] = time.sleep) -> Tuple[int, str]` → `(0, '')` when the job ends `done`; `(1, message)` for `failed`/`cancelled` (message = the job's `message` key, or `'cancelled'`); `(2, 'unknown launcher')` for a slug not in `launchers.LAUNCHERS`. Reuses `job_for(f'{slug}:launcher')` when its state is in `ACTIVE`; otherwise `spawn({'kind': 'launcher', 'store': slug, 'key': f'{slug}:launcher', 'title': LAUNCHERS[slug]['name'], 'path': launchers.prefix_dir(slug)})`. Polls `read_job(id)` until the state leaves `ACTIVE`.
- Produces: CLI `spark-games --add-launcher SLUG` (exit code from `add_launcher`, message on stderr) and `spark-games --has-launcher SLUG` (exit 0 when `launchers.known(slug)` is a record, else 1; 2 for an unknown slug). Neither opens a window.

- [ ] **Step 1: Write the failing tests** in `LauncherTests`:
  - `test_add_launcher_waits_for_its_job`: patch `jobs.spawn` to write a job state `done` and return its id; `add_launcher('jagex', sleep=lambda s: None) == (0, '')`; spawn called once with `kind='launcher'`, `key='jagex:launcher'`.
  - `test_add_launcher_reuses_a_running_job`: write an active `jagex:launcher` job (state `running`), patch `jobs.spawn` to fail the test if called, make `sleep` flip that job's state to `done`; result `(0, '')`.
  - `test_add_launcher_cancelled_or_failed_is_not_added`: job ends `cancelled` → `(1, 'cancelled')`; ends `failed` with message `err_installer_bad` → `(1, 'err_installer_bad')`; `add_launcher('nope')[0] == 2`.
  - `test_has_launcher_flag`: `app.main(['--has-launcher', 'jagex'])` is 1, then after the user-copy AppImage of `test_jagex_appimage_already_in_applications_gets_a_tile` exists (with `HOME`/`SPARK_GAMES_HOME` pointing at the test home) it is 0; `'nope'` is 2.
- [ ] **Step 2: Run** `cd files/spark-games && DISPLAY=:0 /usr/bin/python3 -m unittest -k add_launcher -k has_launcher tests.test_stores` — Expected: FAIL (`add_launcher` missing, unknown arguments).
- [ ] **Step 3: Implement** `jobs.add_launcher` and the two flags in `main` (before `setup_logging()`'s window path; `--has-launcher` must not import Tk). `--has-launcher` passes the home folder the app uses (`SPARK_GAMES_HOME` or `~`) as `known(slug, base)`.
- [ ] **Step 4: Run** all Spark Games tests (`tests.test_stores tests.test_extras tests.test_spark_games tests.test_screens`) and `python3 spark_games.py --self-test` — Expected: PASS (bar the known controller env failure).
- [ ] **Step 5: Commit** `spark-games 0.4.1: --add-launcher and --has-launcher for Spark Welcome`.

### Task 2: Welcome installs `games.<slug>` entries, and the RuneLite row

**Files:**
- Modify: `files/spark-welcome/sparkwelcome/catalog.py` (`GAMES_ID`, `Entry.games`, `_entry`), `sparkwelcome/flatpak.py` (`Job.games`, `Installer(spark_games=...)`, `Installer.add(..., games='')`, `games_cmd`, `games_installed`, `_install`, no Flathub remote for games jobs), `sparkwelcome/app.py` (`install` passes `games`; the installed-state refresh adds `games_installed` for the catalogue's games entries; `retry` keeps `games`), `sparkwelcome/apps.json` (`launchers`: the RuneLite row after Steam)
- Test: `files/spark-welcome/tests/test_spark_welcome.py`

**Interfaces:**
- Produces: `catalog.GAMES_ID = re.compile(r'^games\.[a-z0-9][a-z0-9-]*$')`; an entry with `"games": "<slug>"` must have id `games.<slug>`, no `web`, no `run`; `Entry.games: str = ''`.
- Produces: `flatpak.games_cmd(slug: str, spark_games: Sequence[str] = ('spark-games',)) -> List[str]` = `[*spark_games, '--add-launcher', slug]`; `flatpak.games_installed(slugs: Sequence[str], spark_games: Sequence[str] = ('spark-games',), timeout: int = 10) -> Set[str]` → `{f'games.{s}'}` for each slug whose `--has-launcher` exits 0; a missing program or a timeout counts as not installed.
- apps.json row: `{"id": "games.jagex", "games": "jagex", "name": "Old School RuneScape (RuneLite)", "name_fr": "Old School RuneScape (RuneLite)", "by": "Jagex", "blurb": "Jagex's Linux launcher, still in beta, added through Spark Games. It installs RuneLite the first time you press Play, and signs you in with your Jagex account.", "blurb_fr": "Le lanceur Linux de Jagex, encore en bêta, ajouté par Spark Games. Il installe RuneLite la première fois que vous appuyez sur Jouer, et vous connecte avec votre compte Jagex."}`

- [ ] **Step 1: Write the failing tests:**
  - `test_games_entries`: `catalog.parse` accepts the row above (`entry.games == 'jagex'`); rejects `{"id": "games.x", "games": "y", ...}` and `{"id": "com.a.b", "games": "jagex", ...}` with `CatalogError`; the shipped `catalog.load()` has `games.jagex` in `launchers` after `com.valvesoftware.Steam`.
  - `test_games_installs_through_spark_games`: a fake `spark-games` script (like `FAKE_SPARK_RUN`) logging its args and exiting 0 for `--add-launcher jagex`, 1 for `--add-launcher fail` (printing `err_installer_bad` on stderr), 0/1 for `--has-launcher`; `Installer(['no-flatpak-here'], spark_games=[sys.executable, fake])` installs `games.jagex` → `DONE`, `games.fail` → `FAILED`; the log shows no `flatpak` call; `games_installed(['jagex'], [sys.executable, fake]) == {'games.jagex'}`.
  - `test_games_installed_without_spark_games`: `games_installed(['jagex'], ['no-such-program'])` is `set()`; with a fake that sleeps 5 s and `timeout=1` it is `set()` in under 3 s.
- [ ] **Step 2: Run** `cd files/spark-welcome && DISPLAY=:0 /usr/bin/python3 -m unittest -k games tests.test_spark_welcome` — Expected: FAIL.
- [ ] **Step 3: Implement** as in Interfaces.
- [ ] **Step 4: Run** the Welcome tests — Expected: PASS (the existing Games page test sees two rows now; adjust only counts that the new row legitimately changes).
- [ ] **Step 5: Commit** `spark-welcome: RuneLite row, installed through Spark Games`.

### Task 3: One list across pages, shown in the footer

**Files:**
- Modify: `files/spark-welcome/sparkwelcome/app.py` (`App.chosen`, `choose`, `install_chosen`, footer, `_got_installed`, `install`, `go`), `sparkwelcome/pages.py` (`AppRow`, `InstallPage`: no pinned install bar; Apps keeps "Find more in the Store" as a plain button under the list), `sparkwelcome/strings.py`
- Test: `files/spark-welcome/tests/test_spark_welcome.py` (`UITests`; replace `test_ticks_and_install_states`' use of `page.install_btn`)

**Interfaces:**
- Produces: `App.chosen: Dict[str, Entry]` (insertion order = tick order); `App.choose(entry: Entry, on: bool) -> None` (adds/removes, refreshes the footer); `App.install_chosen() -> None` (queues every chosen entry through `App.install`, empties the list); `App.footer_text() -> str` (`''` when the list is empty, else `t('list.count', n=n)`).
- Rows: `AppRow` sets its tick from `entry.id in app.chosen` when built, and calls `app.choose(entry, value)` when toggled. An entry leaves `chosen` when `install()` queues it, when `_got_installed` reports it installed, and when an `install_changed` job for it is `QUEUED`/`WORKING`/`DONE`.
- Footer: a label (`list.count`) and a WolkButton `list.install_now` left of Back, shown only while the list isn't empty and the page isn't `done`. The existing install progress line stays where it is.
- Strings (EN / FR): `list.count` "{n} to install" / "{n} à installer"; `list.install_now` "Install now" / "Installer maintenant"; `games.intro` and `apps.intro` gain one sentence: "Ticks go on one list. Install it from the bar below, now or at the end." / "Les cases cochées vont sur une seule liste. Installez-la depuis la barre du bas, maintenant ou à la fin."

- [ ] **Step 1: Write the failing tests** in `UITests`:
  - `test_ticks_follow_you_across_pages`: open on `games`, tick the Steam row; go to `apps`, tick the first row; `list(app.chosen) == ['com.valvesoftware.Steam', <that id>]`; `app.footer_text() == t('list.count', n=2)` and the Install now button is mapped; go back to `games`: the Steam row's tick is on.
  - `test_install_now_queues_the_list`: with two chosen, patch `app.installer.add` to record ids; `app.install_now_btn` invoke → both ids recorded in order, `app.chosen == {}`, footer button unmapped.
  - `test_an_app_installed_elsewhere_leaves_the_list`: tick Discord on Apps, then `app.install([discord_entry])` (what the Your files page's button does) → `'com.discordapp.Discord' not in app.chosen`; and `app._got_installed({'com.valvesoftware.Steam'})` after ticking Steam removes it.
- [ ] **Step 2: Run** `-k ticks_follow -k install_now_queues -k installed_elsewhere` — Expected: FAIL.
- [ ] **Step 3: Implement** as in Interfaces; `InstallPage.install_bar` and `ticks_changed`'s button go away (keep `ticks_changed` as a no-op hook only if rows still call it; otherwise remove it).
- [ ] **Step 4: Run** the Welcome tests in EN and `LANG=fr_CA.UTF-8`, and `langcheck.py` — Expected: PASS.
- [ ] **Step 5: Commit** `spark-welcome: one list of ticked apps, installed from the footer`.

### Task 4: The last page installs what's left, and Close asks

**Files:**
- Modify: `files/spark-welcome/sparkwelcome/pages.py` (`DonePage`), `sparkwelcome/app.py` (`close`), `sparkwelcome/strings.py`
- Test: `files/spark-welcome/tests/test_spark_welcome.py` (`UITests`)

**Interfaces:**
- Consumes: `App.chosen`, `App.install_chosen()` (Task 3).
- Produces: `DonePage.panel_state() -> str` — `'list'` (chosen not empty), `'busy'` (installer busy), `'failed'` (any job `FAILED`), `''`; the page rebuilds its top panel in `shown()` and on `App.event()`.
- Produces: `App.close_question() -> str` — `''` (no question), `'list'`, `'busy'`, `'both'`; `close()` asks through `messagebox.askyesnocancel` for `'list'`/`'both'` (Yes = install and stay, No = close without them, Cancel = stay), `askyesno` with `close.installing` for `'busy'` (unchanged). `SPARK_WELCOME_TEST` keeps skipping the questions as today unless a test patches `messagebox`.
- Strings (EN / FR):
  - `done.list.title` "Ready to install ({n})" / "Prêt à installer ({n})"
  - `done.list.install` "Install {n}" / "Installer {n}"
  - `done.list.busy` "Installing {done} of {total}. Leave this window open until it's done." / "Installation {done} sur {total}. Laissez cette fenêtre ouverte jusqu'à la fin."
  - `done.list.failed` "{name} didn't install." / "{name} ne s'est pas installé."
  - `close.list` "{n} things you ticked aren't installed. Install them now? No closes without them." / "{n} éléments cochés ne sont pas installés. Les installer maintenant ? Non ferme sans eux."
  - `close.both` = `close.list` + " Installs already running stop when Spark Welcome closes; a Jagex Launcher install carries on in Spark Games." / same in French.
  - `done.still_installing` is removed (replaced by `done.list.busy`).

- [ ] **Step 1: Write the failing tests:**
  - `test_done_lists_what_is_left`: tick Steam and Discord, go to `done`: `panel_state() == 'list'`, the panel's labels include both names and the button reads `t('done.list.install', n=2)`; footer Install now unmapped on `done`; pressing the panel button queues both (patched `installer.add`) and `panel_state()` becomes `'busy'` (patched `installer.busy` → True).
  - `test_close_with_a_list_asks`: with one chosen and `messagebox.askyesnocancel` patched to return `None` → `close()` leaves `app.closing` False; `True` → `installer.add` called, window stays; `False` → `app.closing` True. With nothing chosen, `close_question() == ''`.
- [ ] **Step 2: Run** `-k done_lists -k close_with_a_list` — Expected: FAIL.
- [ ] **Step 3: Implement** as in Interfaces; the failed line uses Retry through `App.retry`.
- [ ] **Step 4: Run** Welcome tests EN + FR, `langcheck.py`, `--self-test` — Expected: PASS.
- [ ] **Step 5: Commit** `spark-welcome: the last page installs what's left, Close asks first`.

### Task 5: Buttons that say what they do, README, version

**Files:**
- Modify: `files/spark-welcome/sparkwelcome/strings.py`, `sparkwelcome/pages.py` (Drives add button, Your files copy button counts), `sparkwelcome/__init__.py` + `spark-app.json` (1.5.0), `files/spark-welcome/README.md`
- Test: `files/spark-welcome/tests/test_spark_welcome.py`

**Interfaces:**
- Strings (EN / FR): `drives.add` "Add {n} drives" / "Ajouter {n} disques", `drives.add_one` "Add 1 drive" / "Ajouter 1 disque", `drives.add_none` "Add drives" / "Ajouter des disques"; `win.copy` "Copy {n} folders" / "Copier {n} dossiers", `win.copy_one` "Copy 1 folder" / "Copier 1 dossier", `win.copy_none` "Copy folders" / "Copier des dossiers" (the Your files folder ticks now update the button).

- [ ] **Step 1: Write the failing test** `test_buttons_name_their_action`: on the drives page with two other drives ticked the add button reads `t('drives.add', n=2)`, with one `t('drives.add_one')`; on the Your files page with a fake user of three folders (Downloads unticked by default, as today) the copy button reads `t('win.copy', n=…)` for the ticked count and changes when a tick changes.
- [ ] **Step 2: Run** it — Expected: FAIL.
- [ ] **Step 3: Implement**; README: steps 6, 7 and 10 describe the one list, the footer, the Done panel, the Close question and the RuneLite row; version 1.5.0.
- [ ] **Step 4: Run** Welcome EN + FR, `langcheck.py`, `--self-test`; Spark Games full tests once more — Expected: PASS.
- [ ] **Step 5: Commit** `spark-welcome 1.5.0: one install list, RuneLite, buttons that say what they do`.

### Task 6: Pull request

- [ ] **Step 1:** Push `welcome-one-list` and open a PR against `main` with the repo template. Say it builds on #229 (base it on `post-migration-fixes` if #229 isn't merged yet), what changed for the user, what was tested, and what wasn't (the RuneLite row end to end on a fresh install).
