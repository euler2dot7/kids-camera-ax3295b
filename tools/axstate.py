#!/usr/bin/env python3
"""What we changed in the camera's flash, as one list, and a check of it. Firmware "20260914 V4.2".

    python3 -I tools/axstate.py verify [FLASH.bin]   # default: the newest dump/*/flash-after.bin
    python3 -I tools/axstate.py command              # the axsector.py command that installs everything
    python3 -I tools/axstate.py restore              # writes build/stock-*.bin and prints the command that puts the stock content back

"verify" answers two questions about a flash image read from the camera:
  1. does every piece built from the sources here sit at its place, byte for byte?
  2. is everything else still what the backup of 10 December had (the camera's own settings sector apart)?
It only reads files on the PC; it never talks to the camera.
"""
import glob
import hashlib
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STOCK = os.path.join(ROOT, "dump", "20261210-130158-flash", "flash.bin")
BUILD = os.path.join(ROOT, "build")
RES_DIR = 0x84000
SECTOR = 0x1000
SETTINGS_SECTOR = 0x205000      # the camera rewrites this itself whenever a setting changes


def code(ram):                  # flash offset of an address in the program image
    return ram - 0x02000000 + 0x2200


def pieces(stock):
    def res(n):
        return RES_DIR + struct.unpack_from("<I", stock, RES_DIR + 8 * n)[0]
    return [
        # (flash offset, file in build/, what it is, how it is made)
        (code(0x0201AE20), "player-code.bin", "audiobook player, code", "player/build.py -DFEATURE_BOOKMARK_FILE"),
        (code(0x0207F7EC), "player-task.bin", "task 7 handlers -> audiobook player", "player/build.py"),
        (code(0x0207F7F8), "player-window.bin", "task 7 window descriptor", "player/build.py"),
        (code(0x02018E00), "polipo-code.bin", "game, functions marked NEAR", "game/build.py"),
        (code(0x0201CA40), "polipo-far.bin", "game, the rest of the code and the constants", "game/build.py"),
        (code(0x0207EF08), "polipo-task.bin", "task 5 handlers -> game", "game/build.py"),
        (code(0x0207EF14), "polipo-window.bin", "task 5 window descriptor", "game/build.py"),
        (res(20), "res-020.bin", "audiobook player background (slot of a game picture)", "tools/mkpicture.py"),
    ] + [(res(n), "res-%03d.bin" % n, "main menu picture %d" % n, "tools/mkpicture.py") for n in range(38, 45)] + [
        (res(69), "res-069.bin", "power-off picture", "tools/mkpicture.py"),
        (res(70), "res-070.bin", "power-on picture", "tools/mkpicture.py"),
    ]


def load(path):
    with open(path, "rb") as f:
        return f.read()


def sectors(lo, hi):
    return list(range(lo & ~(SECTOR - 1), hi, SECTOR))


def verify(stock, image_path):
    image = load(image_path)
    want = bytearray(stock)
    ok = True
    print("flash image: %s\n  sha256 %s" % (os.path.relpath(image_path, ROOT), hashlib.sha256(image).hexdigest()))
    print("\n%-22s %-9s %7s  %-20s %s" % ("file", "offset", "bytes", "sectors", "in the image"))
    for off, name, what, _ in pieces(stock):
        blob = load(os.path.join(BUILD, name))
        want[off:off + len(blob)] = blob
        same = image[off:off + len(blob)] == blob
        ok &= same
        ss = sectors(off, off + len(blob))
        span = "%#x" % ss[0] if len(ss) == 1 else "%#x..%#x" % (ss[0], ss[-1])
        print("%-22s %#-9x %7d  %-20s %s   %s" % (name, off, len(blob), span, "yes" if same else "NO", what))
    other = [s for s in range(0, len(image), SECTOR) if image[s:s + SECTOR] != want[s:s + SECTOR]]
    changed = [s for s in range(0, len(image), SECTOR) if image[s:s + SECTOR] != stock[s:s + SECTOR]]
    print("\nsectors that differ from the backup of 10 December: %d" % len(changed))
    print("sectors that differ from 'backup + the pieces above': %s"
          % (", ".join("%#x" % s for s in other) or "none"))
    if other == [SETTINGS_SECTOR]:
        print("  (%#x is the settings sector, which the camera writes itself)" % SETTINGS_SECTOR)
    ok &= all(s == SETTINGS_SECTOR for s in other)
    print("first 0x3000 bytes (boot header and loader) as in the backup:", image[:0x3000] == stock[:0x3000])
    print("\nRESULT:", "the image is the backup plus exactly these pieces" if ok else "MISMATCH, see above")
    return 0 if ok else 1


def command(stock):
    print("sudo python3 -I tools/axsector.py /dev/sdX patch \\")
    print(" \\\n".join("    %#x:build/%s" % (off, name) for off, name, _, _ in pieces(stock)))
    print("# add --yes-write-flash to really write; without it the tool only lists the sectors")


def restore(stock):
    os.makedirs(BUILD, exist_ok=True)
    args = []
    for off, name, _, _ in pieces(stock):
        size = os.path.getsize(os.path.join(BUILD, name))
        out = "stock-" + name
        with open(os.path.join(BUILD, out), "wb") as f:
            f.write(stock[off:off + size])
        args.append("    %#x:build/%s" % (off, out))
    print("# the same ranges with the content of the backup of 10 December")
    print("sudo python3 -I tools/axsector.py /dev/sdX patch \\")
    print(" \\\n".join(args))


def main():
    stock = load(STOCK)
    action = sys.argv[1] if len(sys.argv) > 1 else "verify"
    if action == "verify":
        images = sorted(glob.glob(os.path.join(ROOT, "dump", "*", "flash-after.bin")))
        return verify(stock, sys.argv[2] if len(sys.argv) > 2 else images[-1])
    if action == "command":
        return command(stock)
    if action == "restore":
        return restore(stock)
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main())
