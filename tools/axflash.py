#!/usr/bin/env python3
"""Back up the SPI flash of the Buildwin camera, firmware build "20260914 V4.2".

Usage:
    udisksctl unmount -b /dev/sdX1
    sudo python3 -I axflash.py /dev/sdX

How: the firmware's own SPI read routine is spi_read(addr, buf, len) at
0x02038310, but the USB debug helper calls callbacks as cb(buf, len, param).
This tool stores a 20-byte trampoline in unused camera RAM that reorders the
arguments and jumps to spi_read, which fills a 512-byte scratch buffer next to
it (main RAM, as the firmware itself does). RAM only: it disappears at power-off. Nothing
here writes or erases flash; the erase/program routines are never referenced.

Every address below belongs to this one firmware build. The tool checks the
code at those addresses against the bytes seen in the RAM snapshot before it
does anything, and stops on any mismatch.
"""
import hashlib
import json
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import axprobe as ax  # noqa: E402

SG_DXFER_TO_DEV = -2

HELPER_READ, HELPER_WRITE = 0x118, 0x110
READ_TARGET, WRITE_TARGET = 0x020422FC, 0x02042374
SPI_READ = 0x02038310
DCACHE_FLUSH = 0x02028418
STUB_ADDR = 0x021F0000
BUF_ADDR = 0x021F1000  # scratch read buffer in the same unused RAM area
BLOCK = 512

# sha256 of code this tool relies on, taken from dump/20261210-125638/ram-02000000.bin
FINGERPRINTS = [
    (0x020421D4, 0x25C, "usb helpers"),
    (0x02038298, 0x140, "spi_read"),
    (0x02028418, 0x7C, "dcache flush"),
    (0x0202B0F8, 0x240, "spi byte/bulk primitives"),
]


def ori(d, a):
    return 0xA8000000 | (d << 21) | (a << 16)


