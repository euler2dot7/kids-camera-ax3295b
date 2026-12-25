# History: what was done, in order

Two days, 10 and 11 December 2026. Times are local, taken from tool output and the names of the
dump folders; those marked "about" were not recorded and are placed by what came before and after. "Owner" is the person the camera belongs to.

Each entry says what was done, what came out, and where the evidence is. Things that did not
work are kept: they explain why later steps look the way they do.

## 10 December: looking, backing up, first code

| Time | Step | Result | Evidence |
|---|---|---|---|
| morning | Camera plugged in. Kernel log: `0219:3280`, "GENERAL - AUDIO", SCSI "Buildwin Media-Player", a 31 GiB disk (the SD card) | Identified as a Buildwin chip of the AX329x family | [device.md](device.md) |
| 12:56 | `axprobe.py`: RAM, SRAM and boot ROM read through the vendor SCSI command `0xCD` | 2 MiB of RAM, read partly twice, identical | `dump/20261210-125638/` |
| 13:01 | `axflash.py`: flash backup. The firmware's own `spi_read` is called through a 20-byte stub placed in RAM | 4 MiB, read twice, identical. **This is the stock backup** | `dump/20261210-130158-flash/` |
| 13:05 | Layout worked out: header, loader, program, resource directory, 80 resources extracted | 38 JPEG, 15 BMP, 8 WAV, 19 other | [flash-layout.md](flash-layout.md), [resources.md](resources.md) |
| 13:10 | The SD-card updater read from the code | Erases the whole chip first, no checksum, no recovery. Decision: do not use it | [updater.md](updater.md) |
| afternoon | Volume: first reading was wrong (wrong task), corrected: one level 0..7, the music player has volume keys (long press), level 7 is 70 % of the DAC range | The owner confirmed the long press on the camera | [audio-volume.md](audio-volume.md), [settings-menu.md](settings-menu.md) |
| 14:20 | Everything collected in one project directory: notes, dumps, listing, tools | | this directory |
| 17:10 | Three analyses for a player of our own: tasks and windows, the stock music player and MP3 library, the file system | Enough to write code against the firmware | `internals-*.md` |
| 18:04 | `keytest.py`: a hand-assembled 876-byte program, a key-test screen behind the Game tile; `axload.py` to put code into RAM | Built | `player/keytest.py`, `tools/axload.py`, `tools/or1kasm.py` |
| 19:30 | Compiler for this CPU (GCC 14.2 patched to little-endian, no delay slots). Two failed builds: GCC 14's sources do not compile as C++20 with the host's GCC 16; then a stale configure cache | Third build succeeded, with `CXX="g++ -std=gnu++17"` | `toolchain/`, [howto.md](howto.md) |
| 19:35 | Key test loaded into RAM. Found on the way: **pulling the cable in USB mode switches the camera off**, so after loading, the camera is sent to its menu by calling `task_switch(6, 0)` over USB | Loaded; the camera left USB mode. The owner did not report what the screen showed (the camera was switched off before the next step) | [audiobook-player.md](audiobook-player.md) |
| 19:55 | **Audiobook player, first run from RAM** | "I select games and I see player, everything seems to work well" | `player/player.c` |

## 11 December: player finished and written, pictures, game

