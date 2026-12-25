# The SD-card updater (`DestBin.bin`)

Read from the code of `sd_update` at `0x02017dec`. **Never run on this camera.**

## When it runs

At every power-on. The boot function (`0x020004e0`) calls, in this order:

1. `0x020000bc`: hardware init, then draws the boot picture (see [pictures.md](pictures.md));
2. `0x02005ac8`;
3. `0x02017dec`, the updater.

## What it does

1. Opens `DestBin.bin` in the root of the SD card. If there is none, it returns and the camera
   starts normally.
2. Reads the `0x28`-byte build stamp at offset `0x83fc4` from the flash and from the file.
3. Updates only if the **time string or the date string differs**. That comparison is the only
   check. There is no checksum, CRC, signature or size check. (The "CRC check failed" text in the
   firmware belongs to the MP3 decoder.)
4. Erases the flash: chip erase, or 4 KiB sector erases as a fallback.
5. Writes the file from offset `0x200` onward in `0x1000`-byte chunks, then the first `0x200`
   bytes (the header) last.
6. Reads the flash back and compares it with the file in `0x800`-byte chunks.
7. Reboots.

## File format

`DestBin.bin` is a raw flash image: file offset equals flash offset. So a valid update file is
`flash.bin` with the wanted bytes changed and a different time at `0x83fc4`. `tools/axpatch.py`
does exactly that: it refuses any source whose sha256 is not the factory backup, applies the
changes, replaces the time stamp with the current `HH:MM:SS`, and writes `build/DestBin.bin` on the
PC. Because the stamp is the only trigger, the same file is ignored on the next boot once flashed.

Going back to stock works the same way: once a patched image is in the camera, its stamp differs
from the factory one, so the unmodified `flash.bin`, copied to the card as `DestBin.bin`, is
accepted as an update. (On the camera as it is now, `flash.bin` would be ignored: same stamp.)

## Risk

- **Erase comes first.** If power fails, the card is pulled, or the card misreads between the
  erase and the end of the write, the camera has no firmware. The header is written last,
  presumably so that a half-written flash is not taken for a valid one, but what the boot ROM
  does then is unknown and there is no second copy to fall back to.
- **No USB recovery is known.** The USB access used for the backup lives in the main firmware.
  Whether the boot ROM offers any USB loader was not investigated.
- **A bad image boots as far as it can.** With no checksum, a wrong patch is flashed as happily as
  a right one.
- **The boot picture is drawn before the update check.** If a changed picture ever hung the
  decoder, the camera would never reach the updater again.

## Recovery if it goes wrong

Open the case, attach a SOIC-8 clip and a cheap SPI programmer (CH341A or similar, with
`flashrom`) to the flash chip, and write `dump/20261210-130158-flash/flash.bin`. The chip type was
not read out; the firmware has a JEDEC-ID routine at `0x02038180` if that is needed later. Check
the chip's supply voltage before clipping on, since many CH341A boards drive 5 V signals.

## Before flashing anything

- Keep `flash.bin` and its sha256 (`a799e5d4...3ec998`) somewhere safe besides this directory.
- Charge the battery fully. Do not touch the camera until it has rebooted by itself.
- Change one thing at a time, so a problem can be traced to one change.
- Have the clip programmer at hand if losing the camera would matter.
- Delete `DestBin.bin` from the card afterwards.
