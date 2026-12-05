#!/usr/bin/env python3
"""Compare the engines SparkOS ships (Soot's Firefox, FreeSuite's Electron) with upstream.

Standard library only. The rules are plain functions, tested in test_engine_watch.py.
The command line fetches Mozilla's and Electron's official version data and writes the
verdict for .github/workflows/engine-watch.yml:

  engine_watch.py soot --image-created 2026-12-05T02:59:46Z --out DIR
  engine_watch.py freesuite --electron 45.3.3 --out DIR

DIR gets `behind` ("true" or "false") and `body` (markdown for the issue).
"""
import argparse
import json
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

MOZILLA_VERSIONS = "https://product-details.mozilla.org/1.0/firefox_versions.json"
MOZILLA_RELEASES = "https://product-details.mozilla.org/1.0/firefox.json"
ELECTRON_RELEASES = "https://releases.electronjs.org/releases.json"

# Electron supports the latest three stable major versions.
ELECTRON_SUPPORTED_MAJORS = 3
# A release gets this many days to reach the daily image build before it counts as missed.
SOOT_GRACE_DAYS = 2

VERSION_RE = re.compile(r"^\d+(\.\d+){1,3}$")


def parse_version(text):
    """'45.3.3' -> (45, 3, 3). Raises ValueError for anything else (pre-releases, esr suffixes)."""
    if not VERSION_RE.match(text):
        raise ValueError("not a plain version: %r" % text)
    return tuple(int(p) for p in text.split("."))


def parse_time(text):
    """ISO time ('2026-12-05T02:59:46Z', with or without fraction) or date -> aware UTC datetime."""
    text = text.strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}$", text):
        text += "T00:00:00"
    text = re.sub(r"Z$", "+00:00", text)
    text = re.sub(r"(\.\d{1,6})\d*", r"\1", text)  # fromisoformat takes at most 6 digits
    when = datetime.fromisoformat(text)
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when.astimezone(timezone.utc)


def soot_status(image_created, newest, release_date, now, grace_days=SOOT_GRACE_DAYS):
    """Is the Firefox in the published image older than Mozilla's newest release?

    Soot's installer downloads the newest Firefox when the image is built, so the engine in an
    image is the newest one as of the build. The image is behind when it was built on or before
    the day Mozilla shipped `newest` and that release is at least `grace_days` old (a daily
    build should have caught it by then). Returns (behind, reason).
    """
    released = parse_time(release_date)
    built = parse_time(image_created)
    if built.date() > released.date():
        return False, "image built %s, after Firefox %s (%s)" % (built.date(), newest, released.date())
    age = now - released
    if age < timedelta(days=grace_days):
        return False, "Firefox %s is only %d hours old; the next daily build should take it" % (
            newest, age.total_seconds() // 3600)
    return True, "image built %s, before Firefox %s (%s)" % (built.date(), newest, released.date())


def stable_releases(releases):
    """Electron releases that are not pre-releases, as [(version tuple, entry)], newest first."""
    out = []
    for entry in releases:
        try:
            out.append((parse_version(entry["version"]), entry))
        except ValueError:
            continue
    out.sort(key=lambda pair: pair[0], reverse=True)
    return out


def parse_chrome(text):
    return tuple(int(p) for p in text.split("."))


def electron_status(shipped, releases, supported=ELECTRON_SUPPORTED_MAJORS):
    """Judge a shipped Electron version against Electron's release list.

    Behind when its major is out of support (not one of the newest `supported` stable majors),
    or when a newer release of the same major carries a newer Chromium (the patch releases that
    bump Chromium are the security releases; a bump of Electron alone is not counted).
    Returns (behind, reasons, newest_in_major, chromium_shipped, chromium_newest).
    """
    have = parse_version(shipped)
    stable = stable_releases(releases)
    majors = sorted({v[0] for v, _ in stable}, reverse=True)
    reasons = []
    if have[0] not in majors[:supported]:
        reasons.append("Electron %d is out of support (supported: %s)" % (
            have[0], ", ".join(str(m) for m in majors[:supported])))
    same = [(v, e) for v, e in stable if v[0] == have[0]]
    shipped_entry = next((e for v, e in same if v == have), None)
    chrome_shipped = shipped_entry["chrome"] if shipped_entry else None
    newest_v, newest_e = same[0] if same else (have, None)
    chrome_newest = newest_e["chrome"] if newest_e else None
    newest = ".".join(map(str, newest_v))
    if newest_v > have:
        if not chrome_shipped:
            reasons.append("Electron %s is newer, and %s is not in Electron's list, so Chromium could not be compared"
                           % (newest, shipped))
        elif parse_chrome(chrome_newest) > parse_chrome(chrome_shipped):
            reasons.append("Electron %s has Chromium %s; this build has %s" % (newest, chrome_newest, chrome_shipped))
    return bool(reasons), reasons, newest, chrome_shipped, chrome_newest


def fetch_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": "sparkos-engine-watch"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def write_result(out, behind, body):
    with open(out + "/behind", "w") as f:
        f.write("true" if behind else "false")
    with open(out + "/body", "w") as f:
        f.write(body)


def cmd_soot(args):
    newest = fetch_json(MOZILLA_VERSIONS)["LATEST_FIREFOX_VERSION"]
    info = fetch_json(MOZILLA_RELEASES)["releases"]["firefox-" + newest]
    behind, reason = soot_status(args.image_created, newest, info["date"], datetime.now(timezone.utc))
    print(("BEHIND: " if behind else "ok: ") + reason)
    body = (
        "The SparkOS image's Firefox engine (in Soot) is older than Mozilla's newest release.\n\n"
        "- %s\n"
        "- Newest Firefox: %s (released %s)\n"
        "- Mozilla's advisories: https://www.mozilla.org/security/advisories/\n"
        "- Release notes: https://www.mozilla.org/firefox/%s/releasenotes/\n\n"
        "Soot's installer takes the newest Firefox when the image is built, so a rebuild is normally enough. "
        "Check that the daily build is running and that Soot's `linux/install.sh` still downloads `latest`."
        % (reason, newest, info["date"], newest)
    )
    write_result(args.out, behind, body)


def cmd_freesuite(args):
    releases = fetch_json(ELECTRON_RELEASES)
    behind, reasons, newest, chrome_have, chrome_new = electron_status(args.electron, releases)
    print(("BEHIND: " if behind else "ok: ") + ("; ".join(reasons) or
          "Electron %s, newest of its line is %s" % (args.electron, newest)))
    body = (
        "FreeSuite's Electron is behind.\n\n"
        + "".join("- %s\n" % r for r in reasons)
        + "- Shipped: Electron %s (Chromium %s)\n- Newest of that line: Electron %s (Chromium %s)\n"
          % (args.electron, chrome_have or "unknown", newest, chrome_new or "unknown")
        + "- Electron release: https://github.com/electron/electron/releases/tag/v%s\n" % newest
        + "- Electron support dates: https://www.electronjs.org/docs/latest/tutorial/electron-timelines\n"
        "- Chrome security fixes: https://chromereleases.googleblog.com/\n\n"
        "Only a new FreeSuite release fixes this: rebuild it on the newer Electron and publish it. "
        "The next daily image build installs it."
    )
    write_result(args.out, behind, body)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    soot = sub.add_parser("soot")
    soot.add_argument("--image-created", required=True)
    soot.add_argument("--out", required=True)
    soot.set_defaults(func=cmd_soot)
    fs = sub.add_parser("freesuite")
    fs.add_argument("--electron", required=True)
    fs.add_argument("--out", required=True)
    fs.set_defaults(func=cmd_freesuite)
    args = parser.parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
