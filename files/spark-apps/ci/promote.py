#!/usr/bin/env python3
"""The rule that moves SparkOS's stable channel (.github/workflows/promote-stable.yml calls it;
tests run it too). Standard library only. All the decisions are in pure functions; the workflow
only gathers the facts (tags, run results, issues) and acts on the answer.

    promote.py candidates --builds FILE --boots FILE --images FILE
        the images that could be promoted, as JSON (see make_candidates)
    promote.py image --candidates FILE.json --min-days N [--now T] [--stable-created T]
                     [--blockers N] [--held] [--force DIGEST]
        prints {"digest": "sha256:..." | null, "tag": "...", "reason": "..."}
    promote.py apps  --testing INDEX --stable INDEX|none --ages FILE.json --min-days N
                     --out PAYLOAD [--days 30] [--now T] [--refresh-days 7] [--freeze]
        writes the stable index payload and prints {"changed": bool, "reason": "..."}

The image rule: the newest image that has been on testing for at least N days, whose build and
boot test passed, and only when no open issue is labelled regression and nobody put a hold. It
never goes back to an image older than the one stable already has.

The app rule is the same idea per app: an app's newest version moves into the stable index once
its release is N days old; until then the stable index keeps the version it had. The stable
index is signed again whenever its entries change and at least every refresh-days, so it never
reaches its 30 day expiry.
"""

import argparse
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from sparkapps import INDEX_FORMAT, INDEX_TYPE, index as index_mod   # noqa: E402
from sparkapps.paths import version_key                              # noqa: E402

DIGEST_RE = re.compile(r'^sha256:[0-9a-f]{64}$')
DAY = 86400


def make_candidates(builds, boots, images):
    """The images that could move to stable, from facts the workflow collected.

    builds: the build workflow's runs on main, [{sha, conclusion, created}] (created in epoch
    seconds); boots: the boot-test workflow's runs, same shape; images: {sha7: {tag, digest,
    created}} for the commit tags found in the registry (created = when that image was built).
    An image's build passed when the newest build run of its commit succeeded, and its boot test
    when a run started after that build succeeded. A commit that was built again (the daily
    schedule) is judged by the newest build, which is the image the tag points at now."""
    out = []
    for sha7, image in images.items():
        mine = [b for b in builds if b['sha'].startswith(sha7)]
        newest = max(mine, key=lambda b: b['created'], default=None)
        build_ok = newest is not None and newest['conclusion'] == 'success'
        boot_ok = build_ok and any(
            t['sha'].startswith(sha7) and t['conclusion'] == 'success'
            and t['created'] >= newest['created'] for t in boots)
        out.append({'digest': image['digest'], 'tag': image['tag'], 'created': image['created'],
                    'build_ok': build_ok, 'boot_ok': boot_ok})
    return sorted(out, key=lambda c: c['created'])


def select_image(candidates, *, now, min_days, stable_created=None, blockers=0, held=False,
                 force=None):
    """(digest or None, reason). candidates: dicts with digest, created (epoch seconds of the
    image), build_ok and boot_ok (True only when that check passed for it).

    force is a digest the owner chose by hand: it skips the age and regression rules but not
    the check results, and the caller still verifies its signature."""
    if force:
        if not DIGEST_RE.match(force):
            return None, f"{force!r} isn't a digest"
        for c in candidates:
            if c['digest'] == force:
                if not (c.get('build_ok') and c.get('boot_ok')):
                    return None, "that image's build or boot test did not pass"
                return force, "promoted by hand"
        return None, "that digest is not one of the images on testing"
    if held:
        return None, "stable is on hold"
    if blockers:
        return None, f"{blockers} open issue(s) labelled regression"
    old_enough = [c for c in candidates if now - c['created'] >= min_days * DAY]
    if not old_enough:
        return None, f"nothing has been on testing for {min_days} day(s) yet"
    passed = [c for c in old_enough if c.get('build_ok') and c.get('boot_ok')]
    if not passed:
        return None, "no image old enough has a passing build and boot test"
    best = max(passed, key=lambda c: c['created'])
    if stable_created is not None and best['created'] <= stable_created:
        return None, "stable is already at the newest image that qualifies"
    return best['digest'], f"on testing for {int((now - best['created']) // DAY)} day(s), checks passed"


