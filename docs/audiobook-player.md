# Audiobook player behind the Game icon: design and plan

Status 2026-12-11: **the player is in the camera's flash.** Written at 10:02 with
`tools/axsector.py` after the owner's go-ahead, verified by a full read, and confirmed by the owner
after a power cycle ("everything works well").
Checklist sections E and F (auto power off, resume after the camera's own power-off, card
removal) are still untested.

## Goal

A player made for audiobooks, started from the Game icon of the main menu, with a clearer screen
and simpler controls than the stock music player. The games are given up; the stock music player
stays as it is.

What an audiobook player needs that the stock player lacks:

- **Resume.** Remember, per book, where listening stopped, across power-off.
- **Skip back and forward** inside a long file. The stock player can only change track.
- **A readable screen**: book title, book number, elapsed and total time, play or pause.
- **No accidental loss of position** when a key is pressed.

## How it fits into the firmware

All of this comes from the three analysis notes: [internals-ui-tasks.md](internals-ui-tasks.md),
[internals-audio-player.md](internals-audio-player.md), [internals-filesystem.md](internals-filesystem.md).

| Piece | Approach |
|---|---|
| Entry | The main menu's Game icon starts task 7 ("Game menu"). We replace that task's three handlers and its window descriptor in place (`0x0207f7ec`, `0x0207f7f8`). The main menu is not touched |
| Code space | The games' code, `0x0201831c..0x0201fb8f`: 10,880 + 19,824 bytes free, with a 132-byte routine in the middle that must stay (`0x0201ad9c`, used by the USB task) |
| Variables | The games' variables, `0x020851f8..0x02085833` (1,596 bytes); larger buffers from the firmware heap |
| Screen | The firmware's window system: a layout table of labels, boxes and icons. Labels take plain text, so titles and times need no font of our own |
| Sound | The firmware's MP3 library: `mp3_lib_init`, `fs_open`, `mp3_play(fd, volume)`, `mp3_step()` from the task's idle handler, `mp3_pause`, `mp3_stop` |
| Files | `MP3/` folder, the firmware's FatFs layer. Bookmarks in one small fixed-size file in the card root |
| Keys | Six keys arrive as messages `0x1e`, `0x1f`, `0x27`, `0x26`, `0x24`, `0x2c`, each with event 0 pressed, 1 held, 2 released |

Things the player has to take care of itself:

- **Auto power off.** The firmware spares only the stock player. Ours must call `0x0200d134(1)`
  regularly while playing, or the camera switches off after the idle time. When paused we let it
  run: the camera then switches itself off after a few minutes, which suits bedtime listening.
- **Seeking.** The MP3 library has none. Plan: move the file position with `fs_lseek` and set the
  decoder's "bytes consumed" counter; the decoder finds the next frame by itself. Position is kept
  as a byte offset, which is exact for resume; times are computed from the bitrate. Untested.
- **Card removal** and the low-battery event must stop playback cleanly.

## Proposed controls (to be fixed after the key test)

| Key | Short press | Held |
|---|---|---|
| OK (`0x27`) | play / pause | |
| Arrows (`0x1e`, `0x1f`) | 30 seconds back / forward | volume, as in the stock player |
| `0x24` | previous book | |
| `0x2c` | next book | |
| Back (`0x26`) | save position, return to the main menu | power off (firmware) |

Every book keeps its own position, so changing book never loses the place. The position is saved
on pause, on changing book, on leaving, and once a minute while playing.

Proposed screen: title on two lines at the top, a large play or pause sign in the middle,
"book 3 of 7" under it, elapsed and total time with a progress bar at the bottom, volume in a corner.

## Stages

