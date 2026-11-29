"""Draw the Spark Torrent icon: an arrow coming down into a tray on a dark tile, with the
magenta and cyan channels slipping out of register behind the mint mark.

Writes icons/spark-torrent.svg and icons/spark-torrent-<size>.png (16-256 px). Each PNG is drawn
at its own size from the same 32-unit grid as the SVG (and as Mark in sparktorrent/widgets.py).

Run:  python files/spark-torrent/make_icons.py
"""

import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'icons')
SIZES = (16, 22, 24, 32, 48, 64, 128, 256)
SUPERSAMPLE = 8

TILE, EDGE = '#0b1a1c', '#1f6a66'
MINT, CH_A, CH_B = '#3de8c8', '#ff2e88', '#22d8ff'
LINES = (((16, 6), (16, 19)),
         ((10.5, 13.5), (16, 19), (21.5, 13.5)),
         ((7, 19), (7, 25), (25, 25), (25, 19)))
LINE_W = 2.0
SLIP = 1.0


def svg() -> str:
    def layer(dx, colour):
        out = []
        for pts in LINES:
            p = ' '.join(f'{x + dx:g},{y:g}' for x, y in pts)
            out.append(f'  <polyline points="{p}" fill="none" stroke="{colour}" '
                       f'stroke-width="{LINE_W:g}" stroke-linecap="square" '
                       f'stroke-linejoin="miter"/>')
        return '\n'.join(out)

    return '\n'.join([
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" width="32" height="32">',
        f'  <rect x="0.5" y="0.5" width="31" height="31" rx="1" fill="{TILE}" stroke="{EDGE}"/>',
        layer(-SLIP, CH_A),
        layer(SLIP, CH_B),
        layer(0, MINT),
        '</svg>',
        '',
    ])


def polyline(draw, pts, colour, w):
    """A thick polyline with square caps and filled joints (PIL's line has neither)."""
    half = w / 2
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        draw.line((x0, y0, x1, y1), fill=colour, width=round(w))
    for x, y in pts:
        draw.rectangle((x - half, y - half, x + half, y + half), fill=colour)


def png(size: int) -> Image.Image:
    s = size * SUPERSAMPLE
    k = s / 32
    image = Image.new('RGBA', (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    edge = max(k, SUPERSAMPLE)                  # at least one final pixel
    draw.rounded_rectangle((0, 0, s - 1, s - 1), radius=1.0 * k, fill=EDGE)
    draw.rounded_rectangle((edge, edge, s - 1 - edge, s - 1 - edge),
                           radius=max(0, 1.0 * k - edge), fill=TILE)
    # below 24 px the ghosts smear into the mark, so the small sizes stay clean
    layers = ((-SLIP, CH_A), (SLIP, CH_B), (0, MINT)) if size >= 24 else ((0, MINT),)
    w = max(LINE_W * k, 1.4 * SUPERSAMPLE)
    for dx, colour in layers:
        for pts in LINES:
            polyline(draw, [((x + dx) * k, y * k) for x, y in pts], colour, w)
    return image.resize((size, size), Image.Resampling.LANCZOS)


def main():
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, 'spark-torrent.svg'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(svg())
    for size in SIZES:
        png(size).save(os.path.join(OUT, f'spark-torrent-{size}.png'))
    print(f"wrote icons/spark-torrent.svg and {len(SIZES)} PNGs ({', '.join(map(str, SIZES))} px)")


if __name__ == '__main__':
    main()