def stable_apps(testing, stable, ages, *, now, min_days, freeze=False):
    """The apps the stable index lists: testing's entry for an app when its version's release is
    min_days old, else what stable already had (nothing for an app stable never listed).
    testing and stable are payload dicts (stable may be None); ages maps 'slug-version' to the
    age of that release in seconds. Never lowers an app's version."""
    out = dict((stable or {}).get('apps', {}))
    if freeze:                      # on hold or a regression is open: nothing new gets in
        return {slug: out[slug] for slug in sorted(out)}
    for slug, entry in (testing or {}).get('apps', {}).items():
        age = ages.get(f"{slug}-{entry['version']}")
        if age is None or age < min_days * DAY:
            continue
        have = out.get(slug)
        if have is None or version_key(entry['version']) > version_key(have['version']):
            out[slug] = entry
    return {slug: out[slug] for slug in sorted(out)}


def stable_payload(testing, stable, ages, *, now, min_days, days=30, refresh_days=7,
                   freeze=False):
    """(payload or None, reason). None = leave the published stable index alone."""
    apps = stable_apps(testing, stable, ages, now=now, min_days=min_days, freeze=freeze)
    if stable is not None and apps == stable.get('apps'):
        issued = index_mod.parse_date(stable.get('issued'))
        if now - issued < refresh_days * DAY:
            return None, "no app changed and the index is recent"
        reason = "signed again to renew its dates"
    else:
        reason = "app entries changed" if stable is not None else "first stable index"
    serial = int((stable or {}).get('serial', 0)) + 1
    return {"type": INDEX_TYPE, "format": INDEX_FORMAT, "serial": serial,
            "issued": index_mod.format_date(now),
            "expires": index_mod.format_date(now + days * DAY), "apps": apps}, reason


def _payload(path):
    if not path or path == 'none' or not os.path.isfile(path):
        return None
    with open(path, encoding='utf-8') as f:
        return json.loads(json.load(f)['payload'])


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = parser.add_subparsers(dest='cmd', required=True)
    a = sub.add_parser('candidates')
    a.add_argument('--builds', required=True)
    a.add_argument('--boots', required=True)
    a.add_argument('--images', required=True)
    a = sub.add_parser('image')
    a.add_argument('--candidates', required=True)
    a.add_argument('--min-days', type=float, required=True)
    a.add_argument('--now', type=int, default=None)
    a.add_argument('--stable-created', type=int, default=None)
    a.add_argument('--blockers', type=int, default=0)
    a.add_argument('--held', action='store_true')
    a.add_argument('--force', default='')
    a = sub.add_parser('apps')
    a.add_argument('--testing', required=True)
    a.add_argument('--stable', default='none')
    a.add_argument('--ages', required=True)
    a.add_argument('--min-days', type=float, required=True)
    a.add_argument('--out', required=True)
    a.add_argument('--days', type=int, default=30)
    a.add_argument('--refresh-days', type=int, default=7)
    a.add_argument('--freeze', action='store_true')
    a.add_argument('--now', type=int, default=None)
    args = parser.parse_args(argv)

    if args.cmd == 'candidates':        # the one command without a clock (no --now)
        data = []
        for path in (args.builds, args.boots, args.images):
            with open(path, encoding='utf-8') as f:
                data.append(json.load(f))
        print(json.dumps(make_candidates(*data), indent=1))
        return 0

    now = int(time.time()) if args.now is None else args.now
    if args.cmd == 'image':
        with open(args.candidates, encoding='utf-8') as f:
            candidates = json.load(f)
        digest, reason = select_image(
            candidates, now=now, min_days=args.min_days, stable_created=args.stable_created,
            blockers=args.blockers, held=args.held, force=args.force or None)
        tag = next((c.get('tag', '') for c in candidates if c['digest'] == digest), '')
        print(json.dumps({"digest": digest, "tag": tag, "reason": reason}))
    else:
        testing = _payload(args.testing)
        if testing is None:
            print(json.dumps({"changed": False, "reason": "no testing index yet"}))
            return 0
        with open(args.ages, encoding='utf-8') as f:
            ages = json.load(f)
        payload, reason = stable_payload(testing, _payload(args.stable), ages, now=now,
                                         min_days=args.min_days, days=args.days,
                                         refresh_days=args.refresh_days, freeze=args.freeze)
        if payload is not None:
            index_mod.parse_payload(payload)       # the same checks a client makes
            with open(args.out, 'w', encoding='utf-8', newline='') as f:
                f.write(json.dumps(payload, indent=1, sort_keys=True) + "\n")
        print(json.dumps({"changed": payload is not None, "reason": reason}))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
