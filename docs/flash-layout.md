# Flash and memory layout

Source: `dump/20261210-130158-flash/flash.bin` (4 MiB).

## Flash map

| Offset | Size | Contents |
|---:|---:|---|
| `0x000000` | `0x200` | Header. Bytes 4..7 are `BLDR`. The updater writes this block last |
| `0x000200` | `0x2000` | First-stage loader (not analysed, never modified by our patches) |
| `0x002200` | about `0x7d000` | Main program: code, then constants and strings, then initial data. Loaded to RAM `0x02000000` |
| `0x083fc4` | `0x28` | Build stamp: time `18:59:46` at +0, date `Sep 14 2026` at +0x14 |
| `0x084000` | `0x280` | Resource directory, 80 entries |
| `0x084280` | to `0x204f6a` | Resources, packed with no gaps |
| `0x207000` | 14 x `0x14000` | 14 JPEGs, probably photos stored inside the camera. Not opened |
| `0x30e000` | to end | Erased (`FF`) |

Header, first 64 bytes:

```
00000200 424c4452 00010500 00000000 30313233 34353637 20040000 080c0000
00000002 11000000 06040000 00000000 67452301 67452301 00080000 0fc01303
```

## Address conversion

```
flash offset = RAM address - 0x02000000 + 0x2200
```

The first `0x70000` bytes of the RAM snapshot are identical to flash from `0x2200`. The first
difference is at RAM offset `0x7cf4c`, where variables that changed at run time begin. So patching
code means patching the same bytes in the flash image at the converted offset.

## Resource directory

At flash offset `0x84000`: 80 entries of 8 bytes each.

```
u32 offset   (little-endian, relative to 0x84000)
u32 length
```

Entry 0 starts at `0x84000 + 640`, right after the directory. Every resource ends exactly where
the next begins, and the last one ends at `0x204f6a`. Code refers to resources by their index.

Consequence for edits: a replacement must be **no longer than the original**. If it is shorter,
either pad it to the original length or update its length field. A longer one would need every
later resource moved and every later directory entry rewritten.

The full table is in [resources.md](resources.md). By type: 38 JPEG (17 photo frames at 640x360,
21 screens at 320x240), 15 BMP icons, 8 WAV sounds, 19 other binaries.

## Memory map

| Address | Contents |
|---:|---|
| `0x00000100` | SDK jump table in SRAM (entries `0x110`, `0x118` used by the USB vendor command) |
| `0x00008040`, `0x00008250` | USB transmit and receive buffers |
| `0x00100000` | Boot ROM |
| `0x02000000` | Main program (2 MiB RAM) |
| `0x021F0000` | Unused RAM (all zero in the snapshot), used for the backup trampoline and buffer |