def build_stub():
    rel = ((SPI_READ - (STUB_ADDR + 16)) // 4) & 0x3FFFFFF
    words = [ori(6, 3), ori(3, 5), ori(5, 4), ori(4, 6), rel]  # last: l.j spi_read
    return struct.pack("<5I", *words)


def scsi_write(fd, cdb, payload):
    import ctypes
    import fcntl
    cdb_buf = (ctypes.c_ubyte * len(cdb)).from_buffer_copy(cdb)
    sense = (ctypes.c_ubyte * 64)()
    data = (ctypes.c_ubyte * len(payload)).from_buffer_copy(payload)
    h = ax.SgIoHdr()
    h.interface_id = ord("S")
    h.dxfer_direction = SG_DXFER_TO_DEV
    h.cmd_len = len(cdb)
    h.mx_sb_len = 64
    h.dxfer_len = len(payload)
    h.dxferp = ctypes.cast(data, ctypes.c_void_p)
    h.cmdp = ctypes.cast(cdb_buf, ctypes.c_void_p)
    h.sbp = ctypes.cast(sense, ctypes.c_void_p)
    h.timeout = 3000
    fcntl.ioctl(fd, ax.SG_IO, h)
    if h.status or h.host_status or h.driver_status or h.resid:
        raise ax.Stop("write command failed: status=0x%02x host=0x%04x driver=0x%04x resid=%d"
                      % (h.status, h.host_status, h.driver_status, h.resid))


def jump_target(table, entry):
    word = struct.unpack_from("<I", table, entry - 0x100)[0]
    if word >> 26 != 0:
        raise ax.Stop("table entry %#x is not a jump" % entry)
    rel = word & 0x3FFFFFF
    if rel & 0x2000000:
        rel -= 0x4000000
    return (entry + rel * 4) & 0xFFFFFFFF


def spi_cdb(offset):
    if not 0 <= offset <= 0xFFFFFF - BLOCK:
        raise ax.Stop("flash offset out of range")
    return b"\xcd" + struct.pack("<III", HELPER_READ, BUF_ADDR, STUB_ADDR) + offset.to_bytes(3, "little")


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    dev = sys.argv[1]
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    snapshot = os.path.join(here, "dump", "20261210-125638", "ram-02000000.bin")
    with open(snapshot, "rb") as f:
        ref = f.read()
    out = os.path.join(here, "dump", time.strftime("%Y%m%d-%H%M%S") + "-flash")
    stub = build_stub()
    log = {"device": dev, "flash_writes": False, "ram_stub": {"address": hex(STUB_ADDR), "hex": stub.hex()}, "files": {}}
    fd = None
    rc = 1
    try:
        ax.check_identity(dev)
        os.makedirs(out)
        fd = os.open(dev, os.O_RDONLY | os.O_NONBLOCK)

        inq = ax.scsi_read(fd, bytes.fromhex("120000002400"), 36)
        if (inq[8:16].strip(), inq[16:32].strip(), inq[32:36].strip()) != (b"Buildwin", b"Media-Player", b"1.00"):
            raise ax.Stop("INQUIRY mismatch")

        table = ax.scsi_read(fd, ax.memory_cdb(0x100), 512)
        if jump_target(table, HELPER_READ) != READ_TARGET or jump_target(table, HELPER_WRITE) != WRITE_TARGET:
            raise ax.Stop("SDK table does not match firmware 20260914 V4.2")
        for addr, size, name in FINGERPRINTS:
            want = ref[addr - 0x02000000: addr - 0x02000000 + size]
            if ax.read_memory(fd, addr, size) != want:
                raise ax.Stop("code at %#x (%s) differs from the analysed snapshot" % (addr, name))
        print("Firmware code matches the analysed snapshot.", flush=True)

        def stub_present():
            return ax.read_memory(fd, STUB_ADDR, len(stub)) == stub

        if not stub_present():
            around = ax.read_memory(fd, STUB_ADDR - 0x400, 0x1800)
            if any(around):
                raise ax.Stop("RAM around %#x is in use; refusing to place the trampoline" % STUB_ADDR)
            cdb = b"\xcd" + struct.pack("<III", HELPER_WRITE, STUB_ADDR, DCACHE_FLUSH) + b"\xff\xff\xff"
            scsi_write(fd, cdb, stub)
            if not stub_present():
                raise ax.Stop("trampoline did not read back correctly; not executing it")
            print("Trampoline stored at %#x and verified." % STUB_ADDR, flush=True)

        def spi(offset):
            if not stub_present():
                raise ax.Stop("trampoline changed in RAM; stopping before executing it")
            return ax.scsi_read(fd, spi_cdb(offset), BLOCK)

        head = spi(0)
        with open(os.path.join(out, "flash-head.bin"), "wb") as f:
            f.write(head)
        print("Flash header:", head[:32].hex(), flush=True)
        if head[4:8] != b"BLDR":
            raise ax.Stop("no BLDR signature at flash offset 0; this is not the expected flash image")
        if spi(0) != head:
            raise ax.Stop("two reads of the flash header differ")

        size = None
        for cand in (0x80000, 0x100000, 0x200000, 0x400000, 0x800000):
            if spi(cand) == head:
                size = cand
                break
        if size is None:
            raise ax.Stop("could not find where the flash address space wraps (larger than 8 MiB?)")
        log["flash_size"] = size
        print("Flash size by address wrap: %d KiB" % (size // 1024), flush=True)

        images = []
        for name in ("flash.bin", "flash-repeat.bin"):
            buf = bytearray()
            with open(os.path.join(out, name), "wb") as f:
                for off in range(0, size, BLOCK):
                    part = spi(off)
                    f.write(part)
                    buf += part
                    if off % 0x20000 == 0:
                        print("  %s %#x / %#x" % (name, off, size), flush=True)
            images.append(bytes(buf))
        diff = sum(a != b for a, b in zip(*images))
        log["repeat_differing_bytes"] = diff
        if diff:
            raise ax.Stop("the two flash reads differ in %d bytes; keep both files, do not trust either" % diff)
        log["sha256"] = hashlib.sha256(images[0]).hexdigest()
        log["success"] = True
        rc = 0
        print("SUCCESS: flash read twice, identical. sha256 %s" % log["sha256"], flush=True)
    except (ax.Stop, OSError) as e:
        log["error"] = "%s: %s" % (type(e).__name__, e)
        print("STOPPED:", log["error"], file=sys.stderr, flush=True)
    finally:
        if fd is not None:
            os.close(fd)
        if os.path.isdir(out):
            for n in sorted(os.listdir(out)):
                with open(os.path.join(out, n), "rb") as f:
                    blob = f.read()
                log["files"][n] = {"bytes": len(blob), "sha256": hashlib.sha256(blob).hexdigest()}
            with open(os.path.join(out, "report.json"), "w") as f:
                json.dump(log, f, indent=2)
            if os.geteuid() == 0 and "SUDO_UID" in os.environ:
                uid, gid = int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"])
                for p in [out] + [os.path.join(out, n) for n in os.listdir(out)]:
                    os.chown(p, uid, gid)
            print("Output:", out, flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
