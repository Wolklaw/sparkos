# Spark Welcome: one list of things to install, and RuneLite (part 2 of 4)

2026-12-18. Approved in conversation with Wolklaw ("B", then "Go for it").

## Why

Moving his own PC to SparkOS, Wolklaw found Spark Welcome "makes you check things, but doesn't make it clear you
don't install it all at the end". Today the Games and Apps pages each have their own "Install ticked (n)" button
pinned under the list. Ticking alone does nothing, pressing Next doesn't install, and the Done page never mentions
ticks left behind. Someone who ticks Steam on Games and Discord on Apps, then walks to Done, reasonably expects both to
install, and neither does. He also wants Welcome to suggest RuneLite.

Part 3 (Nova in Welcome as the official optional coding agent) and part 4 (a current Nova Linux release on the
public Wolklaw/nova-releases) are separate designs. Nova will be one more row in this list, so this design must
make adding a row easy.

## Goals

- A tick means "install this". Every tick, on any install page, lands in one list that follows you through the steps.
- You can always see how many things are waiting and install them right away, from any page.
- The last step lists everything still ticked and installs it with one button. Nothing is lost by walking past a page.
- Closing Welcome with ticks that were never installed asks first.
- Old School RuneScape players are told how to get RuneLite on SparkOS, and can get it with one tick.

## Non-goals

- Changing what the Drives page ("Add") and the Your files page ("Copy") do. They aren't installs: one asks for the
  password and writes `/etc/fstab`, the other copies files from Windows. They keep their own buttons.
- Nova (part 3). The catalogue of apps offered (`apps.json`) stays as it is, apart from the RuneLite row.
- Installing in parallel. Installs still run one at a time in the background.

## Anti-goals (a failure even if it works)

- Anything installing without the user asking for it. Ticking stays a choice; installs start only from an Install
  button. Nothing installs at Close without a yes.
- Copy that over-promises: no "everything is set up" while installs are waiting or failed.

## Constraints

- Spark Welcome is Tk (`app.py`, `pages.py`); house style through `shared_widgets` (WolkButton, Tick, Toggle).
  Every sentence in `strings.py`, English and French; `tests/langcheck.py` must pass.
- Pages are built lazily on first visit, so ticks can't live only in page widgets.
- Installs go through `flatpak.Installer` (kinds today: Flathub app, Spark Run app `run`, optional Spark app `source`).
- Spark Games is part of the image. Its installs are background jobs started with `spark_games.py --job JSON`
  (`jobs.spawn` / `jobs.run_job`); the Jagex Launcher is native since part 1 (no Wine, no umu needed).

## Approaches

**When ticked things install**

- A. Install per page, made obvious: keep each page's button, stop on Next when something is ticked but not
  installed. Smallest change, but still two separate install steps, and the stop on Next is a nag.
- **B. One list across pages (picked by Wolklaw).** Ticks carry across pages, the bottom bar always shows
  "n to install · Install now", the last step lists what's left with one Install button.

**RuneLite**

- Flathub RuneLite (`net.runelite.RuneLite`): rejected. On its own it can't sign in to a Jagex account, which is
  how most players sign in now; on Linux that goes through Jagex's launcher.
