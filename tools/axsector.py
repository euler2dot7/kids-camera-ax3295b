#!/usr/bin/env python3
"""Rewrite single 4 KiB sectors of the camera's flash over USB. Firmware "20260914 V4.2" only.

THIS TOOL CHANGES THE FLASH. Unlike the SD-card update it never erases the whole
chip: one sector at a time is erased, written and read back while the camera
keeps running from RAM, so a bad write can be seen and repeated before anything
depends on it. The boot header and the loader are refused outright.

    udisksctl unmount -b /dev/sdX1

    # 1. harmless trial: write and erase an unused sector at the end of the flash,
    #    with a full read of the flash before and after
    sudo python3 -I tools/axsector.py /dev/sdX trial --yes-write-flash

    # 2. show which sectors a change would touch (writes nothing)
    sudo python3 -I tools/axsector.py /dev/sdX patch 0x1d020:build/player-code.bin ...

    # 3. do it
    sudo python3 -I tools/axsector.py /dev/sdX patch 0x1d020:build/player-code.bin ... --yes-write-flash

OFFSET:FILE pairs are flash offsets (RAM address - 0x02000000 + 0x2200 for code).
"patch" reads the whole flash first, applies the files to that copy, rewrites
only the sectors that differ, then reads the whole flash again and compares.
Every run keeps the flash content from before and after in dump/<time>-sector/.

How: the firmware's own routines, the ones it uses to save its settings:
flash_sector_erase(addr) at 0x020384f4 and flash_program(addr, buf, len) at
0x02038458, called through small argument-reordering stubs placed in the RAM
that holds the (unused) game code. Switch the camera off and on afterwards:
that RAM is then loaded from flash again.
"""
import argparse
import hashlib
import json
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import axprobe as ax  # noqa: E402
import axflash as af  # noqa: E402
from or1kasm import Asm  # noqa: E402

FLASH_SIZE = 0x400000
SECTOR = 0x1000
BLOCK = 512
FLASH_PROGRAM = 0x02038458
FLASH_SECTOR_ERASE = 0x020384F4
ICACHE_RESET = 0x020283D4
STUBS = 0x0201831C          # RAM of the old games' code, in a part nothing of ours uses (our game starts at 0x02018e00)
BUF = 0x02018400            # one 512-byte block, same area
TRIAL_SECTOR = 0x3FF000     # last sector of the flash, erased and unused
CODE_FILE_BASE = 0x2200
RAM_BASE = 0x02000000

# Flash ranges a patch may touch (start, end, what). Everything else is refused.
ALLOWED = [
    (0x1A51C, 0x1CF9C, "game code, first part"),
    (0x1D020, 0x21D90, "game code, second part"),
    (0x819EC, 0x81A08, "Game menu task handlers and window descriptor"),
    (0x81108, 0x81124, "music player task handlers and window descriptor"),
    (0x84280, 0x204F6A, "resource data (pictures, sounds)"),
]
EXTRA_FINGERPRINTS = [(0x020381E0, 0x420, "flash write, erase and wait routines"),
                      (ICACHE_RESET, 0x44, "icache reset")]


def build_stubs():
    a = Asm(STUBS)
    for name, target in (("read", af.SPI_READ), ("program", FLASH_PROGRAM)):
        a.label(name)                       # cb(buf, len, param) -> f(param, buf, len)
        a.ori(6, 3, 0); a.ori(3, 5, 0); a.ori(5, 4, 0); a.ori(4, 6, 0); a.j(target)
    a.label("erase")                        # cb(buf, len, param) -> f(param)
    a.ori(3, 5, 0); a.j(FLASH_SECTOR_ERASE)
    return a.assemble(), a.labels


