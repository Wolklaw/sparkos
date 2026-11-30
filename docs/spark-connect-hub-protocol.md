# Spark Connect hub protocol (SCHUB1)

How a device (the agent on a venue laptop, later a tablet) and the owner's app talk through the
hub, with no inbound port on any device and none on the internet. Implementation:
`files/spark-connect/hub/spark_hub.py` (hub), `files/spark-connect/agent/spark_agent.py` (agent),
`files/spark-connect/sparkconnect/hubproto.py` (shared signing and checks, the reference for the
exact bytes), `hubtransport.py` (the app side).

## Shape

```
 device (agent)  --HTTPS-->  Cloudflare tunnel  -->  hub (127.0.0.1:8787)  <--HTTPS--  owner's app
```

- Every device dials out. It long-polls the hub: each poll carries its latest probe and the results
  of finished commands, and is answered when a command arrives or after up to 25 s.
- The hub listens on loopback only (it refuses anything else without a test-only flag) and is
  published through the existing Cloudflare tunnel (HTTPS on 443). A WireGuard endpoint works the
  same way: the protocol only needs HTTP.
- Two roles. A `device` key may call `POST /v1/poll`. An `owner` key may call the other endpoints.
  A key of one role gets 404 on the other's endpoints.

## Threat model

What it defends: someone who can reach the hub URL, who can record or replay traffic, who steals
one device's key, or who tries to make a device run something other than the fixed actions.

- **Per-key HMAC-SHA256.** Every request and every response is signed with the key's 256-bit
  secret. A request without a valid signature gets one identical answer (401 `unauthorized`),
  whether the key id exists or not.
- **Replay.** A message carries a timestamp and a random nonce. See "Replay rules".
- **No arbitrary execution.** Commands are `restart` and `logs` only, on units the device's own
  config lists (see "Actions"). The agent re-checks every command; the hub never sends other shapes.
- **Least privilege.** The agent runs as its own user, with sudo allowed for the exact
  `systemctl restart <unit>.service` of the units in its list, nothing else.
- **Revocation.** Revoking one key refuses that key from its next message on and affects no other.

Not defended: see "Limits".

## Credentials and enrollment

A credential is one line: `sc1.` plus base64url of `{"url": "https://HUB", "id": "NAME", "key": "<64 hex>"}`.
The URL must be `https://` (`http://127.0.0.1` and `http://localhost` are accepted for tests).
Ids match `^[a-z0-9][a-z0-9-]{0,31}$`.

- `spark-hub enroll NAME --role device|owner [--kind pc|tablet] --url https://HUB` makes the key, stores it in the
  hub's `keys.json` (mode 0600) and prints the credential once. The name of an existing or revoked
  key is never reused.
- A device key has a **kind**, `pc` (default; the agent) or `tablet` (the kiosk app), fixed at
  enrollment and kept in `keys.json`. The hub decides what a device may be sent from this, never from
  what the device says about itself.
- The device runs `spark-agent enroll 'sc1....'`; the app runs `spark-connect --hub-key 'sc1....'`.
  Both store it in a file readable by their user only.
- `spark-hub revoke NAME` marks the key revoked. The hub re-reads `keys.json` when it changes, so no
  restart is needed. `spark-hub list` shows the keys, never their secrets.

## Request signing

Headers on every request:

| Header | Value |
|---|---|
| `X-SC-Key` | key id |
| `X-SC-Time` | Unix seconds, integer, as text |
| `X-SC-Nonce` | 8 to 64 characters, random, never reused (the agent and app send 32 hex) |
| `X-SC-Sig` | hex HMAC-SHA256 of the text below, key = the 32 bytes of the hex secret |

Signed text, joined with `\n`, no trailing newline:

```
SCHUB1
<METHOD upper case>
<path and query, exactly as sent, e.g. /v1/commands/ab12?wait=20>
<key id>
<X-SC-Time>
<X-SC-Nonce>
<hex sha256 of the request body, empty body included>
```

Bodies are JSON (`Content-Type: application/json`), at most 256 KB.

## Response signing

Every response from an authenticated request carries `X-SC-Sig`, the hex HMAC of:

```
SCHUB1R
<status code>
<the request's nonce>
<hex sha256 of the response body>
```

The client must verify it and treat a bad one as a failure. It stops a recorded response from
answering a later request, and a stray proxy from inventing one. The 401 answers for bad
authentication are not signed (the hub cannot know the key).

## Replay rules

The hub refuses a message when:

- its time is more than 120 s from the hub's clock: 401 `{"error": "clock", "hub_time": N}` (a
  client may use `hub_time` to tell the user that its clock is off, not to re-sign blindly);
- its time is earlier than the hub's start: 401 `restart` (the nonce cache was lost, so old
  captures are not accepted; sign again with the current time);
- its nonce was already seen for that key in the last 250 s: 401 `replay`.

## Endpoints

All responses are JSON. `error` is a short lowercase string.

### `POST /v1/poll` (device)