| Time | Step | Result | Evidence |
|---|---|---|---|
| 09:15 | Player build that saves positions to the card | `ABOOK.DAT` written by the camera, read on the PC: correct | [audiobook-player.md](audiobook-player.md) |
| 09:20 | Owner: skip directions the wrong way round; after a skip, and after a long press for volume, the sound stays off until pause and play | Cause found in the code: **the firmware's key click takes the audio output away** from the decoder; it spares only its own music player. And volume level 0 switches the output stage off | same |
| 09:33 | Fixed build: key click off while the player is open, lowest level 1, directions swapped | Checklist steps 1 to 14 all passed | [player-test-checklist.md](player-test-checklist.md) |
| 09:46 | Background picture, battery, speaker and pause symbols, long press = book from the beginning | "Yes everything ok now" | |
| 09:55 | `axsector.py` written: single flash sectors over USB with the firmware's own erase and program routines | | [flash-over-usb.md](flash-over-usb.md) |
| 10:00 | Fresh full read of the flash | Equal to the backup except five bytes in the settings sector | `dump/20261211-100001-before-player/` |
| 10:00 | **Trial:** a test pattern into the unused last sector, read back, erased | Passed; nothing else changed | `dump/20261211-100031-sector/report.json` |
| 10:01 | One byte changed in a game-only picture, then put back | Both rewrites verified | `…-100112-sector`, `…-100133-sector` |
| 10:02 | **Audiobook player written to flash** (3 sectors) | Verified; after a power cycle the owner: "everything works well" | `dump/20261211-100253-player-written/` |
| 10:20 | Power-off picture from `shotdown.png` (10 sectors) | Verified | `dump/20261211-102000-shutdown-picture/` |
| 10:29 | Power-on picture, menu with the player's icon, player background, player build using it (85 sectors) | Verified | `dump/20261211-102931-pictures-and-player-v2/` |
| about 10:40 | Game planned with the owner: scope, sound, keys for each of the seven levels | Plan approved; first to be tried from RAM | [polipo-game.md](polipo-game.md) |
| about 10:50 | Two analyses for the game: how the stock games draw; how to play sound from memory | Direct drawing into the screen buffer (which is rotated), own palette entries, instant notes | [internals-drawing-and-sound.md](internals-drawing-and-sound.md) |
| about 11:00 | `mkassets.py`: the game's card folder from the owner's project; `game/polipo.c` | 1.9 MB on the card | `build/POLIPO/` |
| about 11:05 | **Game, first run from RAM** | "Seems everything works as expected"; the praise after an answer was hard to hear; question about rungs that cannot be reached | |
| about 11:20 | Cheaper redraw (the voice was starved of processor time), unused rungs drawn pale | "Game is ok" | |
| 11:30 | New main menu from the owner's background and six tiles (62 sectors) | Verified | `dump/20261211-113039-menu-v2/` |
| 11:31 | Game re-laid so that its flash sectors hold nothing the camera needs to start; loaded into RAM once more | Owner said yes to writing it | |
| 11:35 | **Game written to flash** (5 sectors) | Verified. Not yet reported: the first start from flash | `dump/20261211-113454-game-written/` |
| later | Question about better photos | Working size appears to be 640x480, enlarged up to 48 megapixels; nothing changed | [photo-quality.md](photo-quality.md) |
| 25 December | Prepared for publication: owner's pictures moved to `art/`, `extract_resources.py`, and a PC host that plays all seven levels of the game with the unmodified `polipo.c` | Rebuilt after the move: still byte for byte what is in the camera | `game/host/`, `tools/axstate.py verify` |
| 11 December, later | This documentation; `axstate.py` and `build_all.py` | Rebuilt from sources, every piece is byte for byte what is in the camera | `tools/axstate.py verify` |

## What went wrong along the way, and what it taught

| What | Lesson, and where it ended up |
|---|---|
| The first volume analysis looked at the camera task's handler, not the music player's | The task table is the place to start; [code-map.md](code-map.md) lists every task and its message table |
| Pulling the USB cable was assumed to return to the menu; it powers the camera off | `axload.py --call`: a three-instruction routine of ours asks for the main menu |
| A "is the DAC running" check was about to be built on `audio_busy()` | That flag belongs to the click and jingle player, not to the MP3 decoder. The check was dropped before it ran |
| Sound died after key presses in the player | Key click off while our tasks are open (`0x020886fc + 7`) |
| Compiler build failed twice | The exact command is in [howto.md](howto.md) |
| The first game build put its code where the SD updater's sector and the USB task's helper live | Sector map in [flash-over-usb.md](flash-over-usb.md); the game was re-laid before it was written |
| Voice broke up during animations | Draw the fixed part of a screen once and copy it; no animation while the voice starts |
| After a USB session the camera does not see files the PC added | The game calls `fs_mount()` when it opens |

## Never done

- The manufacturer's updater was never run and no `DestBin.bin` was ever on the card.
- No photo or video on the card was opened, nor the 14 pictures stored in the flash after the
  resources.
- No other device was touched; every tool refuses anything that is not this camera.