| Stage | What | Needs | State |
|---|---|---|---|
| 0 | Key-test screen behind the Game icon, loaded into RAM over USB | nothing but the camera | loaded once, result not yet known: `player/keytest.py` |
| 1 | Compiler for this CPU | 30 to 60 minutes of build time, 6 GB of disk | done: `toolchain/` (GCC 14.2.0, little-endian, no delay slots, checked on a test function) |
| 2 | Player in C, tried from RAM: list, play, pause, volume, skip, screen | stages 0 and 1 | runs on the camera (first test 2026-12-10); details to confirm |
| 3 | Positions kept on the card (`ABOOK.DAT`) | stage 2 working | written, switched off by default (`-DFEATURE_BOOKMARK_FILE`) |
| 4 | Flash it once it has proven itself in RAM | owner's go-ahead | done 2026-12-11, sector by sector over USB ([flash-over-usb.md](flash-over-usb.md)) |

### Testing without flashing

The firmware runs from RAM: it is copied from flash at power-on. `tools/axload.py` writes our code
into the running camera over USB and verifies it. Switching the camera off removes the patch.

Pulling the cable while the camera is in USB mode switches it off (USB task, message 2, handler
`0x0200df84`), which would lose the patch. So after loading, `axload.py --call ADDRESS` calls a
three-instruction routine of ours that asks for the main menu (`task_switch(6, 0)`). The camera
leaves USB mode with the cable still in; seen on 2026-12-10: the computer lost the USB device a
few seconds after the call. To load again, unplug and plug the cable (camera on).

If our code crashes or hangs, the camera may stop responding until it is reset or the battery is
disconnected. Before the first test, find the reset hole, if there is one.

### Stage 0: key test

`player/keytest.py` builds an 876-byte program, hand-assembled with `tools/or1kasm.py`. It shows

```
        KEY TEST
     pressed  1E
     held     1E
     released 1E
     BACK key exits
```

with the message id of the last key for each kind of event. It answers:

1. Does a RAM patch survive pulling the cable?
2. Does our own task, window and text appear, with a black background?
3. Which physical key sends which message?

Steps, with the camera switched on at the main menu and then connected by USB:

```
python3 -I player/keytest.py
udisksctl unmount -b /dev/sdX1
sudo python3 -I tools/axload.py /dev/sdX --data 0x207f7f8 --call 0x02018458 \
    0x0201831c:build/keytest-code.bin 0x0207f7ec:build/keytest-task.bin 0x0207f7f8:build/keytest-window.bin
```

The camera then shows its main menu. Choose Game, press every key short and long, and note what
each line shows.

### Stage 2: the player

```
python3 -I player/build.py          # prints the axload command for the result
```

`player/player.c` (about 500 lines) with `fw.h` and `fw.ld`, which name the firmware routines it
calls. It lists `MP3/` sorted by name, plays, pauses, skips 30 seconds by moving the file position
under the decoder, changes book and volume, keeps a position per book in memory, holds off auto
power off while playing, and stops at the end of a book. Checked so far only by the compiler and
by comparing the generated instructions with those the firmware itself uses.

### Stage 1: compiler

The CPU is OpenRISC, but little-endian and without delay slots, which no stock compiler supports.
The scripts in `tools/third_party/hx3302b/toolchain/` (from the hx3302b-x9s-camera project,
GPL-3.0) download binutils 2.43.1, GCC 14.2.0 and newlib from the GNU servers, check them against
fixed checksums, apply nine small text edits and build. The scripts were read before use. To build:

```
CXX="g++ -std=gnu++17" sh tools/third_party/hx3302b/toolchain/setup.sh "$PWD/toolchain"
```

The `CXX` setting is needed with a host GCC 15 or newer: GCC 14's own sources do not compile as
C++20. GCC looks for a linker called `ld`, so `player/build.py` runs `or1kle-elf-ld` itself.

Sources and build files go to `tools/third_party/hx3302b/out/` and can be deleted afterwards.

## Findings from the tests on the camera

**2026-12-10, first run.** Game opens the player; list, play, pause, time display work.

**2026-12-11, second run (position-saving build).** Reported by the owner:

