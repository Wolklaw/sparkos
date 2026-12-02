#!/usr/bin/env python3
"""Compare two PE files byte for byte, except the two fields a rebuild cannot reproduce.

  python3 -I pe-compare.py A.dll B.dll     exit 0 if they match, 1 if not (with the offsets)

The --unpatched build of build.sh must give UMU-Proton's own crypt32.dll files back. It does,
except for:
  - the CodeView GUID in .buildid: ld hashes the whole unstripped image into it, and the debug
    info (stripped before shipping) holds the absolute build directory of whoever built it;
  - the PE CheckSum, which covers that GUID.
Both are blanked here before comparing; every other byte (headers, code, data, resources,
time stamp) has to be equal.
"""
import struct
import sys


def blank(data: bytes) -> tuple[bytearray, list[str]]:
    out = bytearray(data)
    if out[:2] != b"MZ":
        raise ValueError("not a PE file (no MZ)")
    pe = struct.unpack_from("<I", out, 0x3C)[0]
    if out[pe:pe + 4] != b"PE\0\0":
        raise ValueError("not a PE file (no PE signature)")
    nsect, = struct.unpack_from("<H", out, pe + 6)
    optsize, = struct.unpack_from("<H", out, pe + 20)
    opt = pe + 24
    magic, = struct.unpack_from("<H", out, opt)
    if magic not in (0x10B, 0x20B):
        raise ValueError(f"unknown optional header magic {magic:#x}")
    blanked = []
    out[opt + 64:opt + 68] = bytes(4)            # CheckSum, same offset in PE32 and PE32+
    blanked.append(f"CheckSum @ {opt + 64:#x}")

    # Debug directory (data directory 6) -> CodeView (type 2) entries -> RSDS GUID
    dd = opt + (96 if magic == 0x10B else 112)
    rva, size = struct.unpack_from("<II", out, dd + 6 * 8)
    sections = []
    for i in range(nsect):
        s = opt + optsize + 40 * i
        vsize, vaddr, rawsize, rawptr = struct.unpack_from("<IIII", out, s + 8)
        sections.append((vaddr, max(vsize, rawsize), rawptr))

    def offset(r: int) -> int:
        for vaddr, length, rawptr in sections:
            if vaddr <= r < vaddr + length:
                return rawptr + (r - vaddr)
        raise ValueError(f"RVA {r:#x} is in no section")

    if rva:
        base = offset(rva)
        for e in range(size // 28):
            entry = base + 28 * e
            typ, dsize, _draddr, dptr = struct.unpack_from("<IIII", out, entry + 12)
            if typ == 2 and out[dptr:dptr + 4] == b"RSDS":
                out[dptr + 4:dptr + 20] = bytes(16)
                blanked.append(f"CodeView GUID @ {dptr + 4:#x}")
    if len(blanked) < 2:
        raise ValueError("no CodeView (RSDS) debug entry found")
    return out, blanked


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    a_path, b_path = argv[1], argv[2]
    with open(a_path, "rb") as f:
        a, blanked = blank(f.read())
    with open(b_path, "rb") as f:
        b, _ = blank(f.read())
    if len(a) != len(b):
        print(f"DIFFERENT: sizes {len(a)} and {len(b)}")
        return 1
    diffs = [i for i in range(len(a)) if a[i] != b[i]]
    if diffs:
        shown = ", ".join(f"{i:#x}" for i in diffs[:20])
        print(f"DIFFERENT: {len(diffs)} bytes differ (first: {shown})")
        return 1
    print(f"MATCH: {len(a)} bytes equal apart from {' and '.join(blanked)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
