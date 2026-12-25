#!/usr/bin/env python3
"""Build a patched update image (DestBin.bin) from the camera's flash backup.

Only for firmware "20260914 V4.2" (flash sha256 a799e5d4...3ec998).

    python3 -I axpatch.py --wav-gain -10               # all 8 built-in sounds 10 dB quieter
    python3 -I axpatch.py --wav-gain -6 --only 49 50   # just the two long jingles
    python3 -I axpatch.py --max-volume 40              # cap speaker volume at 40 % (music too)
    python3 -I axpatch.py --boost                      # volume level 7 = full DAC scale (stock: 70 %)

The result is written to build/DestBin.bin, never to the
SD card. Copying it to the card root and switching the camera on makes the
camera erase its flash and write this file, so only do that deliberately.
"""
import argparse
import hashlib
import os
import struct
import time

FACTORY_SHA256 = "a799e5d405e8250873106f410accdd0b01cac18cf1b9c933a433967b2d3ec998"
RES_DIR = 0x84000          # resource directory: (offset, length) pairs relative to itself
STAMP = 0x83FC4            # build time "HH:MM:SS"; the updater flashes when it differs
CODE_FILE_BASE = 0x2200    # file offset = RAM address - 0x02000000 + 0x2200
WAV_IDS = (26, 29, 46, 47, 48, 49, 50, 51)

# dac_volume_raw(v) at RAM 0x02033ff4, the routine every volume change ends in:
#   if (v > 100) v = 100;  reg = v * 32767 / 100
CLAMP_CMP = (0x02034018, 0xBCA30064)   # l.sfleui r3, 100
CLAMP_SET = (0x02034024, 0x9CA00064)   # l.addi   r5, r0, 100
SCALE_DIV = (0x02034034, 0x9C800064)   # l.addi   r4, r0, 100
TOP_LEVEL_PCT = 70                     # menu and player stop at level 7 = 70


def file_off(ram_addr):
    return ram_addr - 0x02000000 + CODE_FILE_BASE


def resource(img, n):
    off, length = struct.unpack_from("<II", img, RES_DIR + 8 * n)
    return RES_DIR + off, length


def scale_wav(img, n, gain_db):
    start, length = resource(img, n)
    if img[start:start + 4] != b"RIFF" or img[start + 8:start + 12] != b"WAVE":
        raise SystemExit("resource %d is not a WAV" % n)
    pos = start + 12
    while img[pos:pos + 4] != b"data":
        pos += 8 + struct.unpack_from("<I", img, pos + 4)[0]
        if pos >= start + length:
            raise SystemExit("resource %d has no data chunk" % n)
    count = min(struct.unpack_from("<I", img, pos + 4)[0], start + length - pos - 8) // 2
    samples = struct.unpack_from("<%dh" % count, img, pos + 8)
    factor = 10 ** (gain_db / 20)
    scaled = [max(-32768, min(32767, round(s * factor))) for s in samples]
    clipped = sum(1 for s in scaled if s in (-32768, 32767))
    struct.pack_into("<%dh" % count, img, pos + 8, *scaled)
    peak_before, peak_after = max(map(abs, samples)), max(map(abs, scaled))
    return peak_before, peak_after, clipped


def patch_word(img, ram_addr, expect, new):
    off = file_off(ram_addr)
    have = struct.unpack_from("<I", img, off)[0]
    if have != expect:
        raise SystemExit("code at %#x is %#010x, expected %#010x" % (ram_addr, have, expect))
    struct.pack_into("<I", img, off, new)


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", default=os.path.join(here, "dump", "20261210-130158-flash", "flash.bin"))
    ap.add_argument("--wav-gain", type=float, metavar="DB", help="gain for built-in sounds in dB (negative = quieter)")
    ap.add_argument("--only", type=int, nargs="+", metavar="ID", help="limit --wav-gain to these resource ids")
    ap.add_argument("--max-volume", type=int, metavar="PCT", help="cap for the speaker volume, 1..100")
    ap.add_argument("--boost", action="store_true",
                    help="make volume level 7 full DAC scale instead of 70 %% (about +3 dB at every level)")
    args = ap.parse_args()
    if args.wav_gain is None and args.max_volume is None and not args.boost:
        ap.error("nothing to do: give --wav-gain, --max-volume or --boost")
    if args.boost and args.max_volume is not None:
        ap.error("--boost and --max-volume change the same instructions; use one")

    with open(args.source, "rb") as f:
        factory = f.read()
    if hashlib.sha256(factory).hexdigest() != FACTORY_SHA256:
        raise SystemExit("source is not the analysed factory image; refusing to patch")
    img = bytearray(factory)
    notes = []

    if args.wav_gain is not None:
        ids = args.only or WAV_IDS
        for n in ids:
            if n not in WAV_IDS:
                raise SystemExit("resource %d is not one of the sounds %s" % (n, list(WAV_IDS)))
            before, after, clipped = scale_wav(img, n, args.wav_gain)
            notes.append("sound %d: peak %d -> %d%s" % (n, before, after, ", %d samples clipped" % clipped if clipped else ""))

    if args.max_volume is not None:
        if not 1 <= args.max_volume <= 100:
            raise SystemExit("--max-volume must be 1..100")
        patch_word(img, CLAMP_CMP[0], CLAMP_CMP[1], (CLAMP_CMP[1] & ~0xFFFF) | args.max_volume)
        patch_word(img, CLAMP_SET[0], CLAMP_SET[1], (CLAMP_SET[1] & ~0xFFFF) | args.max_volume)
        notes.append("volume cap: 100 -> %d" % args.max_volume)

    if args.boost:
        # clamp at 70 and divide by 70: level 7 (70) -> 32767, nothing can exceed the 15-bit register
        for addr, word in (CLAMP_CMP, CLAMP_SET, SCALE_DIV):
            patch_word(img, addr, word, (word & ~0xFFFF) | TOP_LEVEL_PCT)
        notes.append("volume scale: level 7 = 100 %% of DAC range (was %d %%)" % TOP_LEVEL_PCT)

    old = bytes(img[STAMP:STAMP + 8])
    new = time.strftime("%H:%M:%S").encode()
    if new == old or new == factory[STAMP:STAMP + 8]:
        new = new[:-1] + (b"0" if new[-1:] != b"0" else b"1")
    img[STAMP:STAMP + 8] = new
    notes.append("build time stamp: %s -> %s" % (old.decode(), new.decode()))

    changed = [i for i in range(len(img)) if img[i] != factory[i]]
    out_dir = os.path.join(here, "build")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "DestBin.bin")
    with open(out, "wb") as f:
        f.write(img)
    for line in notes:
        print(line)
    print("%d bytes differ from factory, between %#x and %#x" % (len(changed), changed[0], changed[-1]))
    print("first 0x2200 bytes (header + loader) untouched:", bytes(img[:CODE_FILE_BASE]) == factory[:CODE_FILE_BASE])
    print("wrote %s  sha256 %s" % (out, hashlib.sha256(img).hexdigest()))


if __name__ == "__main__":
    main()
