# How to: every step that worked, as a procedure

All commands are run from the top directory of the project. `/dev/sdX` is the camera as a disk; on
the PC used it was `/dev/sda`, with the card as `/dev/sda1`. The tools refuse any device that is not
this camera with this firmware (`20260914 V4.2`).

Conventions:

- **Camera in USB mode**: switch the camera on, wait for the main menu, plug the cable in. The
  camera shows its USB screen and the PC sees a disk.
- **Unmount the card first** before any tool that talks to the camera:
  `udisksctl unmount -b /dev/sdX1`. The tools use raw SCSI commands on the whole disk and refuse
  to run while a partition is mounted.
- The tools that talk to the camera need root (`sudo`).

## 1. Read the camera's memory

```
sudo python3 -I tools/axprobe.py /dev/sdX
```

Reads RAM `0x02000000` (2 MiB), SRAM and boot ROM into `dump/<time>/`. Read-only. Takes a few
minutes (64 bytes per command). Done once, 10 December 12:56.

## 2. Back up the flash

```
sudo python3 -I tools/axflash.py /dev/sdX
```

Reads the 4 MiB flash twice into `dump/<time>-flash/` and compares. Puts a 20-byte routine into
the camera's RAM (gone at power-off); never writes flash. Done once, 10 December 13:01; that
file is the stock backup everything else refers to.

A quicker full read (7 seconds) is part of every `axsector.py` run; its `flash-before.bin` is a
fresh backup.

### Names of the dump folders

The tools look for the two snapshots under the names they got here. After a fresh clone, make your
own and rename them:

```
mv dump/<time of axprobe>        dump/20261210-125638
mv dump/<time of axflash>-flash  dump/20261210-130158-flash
python3 -I tools/extract_resources.py         # writes resources/ next to flash.bin
```

`axflash.py` already needs the first one, so rename that before step 2. `dump/` is ignored by git:
it is the manufacturer's firmware, and it contains pictures stored inside the camera.

## 3. Regenerate the listing and the resource table

```
python3 -I tools/analysis/gen.py
python3 -I tools/analysis/xref.py d 0x02017dec 0x02017f40     # disassemble a range
python3 -I tools/analysis/xref.py x 0x0206e334                # who refers to an address
python3 -I tools/analysis/callers.py 0x02044390               # who calls a function
```

## 4. Build the compiler (once)

The CPU is OpenRISC, but little-endian and without delay slots; no stock compiler does both. The
scripts in `tools/third_party/hx3302b/toolchain/` download binutils 2.43.1, GCC 14.2.0 and newlib
from the GNU servers (fixed checksums), apply nine small edits and build. About 6 GB while building.

```
CXX="g++ -std=gnu++17" sh tools/third_party/hx3302b/toolchain/setup.sh "$PWD/toolchain"
```

- `CXX=…gnu++17` is needed when the host compiler is GCC 15 or newer: GCC 14's own sources do
  not compile as C++20.
- If a build was started without it, delete
  `tools/third_party/hx3302b/out/deps/toolchain-src/build-binutils` and `build-gcc` first, or
  configure refuses the changed setting.
- `tools/third_party/hx3302b/out/` (3.7 GB) can be deleted afterwards.
- GCC looks for a linker named `ld`; ours is `or1kle-elf-ld`, so the build scripts here compile
  with `-c` and call the linker themselves.
- Compile flags that match the firmware's own code: `-Os -fno-pic -mhard-div -mhard-mul -msfimm
  -mshftimm -ffreestanding -fno-builtin`. Do not enable `-mcmov`, `-msext` or `-mror`: the
  firmware never uses those instructions, so they are untested on this chip.

## 5. Build everything and check it against the camera

```
python3 -I tools/build_all.py            # pictures, player, game; then axstate.py verify
python3 -I tools/build_all.py --assets   # also the game's card folder (needs ffmpeg and ~/work/polipo-rosso)
```

The game's sounds and font come from <https://github.com/euler2dot7/polipo-rosso>; clone it there, or
give its path to `tools/mkassets.py`.

The last lines must read `RESULT: the image is the backup plus exactly these pieces`. Single parts:

```
python3 -I tools/mkpicture.py                          # build/res-*.bin and previews
python3 -I player/build.py -DFEATURE_BOOKMARK_FILE     # build/player-*.bin
python3 -I game/build.py                               # build/polipo-*.bin
python3 -I tools/mkassets.py                           # build/POLIPO/
```

## 6. Try code in the camera's RAM (nothing is written to flash)

The program runs from RAM, so parts of it can be replaced in the running camera. Camera in USB
mode, card unmounted:

```
# the audiobook player
sudo python3 -I tools/axload.py /dev/sdX --data 0x207f7ec --data 0x207f7f8 --data 0x201ae20 --call <go_menu> \
    0x0201ae20:build/player-code.bin 0x0207f7ec:build/player-task.bin 0x0207f7f8:build/player-window.bin

