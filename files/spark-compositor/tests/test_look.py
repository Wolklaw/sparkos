#!/usr/bin/env python3
"""The compositor's look against the Python side.

  test_look.py ./look-probe

1. palette.h (committed) is what gen_palette.py makes of files/spark-common/palettes.py now,
   and its values are palettes.py's.
2. The C reader (look.h, through tests/look-probe) reads appearance files the way
   files/spark-common/a11y.py does: the same theme, glitch and high contrast for each case
   (a11y.load), the same "file half-way through a write" verdict (a11y.load_strict), and the
   palette palettes.pick() gives.
Exits 1 when a check fails.
"""
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
COMP = os.path.dirname(HERE)
COMMON = os.path.normpath(os.path.join(COMP, '..', 'spark-common'))
sys.path.insert(0, COMMON)
import a11y  # noqa: E402
import palettes  # noqa: E402

PROBE = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(COMP, 'look-probe'))
FIELDS = ('bg', 'panel', 'panel2', 'hover', 'line', 'line2', 'text', 'muted', 'dim',
          'accent', 'on_accent', 'pink', 'ch_a', 'ch_b')

failed = []


def check(ok, what):
    print(('ok   ' if ok else 'FAIL ') + what, flush=True)
    if not ok:
        failed.append(what)


# 1. palette.h
gen = subprocess.run([sys.executable, os.path.join(COMP, 'gen_palette.py')], capture_output=True, text=True)
check(gen.returncode == 0, f'gen_palette.py runs ({gen.stderr.strip()[-200:]})')
with open(os.path.join(COMP, 'palette.h')) as f:
    committed = f.read()
check(gen.stdout == committed, 'palette.h is up to date with palettes.py (if not: make -C files/spark-compositor palette)')

for cname, pal in (('SPARK_DARK', palettes.DARK), ('SPARK_LIGHT', palettes.LIGHT),
                   ('SPARK_DARK_HC', palettes.DARK_HC), ('SPARK_LIGHT_HC', palettes.LIGHT_HC)):
    m = re.search(r'static const struct spark_palette %s = \{(.*?)\};' % cname, committed, re.S)
    check(m is not None, f'palette.h has {cname}')
    if not m:
        continue
    vals = dict(re.findall(r'\.(\w+) = (0x[0-9a-f]{6}u|true|false)', m.group(1)))
    for field in FIELDS:
        want = pal[field.upper()]
        want = 0 if want == 'transparent' else int(want[1:], 16)
        got = int(vals.get(field, '0xffffffffu').rstrip('u'), 16)
        check(got == want, f'{cname}.{field} = {got:06x} (palettes.py {pal[field.upper()]})')
    slip = pal['CH_A'] != 'transparent'
    check(vals.get('slip') == ('true' if slip else 'false'), f'{cname}.slip is {str(slip).lower()}')


# 2. the reader, case by case
def probe(env):
    out = subprocess.run([PROBE], env=env, capture_output=True, text=True, timeout=10).stdout
    return dict(kv.split('=', 1) for kv in out.split())


def want_of(env):
    s = a11y.load(env)
    pal = palettes.pick(s.theme, s.high_contrast, s.glitch)
    w = {'strict': 'ok' if a11y.load_strict(env) is not None else 'bad',
         'theme': s.theme, 'high_contrast': str(int(s.high_contrast)), 'glitch': str(int(s.glitch)),
         'slip': str(int(pal['CH_A'] != 'transparent'))}
    for field in FIELDS:
        v = pal[field.upper()]
        w[field] = '000000' if v == 'transparent' else v[1:].lower()
    return w


