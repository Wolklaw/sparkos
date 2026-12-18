# SuperNova in Spark Welcome, from a public Linux release: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** SuperNova ships as a verified Linux tarball on `Wolklaw/nova-releases`, updates itself from there, helps a new user get Claude Code, and SparkOS offers it as an optional app in Welcome and Spark Store.

**Architecture:** Nova repo: a Python release builder (`linux/release.py`) makes the tarball and `SHA256SUMS.txt`; the updater gains a "releases" mode (public API, SHA-256 checked, tar unpack, package refresh); a tag workflow builds, install-tests and drafts the release; a small `claude_setup.py` + Code-tab panel handles a missing or signed-out Claude Code. SparkOS repo: a pin file and build step put the tarball's contents in the optional-sources folder; Welcome accepts non-`spark-*` slugs and shows SuperNova under its own heading; Spark Store leaves `"updates": "self"` apps alone.

**Tech Stack:** Python 3.13 (stdlib only for the builder/updater), pytest + node tests (Nova), unittest + Tk (Spark apps), bash build scripts, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-18-nova-in-welcome-design.md` (this worktree).

**Repos and worktrees:**
- Nova: `/var/mnt/d/Personal Projects/JARVIS/.worktrees/supernova-release`, branch `supernova-release` from `origin/main` (92e5f16). The main checkout has someone's uncommitted work: never touch it.
- SparkOS: `/var/mnt/d/Personal Projects/WolkOS/.worktrees/nova-in-welcome`, branch `nova-in-welcome` (from `welcome-one-list`, PR #230).

## Global Constraints

- Name users see: "SuperNova". Unchanged: repo names, command `nova`, slug `nova`, id `dev.wolklaw.Nova`.
- Tarball `nova-linux-<version>.tar.gz`, one top folder `nova-<version>/`; `version` = `version.txt`; tag `v<version>`; checksums in `SHA256SUMS.txt` (`sha256sum` format).
- Tarball holds exactly `ship.files()` + `spark-app.json` + root `install.sh` (+ the icon, which `ship.files()` already includes as `ui/nova.png`). No `data/`, tokens, `auth_defaults.json.local`, logs.
- `update.json` shipped: `{"releases": "Wolklaw/nova-releases"}`. `~/.config/nova/update.json` (plat.CONFIG_DIR) overrides it. Releases mode sends no token; uses `/releases/latest`.
- No download is used before its SHA-256 matches.
- The release workflow only makes a **draft**; Wolklaw publishes. Nothing is published or pushed to `nova-releases` by me.
- Measured install size: 1,039,488 KB (`du -sk ~/.local/share/nova-app`, 2026-12-18) → `installed_size_kb: 1039488`, copy says "about 1 GB".
- Welcome copy must say: paid Claude plan (Pro or Max), Claude Code needed, SuperNova helps install it on first start, downloads about 1 GB. EN + FR, `tests/langcheck.py` passes. Plain verbs.
- Drives: all work under `/var/mnt/d`.

## Review Focus

1. **A truncated or tampered download** (wrong checksum, checksum file missing the tarball's name): the updater refuses and the install is untouched. → Task N2 tests `test_apply_refuses_wrong_checksum`, `test_apply_refuses_when_sums_lack_the_tarball`.
2. **A tarball with `../` or absolute member paths or symlinks out of the stage**: refused before extraction. → Task N2 `test_unpack_refuses_unsafe_member`.
3. **Offline / failed first install from Welcome**: `install.sh --user` fails after the app copy; nothing half-installed is left (no `nova` command, no menu entry, no `nova-app` folder on a fresh install). → Task N1 `linux.yml` step "a failed fresh install leaves nothing".
4. **Store or login update rolling a self-updated SuperNova back**: `--update-spark-apps` and the Updates page skip `"updates": "self"` even if `~/.local/lib/nova` exists. → Task S1 `test_self_updating_app_is_never_outdated`.
5. **A user's override `update.json` that is broken JSON**: falls back to the shipped one, doesn't crash at start. → Task N2 `test_config_override_broken_falls_back`.

---

## Nova repo

### Task N1: Release tarball, root install.sh, spark-app.json, install-from-tarball CI, clean failed install

**Files:**
- Create: `linux/release.py`, `tests/test_release.py`
- Modify: `linux/install.sh` (cleanup on a failed fresh install), `.github/workflows/linux.yml` (install from the built tarball, read-only; failed-install check; size check)

**Interfaces:**
- Produces: `linux/release.py`:
  - `INSTALLED_SIZE_KB = 1039488`
  - `manifest(root: Path) -> dict` → `{"id": "dev.wolklaw.Nova", "slug": "nova", "command": "nova", "name": "SuperNova", "summary": ..., "summary_fr": ..., "version": <version.txt>, "installed_size_kb": INSTALLED_SIZE_KB, "desktop": "dev.wolklaw.Nova.desktop", "icon": "ui/nova.png", "updates": "self", "author": "Wolklaw", "license": "Proprietary", "source": "https://github.com/Wolklaw/nova-releases"}`
  - `ROOT_INSTALL: str` — `#!/bin/sh` + `exec bash "$(dirname "$0")/linux/install.sh" "$@"`
  - `build(root: Path, out: Path) -> Path` — writes `out/nova-linux-<v>.tar.gz` (members sorted, mtime from `git log -1 --format=%ct` if available else 0, uid/gid 0, mode 0644/0755 for install.sh files) and `out/SHA256SUMS.txt`; returns the tarball path.
  - CLI: `python3 linux/release.py OUT_DIR` prints the tarball path.

