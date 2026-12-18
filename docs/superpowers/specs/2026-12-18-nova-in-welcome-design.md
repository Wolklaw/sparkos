# Nova in Spark Welcome, from a public Linux release (parts 3 and 4 of 4)

2026-12-18. Wolklaw asked for Nova in Spark Welcome as "our official optional coding agent", installed from
https://github.com/Wolklaw/nova-releases, "but we need to update that one". He left who it's for to me ("Go for it")
and picked approach 1 below ("go for 1").

## Why

Nova (SuperNova, repo Wolklaw/nova-assistant, private) is Wolklaw's coding-agent desktop app: Claude Code and Google's
Antigravity in one window, with a task board, an IDE beside the conversation and a phone app. Since 2026-11-25 it runs
only on Linux and only on Claude; it is installed on this PC with `linux/install.sh --user`. SparkOS should offer it
the way it offers its other optional apps: one tick in Welcome, nothing installed unless asked.

Two things block that today:

- The public repo `nova-releases` still describes and ships the old Windows Nova 1.2.0 (local models,
  `NovaSetup.exe`, `Nova.apk`). There is no Linux download.
- Nova updates itself from the private repo (`updater.py`, `update.json` → `Wolklaw/nova-assistant`, needs a GitHub
  token). On anyone else's PC it would never update.

Part 3 (Welcome) depends on part 4 (the release), so this one design covers both.

## Who it's for (my proposal, not discussed beyond "Go for it")

Someone setting up SparkOS who writes code and has, or will get, a paid Claude plan: Wolklaw on his next PC, and
people like him. When they finish Welcome, Nova is in the menu. The first time it opens, it says plainly what is
still missing (Claude Code not installed, or not signed in) and how to fix it, instead of failing.

## Goals

- `nova-releases` gets a current Linux release that SparkOS can install and verify: a tarball and its SHA-256.
- Nova updates itself from `nova-releases` with no token, checking the SHA-256 of what it downloads.
- The SparkOS image carries a pinned Nova release as an optional app. Welcome (Apps page) and Spark Store install it
  for one user with one tick, through its own `install.sh --user`, like Spark Space or Spark Bench.
- The Welcome row says what Nova needs before anyone installs about 1 GB: a paid Claude plan and Claude Code.
- On first start without Claude Code, or signed out, Nova says what's missing and offers the fix.

## Non-goals

- A Windows Nova. The old Windows releases on `nova-releases` stay as they are; the latest release is Linux (and the
  phone app).
- A Flatpak. Nova drives `claude`, git, terminals and bubblewrap on the host; a sandbox fights all of that.
- Nova preinstalled for every user in the image. It stays optional.
- Welcome installing Claude Code or Antigravity. Nova's first start handles Claude Code; Antigravity stays optional.
- Automatic pin bumps in the SparkOS image. The pin is updated by hand when a release is worth shipping in the image.
- Changes to the phone app.

## Anti-goals (a failure even if it works)

- Anything published (a release, a repo description) without Wolklaw's OK. The release workflow makes a draft; he
  publishes it.
- Secrets or personal data in the public tarball: tokens, `auth_defaults.json.local`, `data/`, logs, chats.
- A system update or Spark Store rolling a self-updated Nova back to the image's older copy.
- Copy that hides the cost: the row must not suggest Nova works without a paid Claude plan.
- An update that downloads something it didn't verify.

## Constraints

- SparkOS: `/usr` is read-only; optional apps live as read-only sources in `/usr/share/spark-store/sources/<slug>`
  and are installed per user with the source's `install.sh --user`. Today only folders `files/spark-*` in the SparkOS
  repo become optional sources (`files/spark-store/install.sh --sources`), and Welcome only accepts slugs matching
  `spark-[a-z0-9-]+` (`switch.optional_apps`).
- `spark-store --update-spark-apps` runs at every login and reinstalls an installed optional app whose source in the
  image differs from what is installed. For a self-updating app this is a downgrade.
- Nova's installer needs Python 3.10–3.14 (SparkOS has `python3.13`), downloads Qt WebEngine and Piper into a venv
  (~1 GB in `~/.local/share/nova-app`), and has `--deps-only` for image builds (dnf).