NONE = object()
CASES = [
    # (name, system file, user file); NONE = no such file
    ('no files at all: dark, glitch on', NONE, NONE),
    ('empty object', NONE, '{}'),
    ('user light', NONE, '{"theme": "light"}'),
    ('user dark, glitch off', NONE, '{"theme": "dark", "glitch": false}'),
    ('a file from before the switches (text_scale, animations only)', NONE,
     '{"text_scale": 1.25, "high_contrast": false, "animations": true}'),
    ('high contrast on: no slip even with glitch on', NONE, '{"high_contrast": true, "glitch": true}'),
    ('light + high contrast', NONE, '{"theme": "light", "high_contrast": true}'),
    ('system light, no user file', '{"theme": "light"}', NONE),
    ('system light, user dark wins', '{"theme": "light"}', '{"theme": "dark"}'),
    ('system glitch off, user sets only theme', '{"glitch": false}', '{"theme": "light"}'),
    ('system high contrast, user turns it off', '{"high_contrast": true}', '{"high_contrast": false}'),
    ('unknown theme keeps the one under it', '{"theme": "light"}', '{"theme": "solarized"}'),
    ('wrong types keep the value under them', '{"theme": "light", "glitch": false}',
     '{"theme": 1, "glitch": "yes", "high_contrast": 1}'),
    ('null values keep the value under them', NONE, '{"theme": null, "glitch": null}'),
    ('upper case is not a theme', NONE, '{"theme": "Light"}'),
    ('a key given twice: the last wins', NONE, '{"theme": "light", "theme": "dark", "glitch": false, "glitch": true}'),
    ('nested objects and arrays are skipped', NONE,
     '{"x": {"theme": "light", "a": [1, 2.5e3, -0.1, true, null, "s\\"q"]}, "glitch": false}'),
    ('escapes in other values', NONE, '{"note": "a\\u00e9\\n\\t", "theme": "light"}'),
    ('whitespace everywhere', NONE, '\n {\n\t"theme" :\r\n "light" ,"glitch":false }\n\n'),
    ('valid JSON that is not an object adds nothing', '{"theme": "light"}', '[1, 2]'),
    ('a bare string adds nothing', '{"theme": "light"}', '"dark"'),
    ('user file half-way (empty)', '{"theme": "light"}', ''),
    ('user file half-way (cut off)', '{"theme": "light"}', '{"theme": "da'),
    ('user file half-way (open object)', NONE, '{'),
    ('trailing garbage is invalid', NONE, '{"theme": "light"} x'),
    ('trailing comma is invalid', NONE, '{"theme": "light",}'),
    ('system file invalid, user file good', '{"theme": "li', '{"glitch": false}'),
    ('both invalid', 'nope', 'nope'),
    ('a literal that runs on is invalid', NONE, '{"glitch": falsey}'),
]

with tempfile.TemporaryDirectory(prefix='spark-look-') as tmp:
    for i, (name, sys_txt, user_txt) in enumerate(CASES):
        d = os.path.join(tmp, str(i))
        xdg = os.path.join(d, 'xdg')
        os.makedirs(os.path.join(xdg, 'spark'))
        sys_path = os.path.join(d, 'system.json')
        if sys_txt is not NONE:
            with open(sys_path, 'w') as f:
                f.write(sys_txt)
        if user_txt is not NONE:
            with open(os.path.join(xdg, 'spark', 'appearance.json'), 'w') as f:
                f.write(user_txt)
        env = {'PATH': os.environ.get('PATH', '/usr/bin'), 'HOME': d,
               'XDG_CONFIG_HOME': xdg, 'SPARK_APPEARANCE_SYSTEM': sys_path}
        got, want = probe(env), want_of(env)
        diff = {k: (got.get(k), v) for k, v in want.items() if got.get(k) != v}
        check(not diff, f'reader: {name}' + (f' (C, Python differ: {diff})' if diff else ''))

    # a path under a regular file (ENOTDIR) is unreadable, not missing: a11y.py's OSError
    d = os.path.join(tmp, 'notdir')
    os.makedirs(os.path.join(d, 'xdg', 'spark'))
    blocker = os.path.join(d, 'blocker')
    with open(blocker, 'w') as f:
        f.write('x')
    with open(os.path.join(d, 'xdg', 'spark', 'appearance.json'), 'w') as f:
        f.write('{"theme": "light"}')
    env = {'PATH': os.environ.get('PATH', '/usr/bin'), 'HOME': d, 'XDG_CONFIG_HOME': os.path.join(d, 'xdg'),
           'SPARK_APPEARANCE_SYSTEM': os.path.join(blocker, 'appearance.json')}
    got, want = probe(env), want_of(env)
    check(want['strict'] == 'bad' and got == want,
          f'reader: a system path under a regular file (ENOTDIR) is bad, not missing ({got.get("strict")})')

    # HOME only (no XDG_CONFIG_HOME): ~/.config/spark/appearance.json
    d = os.path.join(tmp, 'home')
    os.makedirs(os.path.join(d, '.config', 'spark'))
    with open(os.path.join(d, '.config', 'spark', 'appearance.json'), 'w') as f:
        f.write('{"theme": "light", "glitch": false}')
    env = {'HOME': d, 'SPARK_APPEARANCE_SYSTEM': os.path.join(d, 'none.json')}
    got = probe(env)
    old_home = os.environ.get('HOME')
    os.environ['HOME'] = d          # a11y finds ~ through os.path.expanduser
    try:
        want = want_of(env)
    finally:
        if old_home is None:
            os.environ.pop('HOME', None)
        else:
            os.environ['HOME'] = old_home
    check(got == want and got['theme'] == 'light' and got['glitch'] == '0',
          f'reader: without XDG_CONFIG_HOME the file is in ~/.config ({got.get("theme")}, glitch {got.get("glitch")})')

if failed:
    print(f'\n{len(failed)} check(s) failed')
    sys.exit(1)
print('\nall look checks passed')
