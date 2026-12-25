#!/usr/bin/env python3
"""Try a patch in the camera's RAM over USB, without flashing anything.

Only for firmware "20260914 V4.2". The firmware runs from RAM (it is copied from
flash at power-on), so bytes written here change the running program until the
camera is switched off. Flash is never written; a power cycle undoes everything.

    udisksctl unmount -b /dev/sdX1
    sudo python3 -I tools/axload.py /dev/sdX --dry-run 0x0201c3d0:build/player.bin
    sudo python3 -I tools/axload.py /dev/sdX 0x0201c3d0:build/player.bin 0x0207f7e4:build/task.bin

Each ADDRESS:FILE is written in 64-byte pieces through the firmware's own USB
write helper, and every piece is read back and compared. Before a range is
overwritten it must still hold what the factory image has there, unless
--data is given for ranges the firmware changes at run time. After the last
write the instruction cache is reset.

If the camera misbehaves afterwards: hold the power key or press reset; the
factory program is loaded from flash again at the next power-on.
"""
import argparse
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import axprobe as ax  # noqa: E402
import axflash as af  # noqa: E402

ICACHE_RESET = 0x020283D4
RAM_BASE, RAM_END = 0x02000000, 0x02200000
CODE_FILE_BASE = 0x2200
# The flash image is copied to RAM up to here; beyond it RAM is not initialised from flash.
IMAGE_END = 0x02000000 + 0x81DC4
PIECE = 64
# Never write here: the USB code that is executing this very command, the flash
# driver, and the cache routines.
PROTECTED = [(0x020421D4, 0x02042430, "USB helpers"), (0x02038180, 0x02038600, "flash driver"),
             (0x020283D4, 0x02028510, "cache routines"), (0x0202B0F8, 0x0202B338, "SPI primitives")]


def parse(spec):
    addr, _, path = spec.partition(":")
    with open(path, "rb") as f:
        return int(addr, 0), f.read(), path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("device")
    ap.add_argument("writes", nargs="+", metavar="ADDRESS:FILE")
    ap.add_argument("--data", action="append", default=[], metavar="ADDRESS",
                    help="this range is run-time data: skip the 'still factory' check for it")
    ap.add_argument("--dry-run", action="store_true", help="check everything, write nothing")
    ap.add_argument("--call", metavar="ADDRESS",
                    help="after loading, call this address once (inside one of the files just loaded)")
    args = ap.parse_args()
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "dump", "20261210-130158-flash", "flash.bin"), "rb") as f:
        flash = f.read()
    with open(os.path.join(here, "dump", "20261210-125638", "ram-02000000.bin"), "rb") as f:
        snapshot = f.read()
    data_ranges = {int(a, 0) for a in args.data}
    jobs = [parse(s) for s in args.writes]
    for addr, blob, path in jobs:
        if not blob or addr % 4 or not (RAM_BASE <= addr and addr + len(blob) <= RAM_END):
            raise SystemExit("%s: bad address or empty file" % path)
        for lo, hi, what in PROTECTED:
            if addr < hi and lo < addr + len(blob):
                raise SystemExit("%s overlaps the %s; refusing" % (path, what))

    fd = None
    try:
        ax.check_identity(args.device)
        fd = os.open(args.device, os.O_RDONLY | os.O_NONBLOCK)
        table = ax.scsi_read(fd, ax.memory_cdb(0x100), 512)
        if (af.jump_target(table, af.HELPER_READ) != af.READ_TARGET
                or af.jump_target(table, af.HELPER_WRITE) != af.WRITE_TARGET):
            raise ax.Stop("SDK table does not match firmware 20260914 V4.2")
        for addr, size, name in af.FINGERPRINTS + [(ICACHE_RESET, 0x44, "icache reset")]:
            if ax.read_memory(fd, addr, size) != snapshot[addr - RAM_BASE: addr - RAM_BASE + size]:
                raise ax.Stop("code at %#x (%s) differs from the analysed snapshot" % (addr, name))
        print("Firmware code matches the analysed snapshot.", flush=True)

        for addr, blob, path in jobs:
            now = ax.read_memory(fd, addr, len(blob))
            if now == blob:
                print("%#010x %s: already loaded" % (addr, path))
                continue
            if addr not in data_ranges:
                if addr + len(blob) > IMAGE_END:
                    raise ax.Stop("%s is outside the program image; pass --data %#x if that is intended" % (path, addr))
                off = addr - RAM_BASE + CODE_FILE_BASE
                if now != flash[off:off + len(blob)]:
                    raise ax.Stop("%s: RAM at %#x is neither factory content nor this file" % (path, addr))
            if args.dry_run:
                print("%#010x %s: %d bytes would be written" % (addr, path, len(blob)))
                continue
            for o in range(0, len(blob), PIECE):
                piece = blob[o:o + PIECE]
                cdb = b"\xcd" + struct.pack("<III", af.HELPER_WRITE, addr + o, af.DCACHE_FLUSH) + b"\xff\xff\xff"
                af.scsi_write(fd, cdb, piece)
                if ax.read_memory(fd, addr + o, len(piece)) != piece:
                    raise ax.Stop("%s: piece at %#x did not read back; the camera's RAM is now partly patched, "
                                  "switch it off and on" % (path, addr + o))
            print("%#010x %s: %d bytes written and verified" % (addr, path, len(blob)), flush=True)
        if not args.dry_run:
            cdb = b"\xcd" + struct.pack("<III", af.HELPER_READ, 0xFFFFFFFF, ICACHE_RESET) + b"\xff\xff\xff"
            ax.scsi_read(fd, cdb, 4)
            print("Instruction cache reset. The patch lives until power-off.")
            if args.call:
                target = int(args.call, 0)
                if not any(addr <= target < addr + len(blob) and target % 4 == 0 for addr, blob, _ in jobs):
                    raise ax.Stop("--call address is not inside a loaded file")
                cdb = b"\xcd" + struct.pack("<III", af.HELPER_READ, 0xFFFFFFFF, target) + b"\xff\xff\xff"
                ax.scsi_read(fd, cdb, 4)
                print("Called %#x." % target)
        return 0
    except (ax.Stop, OSError) as e:
        print("STOPPED: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        return 1
    finally:
        if fd is not None:
            os.close(fd)


if __name__ == "__main__":
    sys.exit(main())