# the game
sudo python3 -I tools/axload.py /dev/sdX --data 0x207ef08 --data 0x207ef14 --data 0x2018e00 --data 0x201ca40 --call <go_menu> \
    0x02018e00:build/polipo-code.bin 0x0201ca40:build/polipo-far.bin 0x0207ef08:build/polipo-task.bin 0x0207ef14:build/polipo-window.bin
```

- Each build script prints its own command with the right `<go_menu>` address.
- `--data ADDR` tells the tool that the range may hold something other than stock content (it
  does, now that player and game are in flash). Without it the tool insists on stock content.
- `--call` runs a three-instruction routine inside the loaded code that asks for the main menu.
  It is needed because **pulling the cable in USB mode switches the camera off**, which would
  lose the loaded code. After the call the camera shows its menu with the cable still in.
- `--dry-run` checks everything and writes nothing.
- To load again: unplug and replug the cable (camera on) to get back into USB mode.
- Switching the camera off restores what is in flash.

## 7. Write to flash, sector by sector

Read [flash-over-usb.md](flash-over-usb.md) first. Camera in USB mode, card unmounted.

```
# what would be written? (reads the whole flash, writes nothing)
sudo python3 -I tools/axsector.py /dev/sdX patch OFFSET:FILE [OFFSET:FILE …]

# write
sudo python3 -I tools/axsector.py /dev/sdX patch OFFSET:FILE [OFFSET:FILE …] --yes-write-flash
```

- Offsets are flash offsets. For code: address − `0x02000000` + `0x2200`.
- The tool reads the whole flash, applies the files to that copy, rewrites only the 4 KiB
  sectors that differ (erase, program, read back, up to three attempts), reads the whole flash
  again and compares. Before and after are kept in `dump/<time>-sector/`.
- It refuses the boot header and loader, and any range outside the old game code, the two task
  entries we use and the resource data.
- **Keep the camera switched on until the tool has printed
  `Whole flash now equals the wanted content`.** Then switch it off and on.
- On a camera that has never been written this way, run the trial first:
  `sudo python3 -I tools/axsector.py /dev/sdX trial --yes-write-flash`
  (a test pattern into the unused last sector, read back, erased again).

## 8. Install everything on a camera with stock firmware

```
python3 -I tools/build_all.py
python3 -I tools/axstate.py command       # prints one axsector.py command with all 17 pieces
```

Run the printed command without and then with `--yes-write-flash`. Copy `build/POLIPO/` to the
root of the card for the game. The player needs only a folder `MP3/` with the books.

## 9. Put stock content back

```
python3 -I tools/axstate.py restore       # writes build/stock-*.bin, prints the command
```

That restores every range we changed. For a single part, use only its lines: for example the
four `polipo-*` lines bring the stock music player back, the three `player-*` lines the games
(their pictures in resource 20 would also have to be restored for them to look right).

## 10. Change a picture

Replace the PNG in `art/` (`boot.png`, `shotdown.png`, `bg_player.png`,
`main page background.png`, or a tile), then:

```
python3 -I tools/mkpicture.py                    # look at build/preview-*.png
python3 -I tools/axstate.py command              # take the res-*.bin lines you need
```

and write those with `axsector.py` (step 7). Pictures cannot be tried from RAM: the camera reads
them from flash each time it shows them. Details and limits: [pictures.md](pictures.md).

## 11. Change the audiobook player or the game

Edit `player/player.c` or `game/polipo.c`, build (step 5), try from RAM (step 6), and only when it
behaves, write it (step 7) with the lines `axstate.py command` prints for it. The two share flash
sector `0x1e000`; the linker scripts keep them apart (`player/fw.ld`, `game/game.ld`).

### Look at the game without a camera

```
python3 -I game/host/render.py                # plays all levels on the PC, writes docs/img/game-*.png
```

It compiles the unmodified `game/polipo.c` with stand-ins for the firmware routines. Needs `build/POLIPO/`
and a gcc that can build 32-bit programs. It shows logic and drawing; not sound, speed or memory.

## 12. Put books and game files on the card

- Books: MP3 files in `MP3/`. Plain names without accents show correctly. Up to 64 books.
- Game: copy `build/POLIPO/` to the card root.
- **After copying files with the camera in USB mode**, the camera's own view of the card is
  stale until it is switched off and on. The game remounts the card itself when it opens; the
  player does not.

## 13. If something goes wrong

| Situation | What to do |
|---|---|
| Loaded code (step 6) freezes the camera | switch it off and on; RAM is reloaded from flash |
| `axsector.py` reports a sector that would not verify | it has already tried three times and then put the old content back; **leave the camera on** and run the command again |
| The camera does not start after a flash write | switch it on with the USB cable already plugged in: it goes straight to USB mode without drawing the power-on picture or the menu. Then step 9 |
| USB mode does not come up either | SOIC-8 clip, SPI programmer, `dump/20261210-130158-flash/flash.bin` |