| Seen | Cause | Change |
|---|---|---|
| Skip forward and back are the wrong way round | key guess | `0x1e` is now forward and volume up, `0x1f` back and volume down |
| After a skip the time jumps but the sound stays off until pause + play | **Key click.** The message pump (`0x02006444`) plays a click on every key through the same DAC (`key_sound`, `0x0200d248`), which takes the DAC away from the decoder. The firmware spares only task 5, the stock player | The player clears the "key sound" byte (`0x020886fc + 7`) while it is open and restores it when it closes |
| Holding an arrow for volume "stops playback" | The same click; and level 0 switches the output stage off (`0x0202cd60` clears the enable bits when the volume register is 0) | Same fix; the player's lowest level is now 1 |

`audio_busy()` (`0x0204429c`) is the busy flag of that click and jingle player, not of the MP3
decoder. It cannot be used to tell whether the book is audible.

**2026-12-11, third run (key click switched off).** Checklist steps 1 to 14 all passed
([player-test-checklist.md](player-test-checklist.md)): resume on entry, skipping both ways and
volume with the sound staying on, pause, book change with per-book positions, end of a book,
leaving and re-entering, stock functions afterwards. `ABOOK.DAT` written by the camera was read
on the PC and is correct (magic, last book, three positions, all on sector boundaries).

Keys as found on the camera:

| Key | Message | In the player |
|---|---|---|
| arrow, forward | `0x1e` | short: 30 s forward; held: volume up |
| arrow, back | `0x1f` | short: 30 s back; held: volume down (not below 1) |
| OK | `0x27` | play / pause |
| printer symbol | `0x2c` | next book |
| picture symbol | `0x24` | previous book |
| back | `0x26` | main menu; held: power off |

Not yet tested: sections E and F of the checklist (auto power off, positions across a power
cycle on the camera's own power-off, card removal).

**Background picture** (built, not yet seen on the camera): `BACKGROUND_RES` in `player.c` names a
JPEG resource; it is decoded and shown with the stock player's own routine, under a half-dark
layer (`0xf8`) so that white text stays readable. Set to 18, the stock player's picture.

## Making it permanent

`tools/axsector.py` rewrites single 4 KiB flash sectors over USB with the firmware's own
routines (`flash_sector_erase`, `flash_program`, the ones it uses to save settings), verifying
each sector by reading it back, and reading the whole flash before and after. The player needs
three sectors: `0x1d000`, `0x1e000` (code) and `0x81000` (task table). `player/build.py` prints
the command. 
### What was done on 2026-12-11

| Step | Result |
|---|---|
| Full read of the flash | equal to the backup of 10 December except 5 bytes in the settings sector `0x205000` |
| `trial`: pattern into the unused sector `0x3ff000`, read back, erase | pattern read back; no other sector changed; sector empty again; flash identical to before |
| One byte changed in a game-only picture (sector `0x100000`), then put back | both rewrites verified; flash identical to before |
| Player: sectors `0x1d000`, `0x1e000`, `0x81000` | each written and verified at the first attempt; whole flash equals "before + the three files"; 6,436 bytes differ, all inside the patched ranges; first `0x3000` bytes untouched |

A full read of the 4 MiB flash takes about 7 seconds with this tool.

The build that was written is the one tested in RAM (7,172 bytes, `-DFEATURE_BOOKMARK_FILE`,
background resource 18). Compared in RAM before writing: identical except the word at layout
`+0x24`, which the window system fills in at run time (pointer to the window descriptor).

To go back to the games: `axsector.py patch` with the three ranges cut from
`dump/20261211-100001-before-player/flash-before.bin`.

## Open questions

- Which printed key is which message (stage 0 answers this).
- Whether a hang can be ended without opening the camera (reset hole?).
- Whether seeking by file offset works cleanly with the firmware's decoder.
- Buffer alignment needed for card reads and writes from our own code.
- Whether the black window background works as assumed.
- Titles with accented letters: names come from the card in a Chinese code page; plain ASCII
  names are safe, others may show wrong characters.
