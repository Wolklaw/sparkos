#!/usr/bin/env python3
"""Collects the facts promote.py decides from (promote-stable.yml runs it). Needs `gh` and
`skopeo`, both logged in. It only reads; every decision is in promote.py.

    gather.py --repo OWNER/REPO --image ghcr.io/wolklaw/sparkos --out DIR [--limit 60]

writes DIR/builds.json, DIR/boots.json and DIR/images.json (see promote.make_candidates).
The images are found from the commit tags (<sha7>-<fedora>) of the build runs it lists, so no
registry API token beyond the one for pulling is needed.
"""

import argparse
import datetime
import json
import os
import re
import subprocess
import sys

TAG_RE = re.compile(r'^([0-9a-f]{7})-\d+$')
TESTED_RE = re.compile(r'^boot-tested-([0-9a-f]{64})$')     # an artifact boot-test.yml uploads


def run(cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def epoch(text):
    """RFC 3339 as GitHub and the registry write it, to epoch seconds."""
    text = text.strip().replace('Z', '+00:00')
    text = re.sub(r'(\.\d{6})\d+', r'\1', text)
    return int(datetime.datetime.fromisoformat(text).timestamp())


def runs(repo, workflow, limit):
    out = json.loads(run(['gh', 'run', 'list', '--repo', repo, '--workflow', workflow,
                          '--branch', 'main', '--limit', str(limit), '--json',
                          'headSha,conclusion,createdAt,status']))
    return [{'sha': r['headSha'], 'conclusion': r['conclusion'] or 'pending',
             'created': epoch(r['createdAt'])} for r in out if r['status'] == 'completed']


def boot_tests(repo, limit):
    """The boot test's successful runs on main, with the digests of the images they passed:
    [{id, created, digests}]. The digests come from the names of each run's artifacts, not from
    the run's commit: for a run started by a build or by the schedule, GitHub reports main's
    newest commit, which can be a different one from the commit whose image was booted."""
    out = json.loads(run(['gh', 'run', 'list', '--repo', repo, '--workflow', 'boot-test.yml',
                          '--branch', 'main', '--limit', str(limit), '--json',
                          'databaseId,conclusion,createdAt']))
    tests = []
    for r in out:
        if r['conclusion'] != 'success':
            continue
        names = run(['gh', 'api', f"repos/{repo}/actions/runs/{r['databaseId']}/artifacts?per_page=100",
                     '--jq', '.artifacts[].name']).split()
        tests.append({'id': r['databaseId'], 'created': epoch(r['createdAt']),
                      'digests': ['sha256:' + m.group(1) for m in map(TESTED_RE.match, names) if m]})
    return tests


def images(repo_image, shas):
    wanted = {s[:7] for s in shas}
    tags = json.loads(run(['skopeo', 'list-tags', f'docker://{repo_image}']))['Tags']
    found = {}
    for tag in tags:
        m = TAG_RE.match(tag)
        if not m or m.group(1) not in wanted:
            continue
        info = json.loads(run(['skopeo', 'inspect', '--no-tags', f'docker://{repo_image}:{tag}']))
        digest = run(['skopeo', 'inspect', '--no-tags', '--format', '{{.Digest}}',
                      f'docker://{repo_image}:{tag}']).strip()
        found[m.group(1)] = {'tag': tag, 'digest': digest, 'created': epoch(info['Created'])}
    return found


def main(argv):
    p = argparse.ArgumentParser()
    p.add_argument('--repo', required=True)
    p.add_argument('--image', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--limit', type=int, default=60)
    args = p.parse_args(argv)
    builds = runs(args.repo, 'build.yml', args.limit)
    boots = boot_tests(args.repo, args.limit * 2)
    found = images(args.image, [b['sha'] for b in builds])
    os.makedirs(args.out, exist_ok=True)
    for name, data in (('builds', builds), ('boots', boots), ('images', found)):
        with open(os.path.join(args.out, name + '.json'), 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=1)
    print(f"{len(builds)} build run(s), {len(boots)} passed boot test(s), {len(found)} image(s)")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
