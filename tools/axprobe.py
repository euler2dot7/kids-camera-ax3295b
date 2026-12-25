#!/usr/bin/env python3
"""Read-only memory snapshot of a Buildwin AX32xx camera over USB (Linux, SG_IO).

Usage:
    udisksctl unmount -b /dev/sdX1
    sudo python3 -I axprobe.py /dev/sdX

What it sends: standard INQUIRY, then the SDK debug read (vendor CDB 0xCD,
helper 0x118) that returns bytes of the camera's own memory. Every transfer is
device -> host. There is no flash write, no erase, no code upload.

Risk: the first 0xCD request is not guaranteed to exist on every firmware. On
an incompatible build the camera can hang until it is switched off and on
again (or its reset hole is pressed). The script stops at the first error.

Protocol taken from github.com/azbezd/charmera-sboy (docs/protocol.md), which
documents it for a camera with the same USB ID and descriptors.
"""
import ctypes
import fcntl
import hashlib
import json
import os
import struct
import sys
import time

SG_IO = 0x2285
SG_DXFER_FROM_DEV = -3
USB_ID = ("0219", "3280")
SCSI_ID = ("Buildwin", "Media-Player")
CHUNK = 64

# (name, base, size) in the order they are read: most valuable first.
REGIONS = [
    ("ram-02000000", 0x02000000, 0x200000),
    ("sram-00000100", 0x00000100, 0x7F00),
    ("rom-00100000", 0x00100000, 0x18000),
]
READABLE = [(0x100, 0x8000), (0x100000, 0x118000), (0x2000000, 0x2200000)]
VERIFY_BYTES = 0x40000


class Stop(Exception):
    pass


class SgIoHdr(ctypes.Structure):
    _fields_ = [
        ("interface_id", ctypes.c_int),
        ("dxfer_direction", ctypes.c_int),
        ("cmd_len", ctypes.c_ubyte),
        ("mx_sb_len", ctypes.c_ubyte),
        ("iovec_count", ctypes.c_ushort),
        ("dxfer_len", ctypes.c_uint),
        ("dxferp", ctypes.c_void_p),
        ("cmdp", ctypes.c_void_p),
        ("sbp", ctypes.c_void_p),
        ("timeout", ctypes.c_uint),
        ("flags", ctypes.c_uint),
        ("pack_id", ctypes.c_int),
        ("usr_ptr", ctypes.c_void_p),
        ("status", ctypes.c_ubyte),
        ("masked_status", ctypes.c_ubyte),
        ("msg_status", ctypes.c_ubyte),
        ("sb_len_wr", ctypes.c_ubyte),
        ("host_status", ctypes.c_ushort),
        ("driver_status", ctypes.c_ushort),
        ("resid", ctypes.c_int),
        ("duration", ctypes.c_uint),
        ("info", ctypes.c_uint),
    ]


def scsi_read(fd, cdb, size):
    cdb_buf = (ctypes.c_ubyte * len(cdb)).from_buffer_copy(cdb)
    sense = (ctypes.c_ubyte * 64)()
    data = (ctypes.c_ubyte * size)()
    h = SgIoHdr()
    h.interface_id = ord("S")
    h.dxfer_direction = SG_DXFER_FROM_DEV
    h.cmd_len = len(cdb)
    h.mx_sb_len = 64
    h.dxfer_len = size
    h.dxferp = ctypes.cast(data, ctypes.c_void_p)
    h.cmdp = ctypes.cast(cdb_buf, ctypes.c_void_p)
    h.sbp = ctypes.cast(sense, ctypes.c_void_p)
    h.timeout = 3000
    fcntl.ioctl(fd, SG_IO, h)
    if h.status or h.host_status or h.driver_status or h.resid:
        raise Stop(
            "command %s failed: status=0x%02x host=0x%04x driver=0x%04x resid=%d sense=%s"
            % (cdb.hex(), h.status, h.host_status, h.driver_status, h.resid,
               bytes(sense[: h.sb_len_wr]).hex())
        )
    return bytes(data)


def memory_cdb(address):
    return b"\xcd" + struct.pack("<III", 0x118, address, 0xFFFFFFFF) + b"\xff\xff\xff"


def read_memory(fd, address, size, sink=None, label=""):
    if not any(lo <= address and address + size <= hi for lo, hi in READABLE):
        raise Stop("range %#x+%#x is outside the known readable windows" % (address, size))
    out = bytearray()
    for off in range(0, size, CHUNK):
        part = scsi_read(fd, memory_cdb(address + off), min(CHUNK, size - off))
        out += part
        if sink:
            sink.write(part)
        if label and off % 0x20000 == 0:
            print("  %s %#x / %#x" % (label, off, size), flush=True)
    return bytes(out)


def sysfs(path):
    with open(path) as f:
        return f.read().strip()


