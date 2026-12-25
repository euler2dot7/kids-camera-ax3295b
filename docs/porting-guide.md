# Porting guide: doing this to another camera

How to take a similar camera from "unknown USB stick" to "runs our code", using the methods that worked
on this one. The order matters: every step gives the next one something to stand on, and nothing
before step 9 can damage the camera permanently.

What this guide is based on: **one camera**, an AX3295B with firmware `20260914 V4.2`. The methods are
general; **the addresses are not**. Where something is a guess about other cameras, it says so.

## 0. What probably carries over, and what does not

| | Same chip family, other firmware | Other chip |
|---|---|---|
| Vendor command `0xCD`, helper table at `0x100` | likely: also documented for sibling cameras | no reason to expect it |
| OpenRISC, little-endian, no delay slots | likely | check |
| `BLDR` header, resource directory format | likely | no |
| Task table, message tables, window layouts | the same ideas, different addresses | the ideas only |
| Any address in `fw/`, `docs/`, `tools/` | **no, not even after a firmware update** | no |
| The method: snapshot, map, try in RAM, write by sector | yes | yes, with another way in |

Sibling projects worth reading first: [charmera-sboy](https://github.com/azbezd/charmera-sboy) (same USB id
and descriptors) and [hx3302b-x9s-camera](https://github.com/andrewspode/hx3302b-x9s-camera) (compiler, SDK).

## 1. Identify it from the outside

```
lsusb -v -d 0219:3280        # vendor, product, interfaces
lsblk -S                     # SCSI vendor and model
dmesg | tail -30
```

Ours says USB `0219:3280`, SCSI `Buildwin` / `Media-Player` / `1.00`. The same USB id is used by different
products, so it proves the family at most, never the firmware. Also look for a version screen in the
settings menu and photograph every menu while the camera is still stock.

## 2. Read memory, and only read

`tools/axprobe.py` sends one vendor command, `0xCD` with helper `0x118`, that returns bytes of the camera's
own memory. It refuses other USB ids and SCSI names, and it checks that the word at `0x118` really is an
OpenRISC jump before it goes on. For a camera with other strings, change `USB_ID`, `SCSI_ID` and the inquiry check,
after making sure that `/dev/sdX` is the camera.

An unknown command may hang the camera until it is switched off and on. Read the table at `0x100` first (512
bytes, twice, equal), then RAM, SRAM, boot ROM. Reading at an address that does not exist may hang it too, so
widen `READABLE` in small steps.

**Keep the raw files, with checksums, and never edit them.** Everything after this is worked out on the PC.

## 3. Find out what the CPU is

- Decode a few hundred words with `tools/third_party/charmera-sboy/or1k_inspect.py`. Right CPU and byte order:
  function ends (`44004800`, `l.jr r9`) at sensible distances, and calls that land just behind such an end.
- Delay slots: if the instruction *after* a call or jump belongs to the next statement, there are none.
- Firmware that runs from RAM is the lucky case: it can be changed while it runs, and a power cycle undoes it.
  Evidence here: the first `0x70000` bytes of RAM equal the flash from `0x2200` on.

## 4. Find `spi_read`, then back up the flash

The flash is not in the address space, so the firmware's own read routine has to do the work.

1. A flash driver asks the chip for its id with command `0x9F`. `tools/analysis/spi_scan.py` looks for functions that
   are called with the constant `0x9f`: that is the routine that sends one byte.
2. Its other callers, sorted by constant, are the driver: `0x03` read, `0x06` write enable, `0x05` status,
   `0x02` program, `0x20` sector erase, `0xD8` block erase, `0xC7`/`0x60` chip erase.
   **Label the last five at once**, so that nobody calls them by accident.
3. The vendor command calls a callback as `cb(buffer, length, 24-bit parameter)`; `spi_read` wants
   `(flash address, buffer, length)`. Five instructions in unused RAM swap the arguments
   ([device.md](device.md#flash-backup-axflashpy)).
4. Read everything **twice** and compare. The size shows itself where the addresses wrap around.

`tools/axflash.py` does this for our firmware. For another: new `SPI_READ`, `DCACHE_FLUSH`, helper targets,
`STUB_ADDR` (a RAM area that is all zero in your snapshot) and `FINGERPRINTS`.

> No backup, no further steps. Store a second copy on another machine.

## 5. Draw the map of the flash

| Look for | How | Here |
|---|---|---|
| Header, loader | first 512 bytes; `BLDR` at 4 | `0x0`..`0x2200` |
| Program | search the flash for the first bytes of RAM | `0x2200` |
| Offset formula | both ends of the match | `flash = RAM - 0x02000000 + 0x2200` |
| Build stamp | `strings -t x flash.bin` for a time and a date | `0x83fc4` |
| Resources | `FF D8 FF`, `RIFF`, `BM` in the image; then a list of `(offset, length)` pairs before the first of them | `0x84000`, 80 entries |
| Settings | save twice with one setting changed and compare | `0x205000` |
| Free space | long runs of `FF` | from `0x30e000` |

Candidate for the directory found? `tools/extract_resources.py FLASH.bin --dir OFFSET` accepts it only if the
whole list is consistent, and writes the files out.

Private data warning: a flash image can contain photos taken with the camera. Do not share it.

## 6. Read the program

`tools/analysis/gen.py` writes a listing in which names from `symbols.py` appear at every call. `xref.py x ADDRESS`
finds who uses an address, `callers.py ADDRESS` who calls a function. For a new firmware, change the paths and constants
at the top of these scripts and start `symbols.py` empty.

Good places to start, best first:

1. **Strings.** Task names (`Main menu`, `Audio Player`), file names, folder names. A string leads to the code
   that uses it.
2. **The task table.** Entries of `{name, arg, open, close, idle}`. This is the table of contents of the firmware.
   Skipping it cost us a wrong volume analysis: we read the wrong task's handler.
3. **Message tables.** Pairs of `{message id, handler}` right behind a task entry. Every key press goes through them.
4. **Resource numbers.** The power-on picture's number leads to the drawing code, a sound's number to the DAC.
5. **What the stock player does** to play a file is the recipe for playing one yourself, in the right order.

Write down for every claim whether it was *read in the code*, *seen on the camera* or *guessed*. Most of our
wrong turns were guesses that had quietly turned into facts.

## 7. Find a home for new code

New code needs four things: space, variables, an entry and a way out.

| Need | What we did |
|---|---|
| Space | gave up a stock feature (the games) and used its code area. Check **every** caller into the area: a 132-byte routine in the middle was used by the USB task |
| Variables | the old feature's variables; large buffers from the firmware's heap |
| Entry | replaced the three handlers of its task and its window descriptor. The main menu needed no change |
| Exit | `task_switch(main menu)`, after freeing and restoring all that was changed |

`player/fw.ld` and `game/game.ld` place the code, `fw/fw-symbols.ld` gives the linker the firmware's routines,
`player/fw.h` their C prototypes. So our C code calls the firmware like a library.

Compiler: [howto.md, step 4](howto.md#4-build-the-compiler-once). Compile a small function first and compare the
instructions with what the firmware itself uses; leave out options that bring in others.

## 8. Try it in RAM

`tools/axload.py` writes the code into the running camera, reads it back, resets the instruction cache and calls one
small routine that leaves USB mode for the menu. Switching off undoes everything.

Suggested order of programs, each answering a question:

1. **A key test** (`player/keytest.py`, 876 bytes): does a task of ours open, draw text, receive keys? Which key sends
   which message?
2. **A sound.** Then the same sound while keys are pressed: here the firmware's key click took the DAC away.
3. **A file** from the card. Then after the PC has changed the card.
4. The real program, in steps, with a written [test checklist](player-test-checklist.md).

Things that behaved differently from what one would expect, and may again:

| Seen here | So check |
|---|---|
| Pulling the cable switches the camera off | how to leave USB mode without losing the loaded code |
| The draw buffer is rotated by 90 degrees | `osd_rotation()` or its equivalent, before drawing |
| Volume 0 switches the output stage off | lowest usable level |
| Auto power off ignores your program | how the stock player holds it off |
| Redrawing the whole screen starves the MP3 decoder | draw what is fixed once and copy it |
| Very short MP3 clips never start | how full the ring must be before the DAC runs |

Logic and drawing can be tested without a camera at all: `game/host/` compiles the unmodified game for the PC
with stand-ins for the firmware's routines, plays every level and saves the screens.

## 9. Write to flash

From here on, mistakes can last. The two ways in:

- The manufacturer's updater. On this firmware it **erases the whole chip first**, checks nothing, and has no
  fallback. Read yours before you trust it.
- Single 4 KiB sectors over USB, with the routines the firmware uses to save its own settings:
  `tools/axsector.py`, explained in [flash-over-usb.md](flash-over-usb.md). This is what we used, every time.

Before the first write on a new firmware:

1. Find the erase and program routines through the function that saves the settings, and confirm the erase size.
2. Replace every address **and** the `ALLOWED` ranges in `axsector.py`. Keep the refusal of header and loader.
3. Make the sector table: what is in each sector, and would the camera reach USB mode without it?
   Place your code so that it shares no sector with anything needed to start.
4. Find the way back. Here: switched on with the cable in, the camera goes to USB mode without drawing the power-on
   picture or the menu. Check that yours does, *before* you need it.
5. Trial in an empty sector: write, read back, erase, compare the whole flash.
6. One byte in something unimportant, and back.
7. Then the smallest useful change. Dry run, write, full compare, power cycle.

Last resort for a camera that no longer starts: a SOIC-8 clip, an SPI programmer of the **right voltage**, and the
backup.

## 10. Pictures

The safest visible change, and a good first one:

- same size, same format (here 320x240, baseline JPEG, 4:2:0);
- **not longer than the original**, padded to the same length, so the directory stays untouched;
- keep bytes that share a sector with a neighbour as they are.

`tools/mkpicture.py` does all three; [pictures.md](pictures.md) explains the recipe byte by byte.

## What to change in the tools, in one place

| File | Holds |
|---|---|
| `tools/axprobe.py` | `USB_ID`, `SCSI_ID`, inquiry strings, memory regions |
| `tools/axflash.py` | helper targets, `SPI_READ`, `DCACHE_FLUSH`, stub address, fingerprints |
| `tools/axload.py` | `ICACHE_RESET`, `IMAGE_END`, `PROTECTED`, program offset |
| `tools/axsector.py` | erase and program addresses, `STUBS`, `BUF`, `ALLOWED`, `TRIAL_SECTOR`, flash size |
| `tools/axstate.py` | the list of installed pieces, settings sector, resource directory |
| `tools/mkpicture.py` | resource numbers, tile positions |
| `tools/analysis/` | paths, code length, `symbols.py` |
| `fw/fw-symbols.ld`, `player/fw.h` | every firmware routine and variable the C code uses |
| `player/build.py`, `game/build.py`, both `.ld` | code areas, task entries |

The fingerprints are what makes the tools refuse a camera they do not know. Recalculate them from **your**
snapshot; do not remove them.

## Ideas for this camera

- Remember level and scale of the game across power-off (`SAVE.DAT`).
- Checklist sections E and F of the player: auto power off, card pulled while playing.
- Photo quality: find the sensor type and the JPEG quality setting ([photo-quality.md](photo-quality.md)).
- Free the tools from fixed dump folder names, and move the addresses into one description file per firmware. That would
  be the first step towards supporting a second camera.
