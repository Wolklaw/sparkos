# Spark Connect: see and control a desktop (second part)

Read [README.md](README.md) and [spark-connect.md](spark-connect.md) first. This adds remote screen
and control to Spark Connect for machines that have a desktop. The home servers (Ubuntu, no screen,
no keyboard) don't get it: their machine view stays as it is.

**Rewritten 2026-11-30.** The first version of this brief relied on KDE's RDP server. KDE left the
image on 2026-11-26; the screen share is now Spark's own `spark-rdp`, and this brief describes that.
What was built is in `files/system/usr/bin/spark-share` and `files/spark-compositor/spark-rdp/`.

## What the owner asked for (2026-11-23)

> Let me take remote control if needed, like see the desktop, through an approval if needed (with a
> sudo override), except for my Ubuntu home servers since they don't have keyboards.

So:

1. From a machine's view in Spark Connect, **Take control** (see-only does not exist, below).
2. **Approval:** the person at that machine gets a prompt and decides. Nothing is shown until they
   accept.
3. **Sudo override:** when nobody is there to accept (or nobody is logged in to answer), the owner
   can skip the prompt by proving admin rights on that machine with `sudo`.
4. Only machines marked as having a desktop.

## How it works

Nothing new listens on the network. The server is `spark-rdp` (`/usr/libexec/spark-rdp`, source in
`files/spark-compositor/spark-rdp/`): FreeRDP's shadow server, which does the RDP side (TLS, NLA
sign-in, codecs), with a backend written for the Spark compositor. The picture comes from the
compositor through `wlr-screencopy`; the mouse and the keyboard go back through the compositor's
`wlr-virtual-pointer` and `virtual-keyboard` protocols. It reads one output (the main one unless
told otherwise) and nothing else, and it serves only the Spark session. The viewer is FreeRDP's
client (`sdl-freerdp` or `xfreerdp`) on SparkOS, `mstsc` on Windows.

1. Spark Connect runs `ssh <host> spark-share request --control --from "<this PC's name>"`
   on the target (same SSH rules as part one: `BatchMode`, strict host keys, the owner's own key).
2. `spark-share` (on the target, see below) finds the active graphical session and shows the
   **approval prompt** in it: "<Owner> wants to see and control this screen", from which PC, with
   **Allow** and **Deny**. No answer in 30 seconds counts as Deny. A locked screen or no one logged
   in counts as no answer.
3. On Allow, `spark-share` makes a one-time user name, a one-time password and a fresh temporary
   certificate, and starts `spark-rdp DIR PORT 127.0.0.1` in that session, on a free port. The user
   and the password go to `spark-rdp` on **standard input**, one per line, so they never appear on a
   command line or in the process list; `spark-rdp` turns them into a private SAM file (mode 0600)
   for NLA. `spark-share` then prints one JSON line back over SSH: port, user, password, certificate
   fingerprint.
4. Spark Connect forwards a local port to it over the same SSH connection (`-L`, on `127.0.0.1`
   only) and opens the viewer: on SparkOS, `sdl-freerdp` (or `xfreerdp`) with `/from-stdin` for the
   credentials (never on the command line) and `/cert:fingerprint:sha256:<fp>` so only that server
   is accepted; on Windows, `mstsc`, with the credentials stored by `cmdkey` for that one connection
   and deleted when it ends.
5. **While the screen is shared, the target shows a banner** that can't be hidden: "Your screen is
   being shared with <Owner> (seen and controlled)" with a **Stop** button. Stop, closing the
   viewer, the SSH connection dropping, `spark-rdp` exiting, or `spark-share stop TOKEN` ends the
   share within a few seconds. Sessions also end after 2 hours. The credentials and the certificate
   go with it.

There is no desktop portal in the way. KDE's version had its own "Allow remote control?" dialog that
nobody could answer on an unattended machine; here the compositor is Spark's, and the only gate is
`spark-share`'s prompt, which we control.

### The sudo override

`spark-share request --no-ask` skips the prompt, and **only works as root** (it checks its effective
user and refuses otherwise). Spark Connect's **Take control without asking…** runs it through
`sudo -n`, like the restart button in part one: if sudo wants a password, nothing runs, and Spark
Connect opens a terminal with `ssh -t <host> sudo spark-share request --no-ask ...` typed for the
owner to run, then connects when that prints its JSON line. It never asks for, types or stores a
password.

Running as root also lets `spark-share` reach a session that belongs to **another user** than the
SSH login: it finds the session with `loginctl`, then starts the banner, the prompt and `spark-rdp`
as that user, with that user's Wayland socket and runtime directory. Without root, it can only share
the login user's own session; asking for anyone else's says so.

The banner shows on an override too. On an empty machine it costs nothing, and on a machine with
someone at it, they should know.

**Plainly, in the README:** the prompt is consent for the person at the screen, not a security
wall. Anyone who already has SSH as the desktop's own user could start `spark-rdp` themselves. What
keeps strangers out is the SSH key, as in part one.

### Seeing without control

`spark-rdp` always passes input through, and has no view-only mode, so **See screen** is not shipped,
only **Take control**. The prompt and the banner say "seen and controlled". If a view-only mode is
wanted later, it is one flag in `spark-rdp` (drop the pointer and keyboard events) plus a `--view`
on `spark-share`.

### Corrections found while building

- The one-time password used to be on the target's process list for the life of a share (KDE's
  server took it only as an argument). With `spark-rdp` it is read from standard input, so that gap
  is closed.