- **Jagex Launcher through Spark Games (picked, my proposal, not objected to).** Jagex's Linux launcher installs
  RuneLite itself on first Play (Jagex's Linux beta FAQ). Part 1 made it a native launcher in Spark Games. The row reads
  "Old School RuneScape (RuneLite)" and ticking it adds the Jagex Launcher.
- Bolt (third-party launcher on Flathub): rejected, SparkOS prefers first-party parts (same reason as part 1).

## Design

1. **The list lives in the App.** `App.chosen` holds what's ticked and not yet installed, keyed by entry id, in
   tick order. Every install row reads its tick from it when built and writes to it when toggled, so a page built
   later, or built again, shows the same ticks. An entry leaves the list when its install is queued.
2. **Install rows.** The Games and Apps pages lose their own pinned "Install ticked" bars. Rows look as today
   (tick, name, whose app, blurb, state badge). An installed or installing row can't be ticked, as today.
3. **Bottom bar.** Between Back and Next the bar shows, only when the list isn't empty, "3 to install" and an
   "Install now" button. Install now queues everything in the list. While installs run, the bar shows the existing
   progress line instead (what's installing, n of m); ticking more while installs run adds to the queue when Install
   now is pressed again.

   ```
   [ Back ]          3 to install · [ INSTALL NOW ]          [ Next: Apps ]
   ```
4. **Last step (Done).** At the top, when the list isn't empty, a panel "Ready to install (3)" names each entry and
   has one "Install 3" button. When it's empty but installs are running or failed, the panel says so (installing
   n of m; or which failed, with Retry), replacing today's `done.still_installing` line. When nothing was ticked
   and nothing is installing, no panel.
5. **Closing.** Close with a non-empty list asks: "3 things you ticked aren't installed. Install them now, or close
   without them?" with Install / Close / Cancel. Install queues them and keeps the window open. The existing
   question when installs are still running stays.
6. **RuneLite row.** On the Games page, under Steam, a row "Old School RuneScape (RuneLite)" by Jagex, blurb:
   Jagex's Linux launcher (in beta), added through Spark Games; it installs RuneLite the first time you press Play.
   Ticking it adds the Jagex Launcher. It's in `apps.json` (`launchers`) with a new kind, `"games": "jagex"`.
   - New `flatpak.Installer` kind `games`: runs `spark-games --add-launcher jagex` and waits for it.
   - New public Spark Games flag `--add-launcher <slug>`: starts the same job the Stores page's Add button starts
     and waits for it; exit 0 when the launcher was added, 1 with the job's message on stderr otherwise. Because it's
     the same job, Spark Games' own Stores page shows the progress and the result too.
   - The row shows as installed when Spark Games already has the launcher (`launchers.known('jagex')`, through
     `spark-games --has-launcher jagex`, exit 0/1, so Welcome doesn't import Spark Games' code).
7. **Copy.** The Games and Apps intros say ticks go on one list you can install from the bar or at the end. The
   Drives and Your files buttons say exactly what they do ("Add 2 drives", "Copy 3 folders"), so they don't read as
   part of the list. README step list updated.

## Calls made after the builder check (mine, not discussed)

- **The Jagex job is Spark Games' own.** `--add-launcher jagex` reuses a queued or running `jagex:launcher` job
  (same key) instead of starting a second one, then waits for it. It starts the job detached (`jobs.spawn`) and polls
  its state, so the install belongs to Spark Games: closing Welcome doesn't stop it, and Spark Games' Stores page
  shows how it ends. Exit 0 only when the job ends `done`; `cancelled` and `failed` exit 1.
- **Close asks once.** One question covers both cases: ticked-not-installed ("Install them now, or close without
  them?") and, when installs are running, that Flathub installs stop if Welcome closes (a Jagex install carries on in
  Spark Games).
- **The list only counts what's still to do.** An entry that becomes installed some other way (Flathub, Spark Games,
  the Your files page's Install buttons) drops out of the list at the next installed-state refresh; one that's queued
  drops out when queued. The count, the Done panel and the Close question use the list as it is then.
- **The Your files page's per-program Install buttons stay immediate.** They're an explicit click on one program,
  not ticks; they don't join the list.
- **On the Done page the bar's "Install now" hides**; the panel's "Install n" is the one control there.
- **The RuneLite row's id is `games.jagex`.** The catalogue learns a fourth id kind next to Flathub ids, `run.x` and
  `web.x`, added without changing the others, so other users of `catalog.py` (the Spark Portal) are unaffected unless
  they want it. Installed state for `games.*` comes from `spark-games --has-launcher <slug>` with a short timeout,
  asked in the same background refresh as `flatpak list`; on a timeout or a missing Spark Games, the row shows as not
  installed.

## Left to the builder

- Widget layout and sizes in the bottom bar (house style; must fit French at the minimum window width).
- How `--add-launcher` waits for the job (call `jobs.run_job` in-process vs spawn and poll); either is fine as long as
  Spark Games' Stores page sees the same job state.
- Exact strings, within the anti-goals.