Body: `{"probe": {...}, "results": [...], "wait": 25}`. All optional. `wait` is capped at 25.
A tablet's probe is `{"probe": 1, "kind": "tablet", "time", "app_version", "url_reachable",
"battery": {"percent", "charging"}, "wifi": {"connected", "rssi_dbm"}, "mode": "generic"|"head",
"banner", "device_owner", "lock_task", "last_error", "last_load"}`. The hub keeps a probe only when
its `kind` (absent means `pc`) matches the kind the key was enrolled with.
For a `pc`, `probe` is the same JSON object the SSH transport's probe returns (`"probe": 1`, hostname, units,
disk, and so on; about 10 KB). The hub keeps the latest one only.
`results` answer earlier commands: `{"id", "ok", "message", "lines", "cursor"}`. A result is taken
only from the device the command was sent to.

Reply `200`: `{"commands": [...], "time": N}`. Each command is
`{"id", "expires", "action", "unit", ...}` as in the next section. The call is held until a
command arrives or `wait` passes; then `commands` is empty.

### `GET /v1/devices` (owner)

`{"devices": [{"id", "kind", "online", "last_seen", "status"?}], "time": N}`. `online` means a probe
arrived within 75 s. Revoked devices are not listed. For a tablet, `status` holds the fields of its
latest report that the device view shows (`app_version`, `url_reachable`, `battery`, `wifi`, `mode`,
`banner`, `device_owner`, `lock_task`, `last_error`, `last_load`).

### `GET /v1/devices/<id>/probe` (owner)

`200 {"probe": {...}, "received": N, "age_s": N}`. `404 no report yet` before the first poll.
A client treats `age_s` over 75 as the machine being unreachable.

### `POST /v1/devices/<id>/commands` (owner)

Body: an action (below). `200 {"id": "<16 hex>"}`. Errors: `400` for anything outside the
allowlist, `404 no such device`, `409 device offline` (no probe for 75 s), `429` when 10 commands
already wait for that device. A command not picked up within 90 s expires.

### `GET /v1/commands/<id>?wait=N` (owner)

Holds up to `N` seconds (max 25) for the end of the command, then answers
`{"state": "queued"|"sent"|"done"|"expired", "result": null | {"ok", "message", "lines", "cursor"}}`.
`message` is at most 400 characters; `lines` at most 400 lines of 400 characters; `cursor` is a
journal cursor (string) or null.

## Actions

The whole list, per kind of device. Anything else is refused by the hub (`400 unknown action`) and
again by the device. A `pc` never accepts a tablet action and a `tablet` never accepts a PC one.

PC (the agent):

| Action | Fields | Does |
|---|---|---|
| `restart` | `unit` | `systemctl restart <unit>.service`, only for units in the device's `restartable` list |
| `logs` | `unit`, `lines` 1 to 300, optional `cursor` | the last lines of that unit's journal; with a cursor, only what came after it, so a client can follow by asking again |

`unit` matches `^[A-Za-z0-9][A-Za-z0-9@._\-]{0,127}$` (no `.service` needed); `cursor` matches
`^[A-Za-z0-9=;:_\-.]{1,300}$`. There is no reboot, no shell and no file access.

Tablet (the kiosk app); extra fields are dropped:

| Action | Fields | Does |
|---|---|---|
| `reload` | none | reload the page |
| `generic` | none | go back to the generic account |
| `restart_app` | none | restart the app |
| `banner` | `on`: true or false | show or hide the "being viewed" banner |

The app confirms
every action before sending it, as the SSH transport does.

## How the tablet app should use it

A tablet is a device: it enrolls its own `device` key with `--kind tablet` (the GD tablet kiosk app in `gd-tablet/` already does this), polls with its own probe-shaped report (the
fields it has; `probe: 1` and `hostname` are the minimum the app needs), and answers the actions it
supports, refusing the rest with `ok: false`. It must keep its clock within 120 s (the response to a
poll carries `time`, so it can warn when it is off), keep the key in the platform's private storage,
and stop polling on a 401 `unauthorized` (the key was revoked) rather than retry.

## Limits

- The hub stores the HMAC secrets, so a hub compromise exposes every key. Keep the state directory
  at 0700 and the hub unprivileged. (A public-key scheme such as ed25519 would avoid it; it is not
  in the Python standard library, which the agent is limited to.)
- Cloudflare terminates TLS, so it can read the messages. The HMAC layer means it cannot forge or
  replay them, but it can read probes and logs. Use WireGuard if that is not acceptable.
- Device clocks must be right to within 120 s.
- The hub keeps nonces, probes and commands in memory; restarting it drops them (devices re-send on
  their next poll, commands in flight are lost).
- Restart goes through `sudo`, not polkit, so it works on Ubuntu 22.04 and Fedora alike; the sudoers
  file lists the exact commands.

## Deployment notes

The hub binds `127.0.0.1:8787`. The tunnel gets one public hostname pointing at
`http://127.0.0.1:8787`. Nothing else is exposed. `files/spark-connect/hub/install.sh` installs the
unit (dedicated user, hardened) and `files/spark-connect/agent/install.sh` does the agent side.
`files/spark-connect/tests/e2e_hub.sh` runs a hub and an agent in containers with throwaway keys.