- [ ] **Step 1: Tests** in `tests/test_release.py`: `test_tarball_has_one_top_folder_named_by_version`, `test_tarball_holds_ship_files_plus_manifest_and_root_install` (set equals `{f"nova-{v}/{p}" for p in ship.files(root)} | {…/spark-app.json, …/install.sh}`), `test_manifest_says_supernova_and_updates_self`, `test_sums_file_matches_tarball` (hashlib), `test_no_private_files` (no member under `data/`, none named `auth_defaults.json.local`, `update_token.txt`, `*.log`), `test_root_install_runs_linux_installer`.
- [ ] **Step 2:** `python -m pytest tests/test_release.py -q` → FAIL (no module).
- [ ] **Step 3:** Implement `linux/release.py` (stdlib `tarfile`, `hashlib`, imports `ship` from root).
- [ ] **Step 4:** Same command → PASS; full `python -m pytest tests -q` → PASS.
- [ ] **Step 5:** `linux/install.sh`: when `$BIN/nova` and `$PREFIX/app` did not exist before (fresh install), `trap` on ERR/EXIT-with-failure removes `$PREFIX`, `$BIN/nova`, `$APPS/$APP_ID.desktop`, `$ICONS/$APP_ID.png`, and prints "Nothing was left installed." Reinstalls keep today's behaviour.
- [ ] **Step 6:** `linux.yml`: build the tarball (`python3 linux/release.py /tmp/dist`), unpack it to `/opt/nova-src` read-only (`chmod -R a-w`), install as `tester` from there with `bash /opt/nova-src/nova-*/install.sh --user`; after the self-test, fail if `du -sk ~/.local/share/nova-app` > 1.5 × `INSTALLED_SIZE_KB`; a second user `tester2` with a PATH-less `python3.13` blocked pip (`PIP_INDEX_URL=http://127.0.0.1:9/`) runs the install, it must fail and leave none of `~/.local/bin/nova`, `~/.local/share/nova-app`, the .desktop.
- [ ] **Step 7:** Locally: `python3 linux/release.py /var/mnt/d/tmp/nova-dist` then unpack, `chmod -R a-w`, `bash …/install.sh --user --prefix /var/mnt/d/tmp/nova-prefix --no-test` is NOT run against the real home (would replace Wolklaw's install) — instead run the failed-fresh-install check with `HOME=/var/mnt/d/tmp/nova-home` and a dead `PIP_INDEX_URL`. Expected: non-zero exit, "Nothing was left installed.", none of the four paths exist.
- [ ] **Step 8:** Commit `release: Linux tarball with spark-app.json and root install.sh; a failed fresh install leaves nothing; CI installs from the tarball`.

### Task N2: Updater follows releases, checks SHA-256, refreshes packages

**Files:**
- Modify: `updater.py`, `update.json`
- Create: `tests/test_updater_releases.py`

**Interfaces:**
- Consumes: N1's tarball layout and `SHA256SUMS.txt`.
- Produces (in `updater.py`):
  - `USER_CONFIG = plat.CONFIG_DIR / "update.json"`; `_config() -> dict` reads `USER_CONFIG` first if it parses to a dict, else `CONFIG`.
  - `_public(url: str) -> bytes` (no Authorization header, follows redirects, `TIMEOUT` 30 for assets).
  - `_latest(repo: str) -> dict` — `GET /repos/{repo}/releases/latest`, returns `{"version": tag without leading "v", "tarball": url, "sums": url, "name": asset name}`; raises `RuntimeError` naming what's missing.
  - `_expected_sha(sums: str, name: str) -> str | None`
  - `_unpack_tar(blob: bytes, stage: Path) -> Path` — refuses members that are absolute, contain `..`, or are links/devices; returns the single top folder.
  - `_refresh_packages(src: Path) -> None` — if `linux/requirements.txt` differs from ROOT's: `sys.executable -m pip install -r <src>/linux/requirements.txt` (only when `sys.prefix != sys.base_prefix`); if `linux/voice.json` differs: run `<src>/linux/fetch.py voice ROOT/voices ROOT.parent/downloads`. Raises `RuntimeError("couldn't update the packages: …")` on failure, before any code is copied.
  - `check()` and `apply()` branch on `cfg.get("releases")`; repo/branch mode unchanged.

- [ ] **Step 1: Tests** (monkeypatch `updater._public` / `updater._request`, `tmp_path` as ROOT via monkeypatching `updater.ROOT`, `CONFIG`, `USER_CONFIG`, `VERSION_FILE`, and `ship.copy` seeing a real built tarball from `linux/release.py`): `test_check_reads_latest_release_tag`, `test_check_sends_no_token_in_releases_mode`, `test_apply_installs_verified_tarball`, `test_apply_refuses_wrong_checksum`, `test_apply_refuses_when_sums_lack_the_tarball`, `test_unpack_refuses_unsafe_member` (a `../x` member and a symlink member), `test_config_override_wins`, `test_config_override_broken_falls_back`, `test_package_failure_keeps_old_version` (`_refresh_packages` raising → version.txt unchanged), `test_repo_branch_mode_unchanged` (existing zipball path still used when `repo` is set).
- [ ] **Step 2:** `python -m pytest tests/test_updater_releases.py -q` → FAIL.
- [ ] **Step 3:** Implement; `update.json` → `{"releases": "Wolklaw/nova-releases"}`. Error text in `check()` for releases mode: 404 → "no published release yet".
- [ ] **Step 4:** PASS; full suite PASS (existing `test_core` updater tests included).
- [ ] **Step 5:** Write Wolklaw's own override so his install keeps following `main`: `~/.config/nova/update.json` = `{"repo": "Wolklaw/nova-assistant", "branch": "main"}` (only if absent). README's update section says how the override works.
- [ ] **Step 6:** Commit `updater: follow nova-releases (latest release, SHA-256 checked, packages refreshed first); local override`.

### Task N3: Draft-release workflow

**Files:**
- Create: `.github/workflows/release.yml`

**Interfaces:**
- Consumes: N1's `linux/release.py`, the install test steps of `linux.yml`.
- Produces: on tag `v*` or `workflow_dispatch` (input `tag`): job `build` (checkout the tag, check `v$(cat version.txt)` == tag, build to `dist/`, upload artifact); job `install-test` (fedora:45, same steps as linux.yml's tarball install); job `draft` (needs both; `gh release create "$TAG" dist/* --repo Wolklaw/nova-releases --draft --title "SuperNova $VERSION" --notes-file notes.md`, `GH_TOKEN: ${{ secrets.NOVA_RELEASES_TOKEN }}`; fails with a clear message if the secret is empty; if a release with the tag exists, `gh release upload --clobber` to the draft instead, and refuses if it's already published). Notes: the README's "What's new" section for this version if present, else "SuperNova $VERSION for Linux. Install: …".

- [ ] **Step 1:** Write the workflow. Check: `python3 -c "import yaml…"` isn't available everywhere; use `actionlint` if installed, else `python3 -c 'import json,sys'`-free check with `gh workflow view` after push. Locally: run the `build` job's shell lines by hand (`python3 linux/release.py dist && sha256sum -c dist/SHA256SUMS.txt` from `dist`). Expected: `OK`.
- [ ] **Step 2:** Commit `release workflow: draft a release on nova-releases from a v* tag`.

### Task N4: First start without Claude Code: panel with buttons

**Files:**
- Create: `claude_setup.py`, `tests/test_claude_setup.py`, `ui/js/code/setup.js`, `tests/js/setup.test.mjs`
- Modify: `app.py` (two routes), `ui/js/code/pane.js` (`ccHello` shows the panel), CSS where `#codeHello` is styled.

**Interfaces:**
- Consumes: `claude_code.find_claude(env)`, `claude_code.signed_in(exe, env, cwd)`, `claude_code.login_command(exe, env)`, `claude_code.INSTALL`.
- Produces:
  - `claude_setup.state(env: dict | None = None) -> dict` → `{"state": "ready"|"missing"|"signed_out"|"unknown", "sparkos": bool, "install": str, "login": str}`. `sparkos` = `shutil.which("sparkos-dev-setup")` found; `install` = `"sparkos-dev-setup --claude"` on SparkOS else `claude_code.INSTALL`; `signed_in(...) is None` → `"unknown"` (no panel).
  - `claude_setup.terminal_argv(command: str, which=shutil.which) -> list[str] | None` — first found of `xdg-terminal-exec`, `ptyxis --`, `konsole -e`, `gnome-terminal --`, `x-terminal-emulator -e`, running `sh -c '<command>; echo; printf "Press Enter to close. "; read _'`.
  - `claude_setup.run(action: str, env=None, launch=subprocess.Popen) -> dict` → `{"ok": True, "command": cmd}` or `{"error": "No terminal found. Run this yourself: <cmd>", "command": cmd}`; unknown action → `ValueError`.
  - `GET /api/claude/setup` → `state()`; `POST /api/claude/setup {"action": "install"|"login"}` → `run()` (400 on a bad action). Local only (not the phone's `RemoteHandler`).
  - `ui/js/code/setup.js`: `export function setupView(st) -> null | {title, text, buttons: [{label, action}]}` (`action` ∈ `"install"`, `"login"`, `"check"`), `export async function showSetup(box)` (fetch, render into `box`, wire buttons; "check" re-fetches).
- Copy (exact):
  - missing: title "Claude Code isn't installed", text "SuperNova's Code tab runs on Claude Code, which needs a paid Claude plan (Pro or Max). Install it, then sign in." (+ on SparkOS: " Install runs sparkos-dev-setup --claude in a terminal."), buttons "Install Claude Code", "Check again".
  - signed_out: title "Claude Code isn't signed in", text "Sign in with the Claude account that has your plan. It opens your browser.", buttons "Sign in", "Check again".

- [ ] **Step 1: Tests** `tests/test_claude_setup.py`: `test_missing_when_claude_not_found`, `test_signed_out`, `test_unknown_shows_no_panel_state`, `test_install_command_uses_sparkos_helper_when_present`, `test_install_command_is_official_installer_elsewhere`, `test_terminal_argv_prefers_xdg_terminal_exec`, `test_run_without_terminal_returns_command_to_copy`, `test_run_rejects_unknown_action`. `tests/js/setup.test.mjs`: ready → null; missing → buttons `["install","check"]`; signed_out → `["login","check"]`; unknown → null.
- [ ] **Step 2:** Run both (`python -m pytest tests/test_claude_setup.py -q`, `node --test tests/js/setup.test.mjs`) → FAIL.
- [ ] **Step 3:** Implement module, routes, `setup.js`; `ccHello()` appends a `div#codeSetup` before the hello text and calls `showSetup` on it.
- [ ] **Step 4:** Both PASS; full pytest and `node --test tests/js` PASS.
- [ ] **Step 5:** Look at it: start the worktree's Nova with `NOVA_CONFIG_DIR`/`NOVA_DATA_DIR` in `/var/mnt/d/tmp/nova-try` and a PATH without `claude`, screenshot the Code tab's empty state. Expected: the panel with "Install Claude Code".
- [ ] **Step 6:** Commit `Code tab: say what's missing when Claude Code isn't installed or signed in, with buttons`.

### Task N5: Version, README, PR

- [ ] Bump `version.txt` to 1.32.0 (new features). README: Linux install from the release tarball, updates from nova-releases, the override. Full suites pass. Push branch, open PR against `main` with the token-secret instructions (`NOVA_RELEASES_TOKEN`: fine-grained, repo `Wolklaw/nova-releases`, Contents read/write) and the publish steps. Also draft (not push) the `nova-releases` README text in the PR body for Wolklaw's OK.

---

## SparkOS repo

### Task S1: Spark Store leaves self-updating apps alone

**Files:** Modify `files/spark-store/sparkstore/sparkapps.py` (`SparkApp.updates: str = ''`, `parse()` reads `"updates"`, `outdated()` returns False when `app.updates == 'self'`), `files/spark-store/tests/test_spark_store.py`.

- [ ] Tests: `test_self_updating_app_is_never_outdated` (lib dir present and different from source → still False), `test_parse_reads_updates`, `test_update_spark_apps_skips_self_updating` (cli `update_spark_apps` doesn't call the installer). RED → implement → GREEN; Store suite green. Commit.

### Task S2: Welcome: any lowercase slug, SuperNova under its own heading

**Files:** Modify `files/spark-welcome/sparkwelcome/switch.py` (regex `[a-z0-9][a-z0-9-]*`; `who` from `meta.get('author')` else 'SparkOS'; Entry gets `kind = 'spark' if slug.startswith('spark-') else 'agent'`), `pages.py` (`AppsPage.build`: spark rows under `apps.spark`, then `kind == 'agent'` rows under `apps.agent` + `apps.agent.intro`), `strings.py` (EN/FR), tests.

**Interfaces:** `Entry.kind: str` (default `'spark'`).

- Strings (exact):
  - `apps.agent`: "Coding agent" / "Agent de programmation"
  - `apps.agent.intro`: "SuperNova runs Claude Code and Antigravity in one window, with a task board and an editor. It needs a paid Claude plan (Pro or Max) and Claude Code; SuperNova helps you install Claude Code the first time it opens. Installing it downloads about 1 GB." / "SuperNova fait tourner Claude Code et Antigravity dans une seule fenêtre, avec un tableau des tâches et un éditeur. Il faut un abonnement Claude payant (Pro ou Max) et Claude Code ; SuperNova vous aide à installer Claude Code à sa première ouverture. L'installation télécharge environ 1 Go."
- [ ] Tests: `test_optional_apps_accepts_nova_slug`, `test_optional_apps_rejects_bad_slug` (`Nova`, `.hidden`, `a/b`), `test_apps_page_puts_nova_under_its_own_heading` (EN and FR runs), langcheck. RED → implement → GREEN (96+ tests, EN and FR). Commit.

### Task S3: Pin and build step

**Files:** Create `files/nova/release.json`, `files/scripts/nova.sh`. Modify `Containerfile` (run `nova.sh` after `spark-store.sh` in the run-scripts list), `.github/workflows/spark-store.yml` or `build.yml` (a job that runs `nova.sh` against a locally built tarball via `NOVA_TARBALL=<path>`).

**Interfaces:**
- `files/nova/release.json`: `{"version": "<v>", "url": "https://github.com/Wolklaw/nova-releases/releases/download/v<v>/nova-linux-<v>.tar.gz", "sha256": "<hex>"}` — filled only from the published release (Task S5).
- `files/scripts/nova.sh`: env `NOVA_TARBALL` (a local file, tests) else download `url` with `curl -fsSL --retry 3`; `sha256sum -c` against the pin (fail the build on mismatch); refuse members with `..`/absolute paths (`tar -tzf` check); unpack into a temp dir, move `nova-<v>/` to `/usr/share/spark-store/sources/nova` (`chmod -R u=rwX,go=rX`, install.sh 0755); `install -Dm0644` its `spark-app.json` and `ui/nova.png` to `/usr/lib/spark-store/spark-apps/nova/{spark-app.json,icon.png}`; `bash …/install.sh --deps-only`; checks: `test ! -e /usr/bin/nova`, no `dev.wolklaw.Nova.desktop` under `/usr/share/applications`, `grep -q '"updates": "self"'`.
- [ ] Test locally in a `fedora:45` podman container (data dirs on D: `CONTAINERS_STORAGE`/`--root` not needed if podman's storage is already on D; check first, else skip and rely on CI) with `NOVA_TARBALL` from N1 and a pin whose sha256 is the local tarball's; a second run with a wrong sha256 must fail with "checksum". Commit.

### Task S4: READMEs and versions

- [ ] Welcome README (SuperNova row, what it needs), Spark Store README (`"updates": "self"`), root README (optional apps list). Welcome version 1.6.0, Store version bump (minor). langcheck + all suites. Commit.

### Task S5: Pin the published release, PR (after Wolklaw publishes)

- [ ] When `gh release view --repo Wolklaw/nova-releases --json tagName,assets` shows the published Linux release: fill `files/nova/release.json` from its `SHA256SUMS.txt`, run `nova.sh` against the real URL in a container, commit, push, open the PR against `post-migration-fixes` (or `main` if #229/#230 are merged). Until then the branch stays unpushed-or-draft and the pin file holds no placeholder in a merged state.