- Nova's files to ship are listed in `ship.json` (`ship.files()`); the updater copies exactly those.
- Nova's CI (`.github/workflows/linux.yml`) already installs from a checkout in `fedora:45` as a normal user and runs
  `nova --self-test`.
- Welcome and its strings: English and French, `tests/langcheck.py`; copy rule: plain verbs, honest about what is
  available.

## Approaches

1. **The image carries a pinned Nova release; Welcome installs it as an optional app (picked by Wolklaw).** The
   SparkOS build downloads the release tarball named in a pin file, checks its SHA-256, and puts it in
   `/usr/share/spark-store/sources/nova`. Welcome and Spark Store already know how to install optional apps; Nova
   then updates itself from `nova-releases`.
2. **Welcome downloads the latest release when ticked.** Always current, but Welcome needs new download, verify and
   unpack code, and does nothing offline.
3. **Flatpak.** Rejected: the sandbox fights what Nova does on the host.

## Design

### Part 4: the release (repo nova-assistant)

1. **Tarball.** `nova-linux-<version>.tar.gz`, one top folder `nova-<version>/`, holding exactly `ship.files()` plus:
   - `spark-app.json`: `name` "SuperNova", `id` `dev.wolklaw.Nova`, `command` `nova`, `summary` / `summary_fr`, `version`,
     `"updates": "self"` (see Part 3, item 3), and the icon path.
   - a root `install.sh` that runs `linux/install.sh` with the same arguments (optional sources need it at the root).
   - the icon at the path `spark-app.json` names.
   `SHA256SUMS.txt` lists the tarball (and `Nova.apk` when attached). `version` = `version.txt`; the tag is
   `v<version>`, so public numbering jumps from 1.2.0 to Nova's real version (1.31.x or later).
2. **Install from the tarball works.** `install.sh --user` run from an unpacked tarball in a read-only folder installs
   and passes `nova --self-test`. CI tests exactly that.
3. **Updates from releases.** `update.json` becomes `{"releases": "Wolklaw/nova-releases"}`. The updater reads the
   latest published release (public API, no token), compares its tag to `version.txt`, downloads its
   `nova-linux-*.tar.gz` and `SHA256SUMS.txt`, refuses on a missing or wrong checksum, then copies `ship.files()` over
   the install as today. The old `repo`/`branch` mode stays for development installs.
4. **Publishing.** A workflow in nova-assistant, on a pushed tag `v*` (or run by hand): builds the tarball from the
   tag, runs the install test, and creates a **draft** release on `nova-releases` with the tarball and
   `SHA256SUMS.txt`, notes from the changelog. It needs a token secret that can write to `nova-releases` (Wolklaw
   creates it). Wolklaw publishes the draft.
5. **`nova-releases` itself.** README and repo description say what Nova is now (Linux coding-agent app, phone app),
   what it needs, and that the Windows version ended at 1.2.0. Changed only with Wolklaw's OK, at publish time.
6. **First start without Claude Code.** If `claude` isn't found, or isn't signed in, Nova's Code tab shows what's
   missing with a button: install Claude Code with Anthropic's official installer (run visibly in a terminal), or
   sign in (`claude auth login`). Whatever of this Nova already has is kept; the gap is filled.

### Part 3: SparkOS (repo sparkos)

1. **Pin.** `files/nova/release.json`: `version`, `url` (the release asset on `nova-releases`), `sha256`.
2. **Image build step** (`files/scripts/nova.sh`): download the pinned tarball, check the SHA-256 (fail the build if
   wrong), unpack it read-only into `/usr/share/spark-store/sources/nova`, put its `spark-app.json` and icon where
   Spark Store reads Spark apps' manifests, and run its `install.sh --deps-only` so the system libraries Nova needs are
   in the image. Nothing goes in `/usr/bin` or the menu.
3. **No rollback.** Spark Store's `--update-spark-apps` (and its Updates page) skips apps whose `spark-app.json` says
   `"updates": "self"`: they update themselves, so the image's copy is only used for the first install.
