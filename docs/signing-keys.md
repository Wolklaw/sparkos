# Signing keys

SparkOS's updates are only as safe as the keys that sign them. This page lists each key, what it
protects, what losing or leaking it means, and what to do. It holds no key material and no
locations; where the owner keeps the copies is written down privately, not here.

## The keys

| Key | Signs | Lives in | Checked on the PC by |
|---|---|---|---|
| **Image key** (`cosign.key`, no password) | Every OS image (`sparkos`, `sparkos-nvidia`) and the live app index (`apps-index`) | GitHub secret `SIGNING_SECRET`; the owner's offline copies | `/etc/pki/containers/sparkos.pub` (or `sparkos-nvidia.pub`) through `policy.json`; the same file as `/usr/share/spark-apps/index-key.pub` |
| **Kernel module key** (`kmod-signing.key`) | SparkOS's extra kernel modules, for Secure Boot | GitHub secret `KMOD_SIGNING_KEY`; the owner's offline copies | The firmware's MOK list, after `spark secureboot enroll` (`secureboot/sparkos-kmods.der`) |
| **App release keys** (Soot, FreeSuite) | Each app's own update packages, inside the app | The app's own repo and the owner's copies | The app itself. The SparkOS image build checks FreeSuite against its release's `SHA256SUMS` |

The GitHub account that owns `Wolklaw/sparkos` matters as much as the keys. GitHub never shows a
secret again, but anyone who can push to the repo or run its workflows can sign with it, and can
publish to `ghcr.io/wolklaw/*` and the release pages. Keep two-factor sign-in on that account
(a hardware key or an authenticator app, not SMS) and its recovery codes offline.

## Backups

- **Every private key has two offline copies on two different media**, encrypted with a passphrase
  that is stored separately from them. A copy in a cloud drive counts only if it is encrypted first.
- `build_files/backup-signing-keys.sh` makes the encrypted copy: one `.tar.gpg` file
  (AES-256, passphrase asked twice). It refuses to write next to the keys it backs up.
- Check a backup the day it is made: `gpg -d FILE | tar -tv` lists the files.
- A key that lives on a Windows drive is at risk when Windows is removed (Road to 1.0, item 5).
  Move it before that.

## If a key is lost

- **Image key:** no update after that can be signed with it, so every PC stops updating (rpm-ostree
  and bootc refuse the unsigned image). The way out is the rotation below, but without a valid old
  signature PCs can't take the image that brings the new key: each PC has to run
  `sudo bootc switch` by hand with the new policy. This is why the backups matter most for this key.
- **Kernel module key:** make a new one (`build_files/make-kmod-key.sh`), set the secret, commit
  the new certificate. With Secure Boot on, every PC has to enroll again
  (`spark secureboot enroll`); until it does, the extra modules don't load.
- **App keys:** the app ships a new key in a full release, the way that app's own docs describe.

## If a key leaks

A leaked image key alone isn't enough to reach PCs: an attacker also needs to publish to
`ghcr.io/wolklaw/sparkos` or the `apps-index` release, which takes the GitHub account. A leaked
key together with access to the account is a full compromise. In order:

1. Secure the GitHub account first (password, two-factor, sessions, personal access tokens,
   deploy keys, Actions secrets).
2. Rotate the key (below). Do it the same day.
3. Look at what was published while the key was out: `cosign verify` on recent digests, the
   `apps-index` serials, and the registry's tag history. Say what happened in the repo, plainly.

## Rotating the image key

`policy.json` accepts several keys for one image (`keyPaths`, supported by Fedora 45's
containers-common), which lets PCs move to the new key with no break:

1. Make the new pair: `cosign generate-key-pair` on the owner's PC.
2. Ship an image, **signed with the old key**, that trusts both. This needs two code changes
   when the day comes: `build_files/signing.sh` writes `keyPaths` with the old and new public
   keys instead of one `keyPath`, and the app index client (`files/spark-apps`) accepts a
   signature from either key.
3. Wait until PCs have that image: at least a week, longer if PCs follow a slower channel.
4. Switch `SIGNING_SECRET` to the new key. Re-sign `apps-index` with it.
5. Ship an image that trusts only the new key. Remove the old key's copies.

If the old key leaked, steps 3 and 5 happen as fast as the update channel allows. Every day the
old key is still trusted is a day it can sign.

## Rotating the kernel module key

New key and certificate with `build_files/make-kmod-key.sh`. For a time, the image ships both
certificates in `secureboot/` (`spark secureboot enroll` handles one today and needs to learn
about the second), and each PC enrolls the new one. Then the secret
switches and the old certificate goes. Each PC enrolls once, at a screen during restart.