class Camera:
    def __init__(self, dev, root):
        self.root = root
        with open(os.path.join(root, "dump", "20261210-125638", "ram-02000000.bin"), "rb") as f:
            snapshot = f.read()
        with open(os.path.join(root, "dump", "20261210-130158-flash", "flash.bin"), "rb") as f:
            self.factory = f.read()
        ax.check_identity(dev)
        self.fd = os.open(dev, os.O_RDONLY | os.O_NONBLOCK)
        table = ax.scsi_read(self.fd, ax.memory_cdb(0x100), 512)
        if (af.jump_target(table, af.HELPER_READ) != af.READ_TARGET
                or af.jump_target(table, af.HELPER_WRITE) != af.WRITE_TARGET):
            raise ax.Stop("SDK table does not match firmware 20260914 V4.2")
        for addr, size, name in af.FINGERPRINTS + EXTRA_FINGERPRINTS:
            if ax.read_memory(self.fd, addr, size) != snapshot[addr - RAM_BASE: addr - RAM_BASE + size]:
                raise ax.Stop("code at %#x (%s) differs from the analysed snapshot" % (addr, name))
        self.stubs, self.labels = build_stubs()
        now = ax.read_memory(self.fd, STUBS, len(self.stubs))
        if now != self.stubs:
            off = STUBS - RAM_BASE + CODE_FILE_BASE
            if now != self.factory[off:off + len(self.stubs)]:
                raise ax.Stop("RAM at %#x holds neither the game code nor our stubs "
                              "(something else was loaded there: switch the camera off and on)" % STUBS)
            self.ram_write(STUBS, self.stubs)
            self.call(ICACHE_RESET, 0xFFFFFFFF, 0, 4)
        print("Firmware matches; stubs in place at %#x." % STUBS, flush=True)

    def close(self):
        os.close(self.fd)

    def call(self, callback, buf, param, length):
        cdb = b"\xcd" + struct.pack("<III", af.HELPER_READ, buf, callback) + param.to_bytes(3, "little")
        return ax.scsi_read(self.fd, cdb, length)

    def ram_write(self, addr, data):
        for o in range(0, len(data), 64):
            piece = data[o:o + 64]
            cdb = b"\xcd" + struct.pack("<III", af.HELPER_WRITE, addr + o, af.DCACHE_FLUSH) + b"\xff\xff\xff"
            af.scsi_write(self.fd, cdb, piece)
            if ax.read_memory(self.fd, addr + o, len(piece)) != piece:
                raise ax.Stop("RAM write at %#x did not read back" % (addr + o))

    def stubs_ok(self):
        return ax.read_memory(self.fd, STUBS, len(self.stubs)) == self.stubs

    def flash_read(self, offset, size, label=""):
        if offset % BLOCK or size % BLOCK or offset + size > FLASH_SIZE:
            raise ax.Stop("bad flash read range")
        out = bytearray()
        for o in range(offset, offset + size, BLOCK):
            out += self.call(self.labels["read"], BUF, o, BLOCK)
            if label and o % 0x80000 == 0:
                print("  %s %#x / %#x" % (label, o, FLASH_SIZE), flush=True)
        return bytes(out)

    def flash_read_all(self, label):
        if not self.stubs_ok():
            raise ax.Stop("stubs changed in RAM")
        return self.flash_read(0, FLASH_SIZE, label)

    def sector_erase(self, sector):
        self.guard(sector)
        self.call(self.labels["erase"], 0xFFFFFFFF, sector, 4)

    def sector_program(self, sector, data):
        self.guard(sector)
        if len(data) != SECTOR:
            raise ax.Stop("sector data must be 4096 bytes")
        for o in range(0, SECTOR, BLOCK):
            self.ram_write(BUF, data[o:o + BLOCK])
            self.call(self.labels["program"], BUF, sector + o, BLOCK)

    def guard(self, sector):
        if sector % SECTOR or not 0x3000 <= sector < FLASH_SIZE:
            raise ax.Stop("refusing sector %#x (boot header and loader are never written)" % sector)
        if not self.stubs_ok():
            raise ax.Stop("stubs changed in RAM; nothing was written by this step")

    def sector_rewrite(self, sector, new, old):
        """Erase + program + verify, up to three times; on failure try to put the old content back."""
        for attempt in (1, 2, 3):
            self.sector_erase(sector)
            blank = self.flash_read(sector, SECTOR)
            if blank != b"\xff" * SECTOR:
                print("  %#x: not blank after erase (attempt %d)" % (sector, attempt), flush=True)
                continue
            if new != blank:
                self.sector_program(sector, new)
            if self.flash_read(sector, SECTOR) == new:
                return True
            print("  %#x: read-back differs (attempt %d)" % (sector, attempt), flush=True)
        print("  %#x: FAILED three times, restoring the old content" % sector, flush=True)
        self.sector_erase(sector)
        self.sector_program(sector, old)
        ok = self.flash_read(sector, SECTOR) == old
        print("  %#x: old content %s" % (sector, "restored" if ok else "NOT RESTORED - KEEP THE CAMERA ON"), flush=True)
        return False


def save(out, name, blob, log):
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, name), "wb") as f:
        f.write(blob)
    log["files"][name] = hashlib.sha256(blob).hexdigest()


def finish(out, log):
    if not os.path.isdir(out):
        return
    with open(os.path.join(out, "report.json"), "w") as f:
        json.dump(log, f, indent=2)
    if os.geteuid() == 0 and "SUDO_UID" in os.environ:
        uid, gid = int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"])
        for p in [out] + [os.path.join(out, n) for n in os.listdir(out)]:
            os.chown(p, uid, gid)
    print("Kept in", out)


def diff_sectors(a, b):
    return [s for s in range(0, FLASH_SIZE, SECTOR) if a[s:s + SECTOR] != b[s:s + SECTOR]]


