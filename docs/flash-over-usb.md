# Writing the flash over USB, one sector at a time

This is how every change of 11 December reached the camera. It replaces the manufacturer's
SD-card updater ([updater.md](updater.md)), which erases the whole chip before writing and was
judged too risky to use.

## The idea

- The flash is erased and written in **sectors of 4 KiB**. The camera does this itself whenever
  a setting is saved: `settings_save` (`0x020030d4`) calls `flash_sector_erase(addr)`
  (`0x020384f4`) and `flash_program(addr, buf, len)` (`0x02038458`) on sector `0x205000`.
- The USB vendor command `0xCD` ([device.md](device.md)) can call any routine with
  `(buffer, length, 24-bit parameter)`.
- The camera runs from RAM. While a flash sector is being rewritten, the running program does
  not depend on it; only the next power-on reads the flash again.

So `tools/axsector.py` calls those two routines for exactly the sectors that have to change,
checks each one by reading it back, and leaves the rest of the chip alone.

## What the tool does

1. Checks that the device is this camera and that the code it relies on (USB helpers, flash
   read, erase, program and wait routines, cache routines) equals the RAM snapshot.
2. Puts three stubs into RAM at `0x0201831c` (old game code that nothing of ours uses) and uses a
   512-byte buffer at `0x02018400`. The stubs only reorder arguments:

   ```
   read:     r6=r3; r3=r5; r5=r4; r4=r6; j 0x02038310    ; spi_read(offset, buf, len)
   program:  r6=r3; r3=r5; r5=r4; r4=r6; j 0x02038458    ; flash_program(offset, buf, len)
   erase:    r3=r5;                      j 0x020384f4    ; flash_sector_erase(offset)
   ```

3. Reads the whole flash (about 7 seconds) and keeps it as `flash-before.bin`.
4. Builds the wanted content: that copy with the given files laid over it. Ranges outside the
   allowed list are refused (old game code, our two task entries, resource data); so are the
   first three sectors (boot header, loader).
5. For each sector that differs: erase, check it reads as `FF`, program in 512-byte blocks,
   read back and compare. Up to three attempts; if all fail it writes the old content back and
   stops.
6. Reads the whole flash again, keeps it as `flash-after.bin`, and compares it with the wanted
   content.

Without `--yes-write-flash` it stops after step 4 and lists the sectors.

## What was done with it

| Time (11 Dec) | Written | Sectors | Folder in `dump/` |
|---|---|---|---|
| 10:00 | trial: pattern into the unused sector `0x3ff000`, read back, erased | 1 | `20261211-100031-sector` (report only) |
| 10:01 | one byte in a game-only picture, changed and put back | 1, twice | `…-100112-sector`, `…-100133-sector` (reports only) |
| 10:02 | audiobook player | `0x1d000`, `0x1e000`, `0x81000` | `20261211-100253-player-written` |
| 10:20 | power-off picture | `0x1ab000`..`0x1b4000` (10) | `20261211-102000-shutdown-picture` |
| 10:29 | power-on picture, menu pictures, player background, player update | 85 | `20261211-102931-pictures-and-player-v2` |
| 11:30 | menu pictures again (new design) | `0x12c000`..`0x169000` (62) | `20261211-113039-menu-v2` |
| 11:35 | game | `0x1b000`, `0x1e000`, `0x1f000`, `0x20000`, `0x81000` | `20261211-113454-game-written` |

Every sector verified at the first attempt, every time. 100 different sectors were written in
all; with the camera's own settings sector that makes the 101 that differ from the backup.

## Which sectors hold what

Flash offset = address − `0x02000000` + `0x2200` for the program. "Needed to start" means: if
this sector were lost, the camera would not reach the point where it can be repaired over USB.

| Sector | Holds | Needed to start? | Written by us |
|---|---|---|---|
| `0x0000`..`0x2000` | boot header, first-stage loader | yes | never; the tool refuses |
| `0x2000`..`0x19000` | program: boot code, tasks, drivers | yes | never |
| `0x1a000` | the end of the SD updater (runs at every start), then old game code | yes | never, on purpose |
| `0x1b000` | old game code only | no | game |
| `0x1c000` | old game code, then the start of `res_load_alloc`, which the USB task calls | for USB mode | never, on purpose |
| `0x1d000` | the end of `res_load_alloc` (32 bytes), then the audiobook player | for USB mode | player (twice) |
| `0x1e000` | audiobook player, then the game | no | player, game |
| `0x1f000`, `0x20000` | old game code only | no | game |
| `0x21000` | old game code, then timers and the message queue | yes | never, on purpose |
| `0x22000`..`0x80000` | program | yes | never |
| `0x81000` | the task tables of the whole firmware (among them the main menu's) | yes | 28 bytes for the player, 20 for the game |
| `0x82000`..`0x83000` | initial data, build stamp | yes | never |
| `0x84000` | resource directory | yes (every picture and text) | never |
| `0x84280`..`0x204f6a` | resources | no, with one caveat below | pictures |
| `0x205000` | settings | no | by the camera itself |
| `0x207000`..`0x30dfff` | pictures stored inside the camera | no | never |
| `0x30e000`..`0x3fffff` | empty | no | trial sector `0x3ff000`, left empty |

Caveat for pictures: the main menu opens at every normal start, and the power-on picture is
drawn before it. A picture that made the JPEG decoder hang (none has) would stop a normal start.
The way round is in the next section.

The two sectors written although the camera needs them, `0x1d000` and `0x81000`, could not be
avoided: the player was placed before this map existed, and the task tables are where a menu
tile is connected to its code. The game was placed after the map existed and uses neither
`0x1a000`, `0x1c000`, `0x1d000` nor `0x21000`.

## Risk, honestly

- A sector is empty between its erase and the end of its rewrite: a fraction of a second. If
  the camera lost power exactly then, that sector would stay empty. For the sectors marked "no"
  above, that costs a picture or one of our two programs. For `0x1d000` and `0x81000` it would
  cost the camera's ability to start or to enter USB mode.
- USB powers the camera during the write, so its battery does not matter. A pulled cable does.
- The stubs live in RAM that the stock firmware would execute only if a stock game were started,
  which is no longer possible from the menu.
- The tool cannot verify what it has not read back; it always reads back.

## If the camera does not start

1. **Switch it on with the USB cable already plugged in.** Read from the boot code
   (`boot_init`, call at `0x020002dc`, and `boot_main`, `0x02000508`): with USB power present
   the camera draws the battery picture instead of the power-on picture and goes to the USB task
   instead of the main menu. Seen in normal use: a camera switched on while plugged in comes up
   in USB mode. As a recovery it has not been needed, so it is not proven.
2. `python3 -I tools/axstate.py restore` and the printed `axsector.py` command.
3. If USB does not come up: the manufacturer's updater may still work, since its code and the
   boot code were never touched: a copy of `flash.bin` with a different time at `0x83fc4`, named
   `DestBin.bin`, in the card root ([updater.md](updater.md)). Never tried.
4. Last resort: a SOIC-8 clip, an SPI programmer and `flash.bin`.

## For a new change: checklist

1. Which flash offsets? (`tools/axstate.py command` for what exists; for code, address −
   `0x02000000` + `0x2200`.)
2. Which sectors is that, and what else is in them? (table above)
3. Tried from RAM, if it is code?
4. Dry run: are the listed sectors the expected ones, and no others?
5. Owner's go-ahead.
6. Write; wait for `Whole flash now equals the wanted content`; only then switch off.
7. `tools/axstate.py verify` on the new `flash-after.bin` (add the new piece to its list first).