4. **Welcome.** `switch.optional_apps` accepts any lowercase slug that has `install.sh` and `spark-app.json`, not only
   `spark-*`. Nova's row sits on the Apps page under its own small heading (a coding agent isn't a Windows-replacement
   Spark app), with Welcome's own EN/FR blurb: what Nova is, that it needs a paid Claude plan (Pro or Max) and
   Claude Code, that Nova helps install Claude Code on first start, and that it downloads about 1 GB. It goes on the
   one install list like any row.
5. **Spark Store** lists Nova with the other optional apps, installs it the same way, and shows it installed.
6. **README** (Welcome, Spark Store, root) updated.

## Decided by Wolklaw after the builder check

- **Public source: OK.** The Linux release on `nova-releases` is Nova's Python source, so the code becomes readable by
  anyone. Wolklaw accepted that ("ok"). Still no secrets or personal data in it (anti-goals).
- **The name is SuperNova.** Welcome, Spark Store, `spark-app.json` (`name`), the menu entry and the window say
  "SuperNova". The repo names (`nova-assistant`, `nova-releases`), the `nova` command, the slug `nova` and the id
  `dev.wolklaw.Nova` stay as they are. The `nova-releases` README and description call it SuperNova.

## Calls made after the builder check (mine, not discussed)

- **Installed and Remove in Spark Store.** For an app with `"updates": "self"`, the Store tells it's installed from
  the menu entry its `spark-app.json` names (`desktop`: `dev.wolklaw.Nova.desktop`, which Nova's installer writes) and
  removes it with the source's `install.sh --user --uninstall`. Nova's installer doesn't have to write the Store's
  `~/.local/lib/<slug>/installed-files` manifest, which a self-update would make stale anyway.
- **No version compare.** Self-updating apps are left alone after the first install (Part 3, item 3). A user who
  never starts Nova keeps the image's version until they do.
- **Network.** Nova is the first optional app whose install downloads (pip packages and the Piper voice, about 1 GB).
  The row says so. Offline, the install fails like any other in Welcome: the installer's error on the row, Retry, and
  the installer's own cleanup (`linux/install.sh` must leave nothing half-installed; check, and fix if it doesn't).
- **Order of work.** Nova's PR first (tarball, install test, updater, draft-release workflow). Wolklaw publishes a
  release. SparkOS's PR pins that published asset; while it's being built, its tests use a locally built tarball.
  SparkOS's PR isn't merged with a placeholder pin.
- **Recognising an external optional app.** `files/nova/release.json` (the pin) marks Nova as an optional app whose
  source comes from a release, not from a `files/spark-*` folder. Spark Store's `--sources`, `--optional`, manifest
  copy and self-test learn that kind; `files/scripts/nova.sh` unpacks it. Other build scripts already call dnf, so
  `install.sh --deps-only` in the build is fine.
- **Updates channel.** The updater uses the latest published release (`/releases/latest`: drafts and prereleases are
  skipped). It checks the tarball's SHA-256 against `SHA256SUMS.txt` before unpacking. Both come from the same GitHub
  release over HTTPS; that trust is accepted, like any GitHub download.
- **Wolklaw's own install.** After the change, Nova follows releases. A local `~/.config/nova/update.json`, when
  present, overrides the shipped one, so Wolklaw can keep his install on the private repo's `main`.
- **Package changes in an update.** When an update changes `linux/requirements.txt` or `linux/voice.json`, the updater
  runs the installer's venv/voice step before switching code. If that fails, the old version stays and Nova says why.
- **First start without Claude Code.** On SparkOS the install button runs `sparkos-dev-setup --claude` in a terminal
  (SparkOS's existing helper, which Nova's message already names); elsewhere Anthropic's official installer. Sign in
  runs `claude auth login` in a terminal. `claude_code.py` already detects both cases and explains them in text; the
  work is turning that into a panel with buttons.
- **Size.** The Welcome and Store copy use the measured install size, not a guess.

## Left to the builder

- The tarball build script's language and where it lives in nova-assistant.
- Whether the updater also reinstalls the venv's packages when `linux/requirements.txt` or `linux/voice.json` change
  in an update (check what happens today; if nothing, handle it, since a release may add a package).
- Exact Welcome strings within the anti-goals; the heading's name.
- How the build step and Spark Store's `--sources` / `--optional` / self-test learn about an optional app that isn't a
  `files/spark-*` folder.