def trial(cam, out, log, go):
    before = cam.flash_read_all("read before")
    save(out, "flash-before.bin", before, log)
    if before[TRIAL_SECTOR:] != b"\xff" * SECTOR:
        raise ax.Stop("the trial sector %#x is not empty; not touching it" % TRIAL_SECTOR)
    if not go:
        print("Dry run: would program a test pattern into %#x, read it back, erase it again." % TRIAL_SECTOR)
        return True
    pattern = b"".join(hashlib.sha256(b"axsector trial %d" % i).digest() for i in range(SECTOR // 32))
    cam.sector_program(TRIAL_SECTOR, pattern)
    got = cam.flash_read(TRIAL_SECTOR, SECTOR)
    print("program: %s" % ("pattern reads back" if got == pattern else "READ-BACK DIFFERS"), flush=True)
    log["program_ok"] = got == pattern
    mid = cam.flash_read_all("read after program")
    stray = [s for s in diff_sectors(before, mid) if s != TRIAL_SECTOR]
    log["stray_after_program"] = [hex(s) for s in stray]
    if stray:
        save(out, "flash-after-program.bin", mid, log)
        raise ax.Stop("sectors other than the trial sector changed: %s. KEEP THE CAMERA ON."
                      % ", ".join(hex(s) for s in stray))
    cam.sector_erase(TRIAL_SECTOR)
    after = cam.flash_read_all("read after erase")
    save(out, "flash-after.bin", after, log)
    log["erase_ok"] = after[TRIAL_SECTOR:] == b"\xff" * SECTOR
    log["identical_to_before"] = after == before
    print("erase: %s" % ("sector is empty again" if log["erase_ok"] else "SECTOR NOT EMPTY"))
    print("whole flash %s" % ("identical to before the trial" if after == before else
                              "DIFFERS in sectors %s. KEEP THE CAMERA ON." % ", ".join(map(hex, diff_sectors(before, after)))))
    return log["program_ok"] and log["erase_ok"] and after == before


def patch(cam, out, log, go, specs):
    before = cam.flash_read_all("read before")
    save(out, "flash-before.bin", before, log)
    want = bytearray(before)
    for spec in specs:
        off, _, path = spec.partition(":")
        off = int(off, 0)
        with open(path, "rb") as f:
            blob = f.read()
        if not blob or not any(lo <= off and off + len(blob) <= hi for lo, hi, _ in ALLOWED):
            raise ax.Stop("%s at %#x..%#x is outside the ranges this tool may write" % (path, off, off + len(blob)))
        want[off:off + len(blob)] = blob
        print("%#08x %s: %d bytes" % (off, path, len(blob)))
    want = bytes(want)
    sectors = diff_sectors(before, want)
    log["sectors"] = [hex(s) for s in sectors]
    print("%d sector(s) differ: %s" % (len(sectors), ", ".join(map(hex, sectors)) or "none"))
    if not sectors:
        return True
    if not go:
        print("Dry run: nothing written. Add --yes-write-flash to write.")
        return True
    save(out, "flash-wanted.bin", want, log)
    ok = True
    for s in sectors:
        good = cam.sector_rewrite(s, want[s:s + SECTOR], before[s:s + SECTOR])
        print("  %#x: %s" % (s, "written and verified" if good else "failed"), flush=True)
        if not good:
            ok = False
            break
    after = cam.flash_read_all("read after")
    save(out, "flash-after.bin", after, log)
    log["matches_wanted"] = after == want
    if after == want:
        print("Whole flash now equals the wanted content. Switch the camera off and on to use it.")
    else:
        print("FLASH DIFFERS from the wanted content in sectors %s. KEEP THE CAMERA ON."
              % ", ".join(map(hex, diff_sectors(after, want))))
    return ok and after == want


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("device")
    ap.add_argument("action", choices=("trial", "patch"))
    ap.add_argument("files", nargs="*", metavar="OFFSET:FILE")
    ap.add_argument("--yes-write-flash", action="store_true", help="really write; without it nothing is changed")
    args = ap.parse_args()
    if (args.action == "patch") != bool(args.files):
        ap.error("patch needs OFFSET:FILE arguments; trial takes none")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = os.path.join(root, "dump", time.strftime("%Y%m%d-%H%M%S") + "-sector")
    log = {"action": args.action, "write": args.yes_write_flash, "files": {}}
    cam = None
    try:
        cam = Camera(args.device, root)
        if args.action == "trial":
            ok = trial(cam, out, log, args.yes_write_flash)
        else:
            ok = patch(cam, out, log, args.yes_write_flash, args.files)
        log["success"] = bool(ok)
        return 0 if ok else 1
    except (ax.Stop, OSError) as e:
        log["error"] = "%s: %s" % (type(e).__name__, e)
        print("STOPPED:", log["error"], file=sys.stderr)
        return 1
    finally:
        if cam:
            cam.close()
        finish(out, log)


if __name__ == "__main__":
    sys.exit(main())
