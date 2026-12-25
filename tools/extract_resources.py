#!/usr/bin/env python3
"""Cut the built-in resources (pictures, sounds, fonts, texts) out of a flash backup.

    python3 -I tools/extract_resources.py [FLASH.bin] [--dir OFFSET]

Default: the stock backup dump/20261210-130158-flash/flash.bin, directory at 0x84000. Writes NNN.jpg,
.bmp, .wav or .bin into resources/ next to the flash image. Only reads the image; never talks to the camera.

The directory is a list of (u32 offset, u32 length), offsets relative to the directory itself. Its first
entry points right behind the list, which gives the number of entries. For another camera of the family,
find the directory (docs/porting-guide.md) and pass its place with --dir; the tool stops if what it finds
there is not such a list.
"""
import argparse
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KINDS = ((b"\xff\xd8\xff", "jpg"), (b"BM", "bmp"), (b"RIFF", "wav"))


def directory(flash, base):
    if not 0 <= base <= len(flash) - 8:
        raise SystemExit("offset %#x is outside the image" % base)
    first = struct.unpack_from("<I", flash, base)[0]
    if first % 8 or not 8 <= first <= 0x8000 or base + first > len(flash):
        raise SystemExit("no resource directory at %#x" % base)
    entries = [struct.unpack_from("<II", flash, base + i) for i in range(0, first, 8)]
    end = first
    for off, length in entries:
        if off < end or base + off + length > len(flash):
            raise SystemExit("no resource directory at %#x: entries overlap or leave the image" % base)
        end = off + length
    return entries


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("flash", nargs="?", default=os.path.join(ROOT, "dump", "20261210-130158-flash", "flash.bin"))
    ap.add_argument("--dir", type=lambda s: int(s, 0), default=0x84000, metavar="OFFSET")
    args = ap.parse_args()
    with open(args.flash, "rb") as f:
        flash = f.read()
    entries = directory(flash, args.dir)
    out = os.path.join(os.path.dirname(os.path.abspath(args.flash)), "resources")
    os.makedirs(out, exist_ok=True)
    count = {}
    for i, (off, length) in enumerate(entries):
        blob = flash[args.dir + off:args.dir + off + length]
        kind = next((k for magic, k in KINDS if blob.startswith(magic)), "bin")
        count[kind] = count.get(kind, 0) + 1
        with open(os.path.join(out, "%03d.%s" % (i, kind)), "wb") as f:
            f.write(blob)
    print("%d resources in %s: %s" % (len(entries), out, ", ".join("%d %s" % (n, k) for k, n in sorted(count.items()))))


if __name__ == "__main__":
    sys.exit(main())
