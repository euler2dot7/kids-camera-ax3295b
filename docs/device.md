# Device and USB access

## Identity

| | |
|---|---|
| SoC | Buildwin AX3295B. Resource 74 in flash is the text `Ax3295B-V3.0` |
| CPU | OpenRISC OR1K, little-endian, no delay slots |
| RAM | at least 4 MiB from `0x02000000`: the firmware's heap ends at `0x023fec00`. The firmware is copied here from flash and runs from RAM; the snapshot covers the first 2 MiB |
| SRAM | below `0x10000`. The cache-flush routines skip addresses below `0x44000` |
| Boot ROM | at `0x00100000` (snapshot: `dump/20261210-125638/rom-00100000.bin`, `0x18000` bytes) |
| Flash | 4 MiB SPI NOR (size found by address wrap-around) |
| Display | driver string `st7789v`; UI pictures are 320x240 |
| Firmware | `20260914 V4.2`; build stamp `18:59:46`, `Sep 14 2026` at flash offset `0x83fc4` |

## USB

```
idVendor=0219, idProduct=3280
Product: GENERAL - AUDIO
SCSI:    Buildwin  Media-Player  1.00
```

Despite the product string, the only function is USB mass storage (interface 4, endpoint IN `0x81`,
OUT `0x01`). It exposes the SD card as a disk (`/dev/sda`, one partition). There is no separate
firmware-update or debug interface.

## Vendor SCSI command `0xCD`

The mass-storage code accepts a vendor command that calls helper routines through a jump table in
SRAM at `0x100` (saved as `dump/20261210-125638/sdk-table-00000100.bin`). This is how all dumps
were made. The command descriptor block is 16 bytes:

| Bytes | Meaning |
|---|---|
| 0 | `0xCD` |
| 1..4 | helper address, little-endian: `0x118` = read, `0x110` = write |
| 5..8 | memory address, or `FFFFFFFF` for the default buffer |
| 9..12 | callback address, or `FFFFFFFF` for none |
| 13..15 | 24-bit parameter passed to the callback |

- **Read helper** (`0x118`, jumps to `0x020422fc`): if the address is `FFFFFFFF` it uses the USB
  transmit buffer `0x8040`. If a callback is given it calls `cb(r3 = buf, r4 = len, r5 = param)`.
  Then it sends `len` bytes from `buf` to the host. With no callback this is a plain memory read.
- **Write helper** (`0x110`, jumps to `0x02042374`): receives `len` bytes from the host into `buf`,
  then calls `cb(buf, len, param)`.

Related state: vendor command state at `0x02089eac`, USB state at `0x02089e70` (transmit buffer
`0x8040`, receive buffer `0x8250`).

Since the write helper can store bytes anywhere in RAM and the callback can be any address, this
command can run arbitrary code on the camera. The flash backup below was the first use of that;
loading code into RAM (`axload.py`) and rewriting flash sectors (`axsector.py`) are the others.

## How the tools talk to it

From Linux, as root, with the `SG_IO` ioctl on the whole-disk device, after unmounting the card.
No extra packages are needed. `tools/axprobe.py` refuses to run unless sysfs shows vendor
`Buildwin`, model `Media-Player`, USB id `0219:3280`, a whole disk, and nothing mounted.

### RAM snapshot (`axprobe.py`)

Plain reads in 64-byte chunks: RAM `0x02000000` (2 MiB), SRAM `0x100..0x8000`, boot ROM
`0x00100000` (`0x18000` bytes). The first `0x40000` bytes of RAM were read a second time and were
identical. Result: `dump/20261210-125638/`.

### Flash backup (`axflash.py`)

The firmware's flash read routine is `spi_read(flash_addr, buf, len)` at `0x02038310`, but the
vendor command calls callbacks as `cb(buf, len, param)`. So the tool stores a 5-instruction
trampoline in unused RAM that reorders the arguments and jumps to `spi_read`:

```
021f0000: a8c30000  ori r6, r3, 0x0     ; r6 = buf
021f0004: a8650000  ori r3, r5, 0x0     ; r3 = flash offset (the 24-bit parameter)
021f0008: a8a40000  ori r5, r4, 0x0     ; r5 = len
021f000c: a8860000  ori r4, r6, 0x0     ; r4 = buf
021f0010: 03f920c0  j   0x02038310      ; spi_read
```

Each read command then looks like `CD | 0x118 | buf 0x021F1000 | callback 0x021F0000 | offset`,
512 bytes at a time. The read buffer is in main RAM because the firmware's bulk SPI read uses DMA
and the firmware itself always reads into main RAM.

Safety checks in the tool:

- the code it relies on (USB helpers, `spi_read`, cache flush, SPI primitives) must match the RAM
  snapshot byte for byte;
- the RAM around `0x021F0000` must be all zero before the trampoline is stored;
- the trampoline is read back and verified before first use and before every single read;
- flash offset 0 must carry the `BLDR` signature;
- the whole flash is read twice and the two copies compared.

`axflash.py` never references the erase and program routines of the flash driver. The one tool that
does is `axsector.py`, described in [flash-over-usb.md](flash-over-usb.md).
