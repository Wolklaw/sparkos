#!/usr/bin/env python3
"""Did the launcher open? Compares two QEMU screenshots (PNG) of the test VM, taken before
and after pressing Meta, and counts the pixels that changed. The open launcher covers at least
640x520 of the screen (333,000 px), so a change of 120,000 px or more means it opened. This works in
every look: the boot test switches the session to Light before this step, and the launcher's
background is then not the dark #04090b it was counted by before (run 51118911683: 20 px of that
colour, launcher open in 5b-launcher-meta.png).

    launcher-open.py before.png after.png [min-changed-pixels]

Exit 0 if at least min-changed-pixels differ between the two pictures. Standard library only (QEMU
writes plain 8-bit RGB or RGBA PNGs)."""

import struct
import sys
import zlib

TOLERANCE = 6   # per channel; the clock and a blinking cursor stay under the threshold anyway


def pixels(path):
    with open(path, 'rb') as f:
        data = f.read()
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise SystemExit(f"{path}: not a PNG")
    pos, idat, width = 8, b'', 0
    while pos < len(data):
        length, kind = struct.unpack('>I4s', data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        if kind == b'IHDR':
            width, height, depth, color, _, _, interlace = struct.unpack('>IIBBBBB', body)
            if depth != 8 or color not in (2, 6) or interlace:
                raise SystemExit(f"{path}: only 8-bit RGB/RGBA, not interlaced")
            bpp = 3 if color == 2 else 4
        elif kind == b'IDAT':
            idat += body
        pos += 12 + length
    raw = zlib.decompress(idat)
    stride = width * bpp
    prev = bytearray(stride)
    rows = []
    i = 0
    for _ in range(height):
        kind = raw[i]
        line = bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        for x in range(stride):
            a = line[x - bpp] if x >= bpp else 0
            b = prev[x]
            c = prev[x - bpp] if x >= bpp else 0
            if kind == 1:
                line[x] = (line[x] + a) & 255
            elif kind == 2:
                line[x] = (line[x] + b) & 255
            elif kind == 3:
                line[x] = (line[x] + (a + b) // 2) & 255
            elif kind == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append(bytes(line))
        prev = line
    return rows, width, height, bpp


def changed(a, b, bpp):
    """How many pixels differ by more than TOLERANCE in any channel."""
    n = 0
    for ra, rb in zip(a, b):
        if ra == rb:
            continue
        for x in range(0, len(ra), bpp):
            if (abs(ra[x] - rb[x]) > TOLERANCE or abs(ra[x + 1] - rb[x + 1]) > TOLERANCE
                    or abs(ra[x + 2] - rb[x + 2]) > TOLERANCE):
                n += 1
    return n


def main():
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    need = int(sys.argv[3]) if len(sys.argv) > 3 else 120000
    before, w, h, bpp = pixels(sys.argv[1])
    after, w2, h2, bpp2 = pixels(sys.argv[2])
    if (w, h, bpp) != (w2, h2, bpp2):
        raise SystemExit("the two screenshots differ in size or format")
    n = changed(before, after, bpp)
    print(f"screen {w}x{h}: {n} px changed (need {need})")
    return 0 if n >= need else 1


if __name__ == '__main__':
    sys.exit(main())