- The server has no certificate of its own to offer, so `spark-share` makes one per share and
  `spark-rdp` loads it from `DIR/shadow/shadow.crt` and `shadow.key`; the viewer pins its
  fingerprint (FreeRDP `/cert:fingerprint:...,deny`). Windows' `mstsc` can't pin one.
- It works only in the Spark session. Under another desktop there is no screencopy or virtual input
  to talk to, and the share cannot start.

## GD host console (added 2026-11-23)

The owner's targets are their own tailnet devices plus the GestionDirecte host. The GD host has no desktop, so its console is the target.

- **Config:** `console = true` on a machine adds **See console**. It is not combined with `desktop = true`.
- **Command:** Spark Connect opens a terminal running `ssh -t <host> sudo python3 -c <script> <this PC's name>`. The owner types the sudo password there. Nothing is installed on the server.
- **The script** is `sparkconnect/console.py`, kept readable in the app folder. It mirrors `/dev/vcsa1` (text and cursor, a few refreshes a second) into the terminal.
- **Typing:** Ctrl+] toggles "type into console". Keys go through a `/dev/uinput` virtual keyboard in pure Python. `TIOCSTI` is off on new kernels (this PC: `dev.tty.legacy_tiocsti = 0`), so it is not used.
- **Notice:** while it runs it writes a one-line notice on tty1 saying which PC is viewing, and another when it ends.
- **No approval prompt**, because root is needed to read vcsa anyway. It is always the sudo path, and the README says so.
- **Tests:** a fixture vcsa dump; uinput in CI only if a container allows it (it does not here, so not run in CI).
- **Not run** against the real GD host.

## Where `spark-share` lives

On the target, in the SparkOS image (`/usr/bin/spark-share`, a Python + Tk script in
`files/system/`), because the target machine must have it and the override runs it through
`sudo`. It's small, has no settings, and does nothing until called. Its prompt and banner follow
the house style and the system language (French or English), like the Spark apps. `spark-rdp` is in
the image too (`/usr/libexec/spark-rdp`, built from `files/spark-compositor/spark-rdp/` with the
compositor).

These are the only parts that go into the image; Spark Connect itself stays optional. The self-test
(`spark-share --self-test`) checks that spark-rdp is present and what it needs, and shares nothing.

## Spark Connect changes

- Config: `desktop = true` on a machine shows **Take control** and **Take control
  without asking…** in its view. Machines without it (the servers) show nothing new.
  `machines.example.toml` gets one desktop machine with made-up names.
- The probe reports, for desktop machines only, whether someone is logged in to a graphical session
  and whether it is locked, so the card can say "Desktop: in use", "locked" or "nobody logged in",
  and the buttons can say up front that a prompt won't be answered.
- Each action's confirmation says what it will run and that the person at the machine will see a
  prompt (or, for the override, a banner and no prompt).
- An active session shows on the machine's card ("Screen shared, 12 min") with a **Stop** button.
- Alerts: none for screen sessions; they're started by the owner.

## Not in this part

- **Windows targets.** Windows 11 Home (the owner's Windows) has no RDP server, so a Windows target
  needs its own agent. Later, if the owner wants it.
- **The GestionDirecte tablets** stay on their own plan in [PLAN.md](../PLAN.md), "Remote care".
- **Machines outside the tailnet/LAN** go through the hub and the agent
  ([protocol](../docs/spark-connect-hub-protocol.md)); a screen share needs the SSH forward, so it is
  not offered over the hub.
- **The Android GestionDirecte tablets** (in a Spark launcher or kiosk app) will reuse the request / prompt / banner / JSON-line shape. On a device-owner tablet, device-owner rights play the role of the sudo override.
- A Spark-made viewer. The first version uses FreeRDP's window on SparkOS and `mstsc` on Windows.

## Tests

- **Unit:** the approval timeout and Deny; `--no-ask` refused without root; session lookup from
  fixture `loginctl` output (own user, another user, locked, none); the JSON line; that the user and
  password reach a fake `spark-rdp` on standard input and never in its arguments; Spark Connect's
  confirmation texts; the viewer command lines (no password in argv, certificate pinned); `mstsc`
  credentials removed after the session. These run today (`tests/test_share.py`).
- **UI under Xvfb:** the prompt and the banner in English and French, no clipped text; Stop ends the
  session.
- **End to end in CI (still to do):** a headless Spark compositor session (the compositor's own
  headless backend, no display) in a container with sshd, a throwaway key and user. Request with an
  auto-allow test hook, see `spark-rdp` listening on `127.0.0.1` only, connect with
  `xfreerdp /auth-only` through the forwarded port with the pinned certificate, then Stop and see the
  port closed. A request that times out starts nothing.
- **On the owner's PC:** only with the owner watching. Ask before the first real share. Tried so far
  (2026-11-26): `spark-rdp` signs in with the right one-time password and refuses a wrong one, a
  FreeRDP client gets the real desktop picture, and a mouse move lands on the right spot. Not tried:
  typing through the viewer, and a whole share started from Spark Connect.

## Done when

CI passes; the owner has shared one SparkOS desktop to Spark Connect, accepted the prompt, seen the
banner and stopped it; and has tried the override once with `sudo`. PR open for the owner.

## Open questions for the owner

1. **Which machines** have a desktop to reach today? If it's only this PC (from the laptop or the
   Windows side), the override matters less than if it's family or venue PCs.
2. **Venue laptop:** does it have a desktop and someone at it during events? If it runs Windows,
   it waits for the Windows agent.