def check_identity(dev):
    """Refuse anything that is not the camera: this must never run on a real disk."""
    name = os.path.basename(os.path.realpath(dev))
    base = "/sys/block/%s/device" % name
    if not os.path.isdir(base):
        raise Stop("%s is not a whole SCSI disk (give /dev/sdX, not a partition)" % dev)
    ident = (sysfs(base + "/vendor"), sysfs(base + "/model"))
    if ident != SCSI_ID:
        raise Stop("%s is %r, not the camera" % (dev, ident))
    node = os.path.realpath(base)
    while node != "/" and not os.path.exists(node + "/idVendor"):
        node = os.path.dirname(node)
    usb = (sysfs(node + "/idVendor"), sysfs(node + "/idProduct")) if node != "/" else None
    if usb != USB_ID:
        raise Stop("%s is USB %r, expected %r" % (dev, usb, USB_ID))
    with open("/proc/mounts") as f:
        mounted = [l.split()[0] for l in f if l.split()[0].startswith("/dev/" + name)]
    if mounted:
        raise Stop("unmount first: " + " ".join("udisksctl unmount -b " + m for m in mounted))
    return name


def validate_table(table):
    """The read helper at 0x118 must be an OpenRISC `l.j` to a plausible address."""
    word = struct.unpack_from("<I", table, 0x18)[0]
    if word >> 26 != 0:
        raise Stop("entry 0x118 is %#010x, not an OpenRISC jump: unknown memory layout" % word)
    rel = word & 0x3FFFFFF
    if rel & 0x2000000:
        rel -= 0x4000000
    target = (0x118 + rel * 4) & 0xFFFFFFFF
    if not any(lo <= target < hi for lo, hi in [(0x200, 0x8000), (0x100000, 0x118000), (0x2000000, 0x2200000)]):
        raise Stop("read helper jumps to implausible address %#x" % target)
    return target


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    dev = sys.argv[1]
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = os.path.join(here, "dump", time.strftime("%Y%m%d-%H%M%S"))
    log = {"device": dev, "flash_writes": False, "code_upload": False, "files": {}}
    fd = None
    rc = 1
    try:
        check_identity(dev)
        os.makedirs(out)
        fd = os.open(dev, os.O_RDONLY | os.O_NONBLOCK)

        inq = scsi_read(fd, bytes.fromhex("120000002400"), 36)
        ident = [inq[8:16].decode("ascii", "replace").strip(),
                 inq[16:32].decode("ascii", "replace").strip(),
                 inq[32:36].decode("ascii", "replace").strip()]
        print("INQUIRY:", ident, flush=True)
        if ident != ["Buildwin", "Media-Player", "1.00"]:
            raise Stop("INQUIRY does not match the studied camera")

        print("Reading SDK table (first vendor command)...", flush=True)
        table = scsi_read(fd, memory_cdb(0x100), 512)
        with open(os.path.join(out, "sdk-table-00000100.bin"), "wb") as f:
            f.write(table)
        if len(set(table)) < 8:
            raise Stop("SDK table looks blank; this firmware does not answer the debug read")
        if scsi_read(fd, memory_cdb(0x100), 512) != table:
            raise Stop("SDK table changed between two reads")
        target = validate_table(table)
        log["read_helper"] = hex(target)
        print("Read helper validated: 0x118 -> %#x" % target, flush=True)

        images = {}
        for name, base, size in REGIONS:
            path = os.path.join(out, name + ".bin")
            print("Reading %s (%d KiB)" % (name, size // 1024), flush=True)
            with open(path, "wb") as f:
                images[name] = read_memory(fd, base, size, sink=f, label=name)

        again = read_memory(fd, 0x02000000, VERIFY_BYTES)
        first = images["ram-02000000"][:VERIFY_BYTES]
        same = sum(a == b for a, b in zip(first, again))
        log["ram_head_repeat"] = {"bytes": VERIFY_BYTES, "identical_bytes": same}
        print("Repeat read of first %d KiB of RAM: %d of %d bytes identical"
              % (VERIFY_BYTES // 1024, same, VERIFY_BYTES), flush=True)
        log["success"] = True
        rc = 0
        print("Done. These are live memory snapshots, not a flashable image.", flush=True)
    except (Stop, OSError) as e:
        log["error"] = "%s: %s" % (type(e).__name__, e)
        print("STOPPED:", log["error"], file=sys.stderr, flush=True)
    finally:
        if fd is not None:
            os.close(fd)
        if os.path.isdir(out):
            for n in sorted(os.listdir(out)):
                p = os.path.join(out, n)
                with open(p, "rb") as f:
                    blob = f.read()
                log["files"][n] = {"bytes": len(blob), "sha256": hashlib.sha256(blob).hexdigest()}
            with open(os.path.join(out, "report.json"), "w") as f:
                json.dump(log, f, indent=2)
            if os.geteuid() == 0 and "SUDO_UID" in os.environ:
                uid, gid = int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"])
                for p in [os.path.dirname(out), out] + [os.path.join(out, n) for n in os.listdir(out)]:
                    os.chown(p, uid, gid)
            print("Output:", out, flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
