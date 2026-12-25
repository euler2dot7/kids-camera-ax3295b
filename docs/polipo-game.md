# «Il polipo rosso» on the camera

A port of the owner's game [polipo-rosso](https://github.com/euler2dot7/polipo-rosso) (GPL-3.0-or-later): a red octopus on an
eight-rung note ladder, seven levels, a piece of the song after each.

Status 2026-12-11, 11:35: **the game is in the camera's flash**, written with `tools/axsector.py`
after the owner's go-ahead. The build is the one the owner had just played from RAM (compared in
RAM before writing: identical except the word the window system fills in at run time). Not yet
confirmed: that it starts from flash after a power cycle. The card holds its files in `POLIPO/`.

## Where things are

| Path | What |
|---|---|
| `game/polipo.c` | the game: the original's `music`, `levels`, `questions`, `session`, `song` and effect runner, plus the six-key layer and the drawing |
| `game/assets.h` | ids of colours, pictures and voice clips; generated |
| `game/game.ld`, `game/build.py` | link script and build; `fw/fw-symbols.ld` and `player/fw.h` name the firmware routines (shared with the audiobook player) |
| `tools/mkassets.py` | builds `build/POLIPO/` from polipo-rosso: `POLIPO.DAT` (palette, 46 pictures, 11 piano notes as 16 kHz PCM, song timings), `V00..V22.MP3` (voice), `SD0..SD4.MP3`, `SR0..SR4.MP3` (the song in Do and Re: verse 1, verse 2, intervals, cadence, whole) |

Build and try:

```
python3 -I tools/mkassets.py            # then copy build/POLIPO to the card root
python3 -I game/build.py                # prints the axload command
```

Code, 12.7 KB, in two places chosen by flash sector so that writing the game to flash later touches
nothing the camera needs to start or to enter USB mode (`game/game.ld`):

| Part | RAM | Flash sectors | What else is in those sectors |
|---|---|---|---|
| functions marked `NEAR` (4,000 bytes) | `0x02018e00` | `0x1b000` | old game code only |
| everything else (8,652 bytes) | `0x0201ca40` | `0x1e000`, `0x1f000`, `0x20000` | the end of the audiobook player in `0x1e000`; old game code only in the other two |

Deliberately not used: sector `0x1a000` (end of the SD updater, which runs at every start),
`0x1c000` / `0x1d000` (a routine the USB task calls), `0x21000` (timers, message queue). The
audiobook player has no room left to grow behind it unless the game's main part is moved.

Task 5 is hooked at `0x0207ef08` (handlers) and `0x0207ef14` (window descriptor); in flash that is
sector `0x81000`, which holds the task tables of the whole firmware: the one sector of the game's
installation that the camera does need to start. It was rewritten once already, for the player.

## Keys

Arrow up is message `0x1e`, arrow down `0x1f` (the owner: the arrows sit one above the other).

| # | Level | On the camera |
|---|---|---|
| 1 | Su o giù? | arrow up = up, arrow down = down |
| 2 | Dove? (I, III, V) | a marker steps silently through the rungs in play; OK chooses |
| 3 | Cerca (I..V) | the arrows move the octopus in its cloud and each rung sounds; OK = "it is here" |
| 4, 5 | Trova (Do Re Mi; Do..Sol) | marker and OK, as level 2 |
| 6 | Che nota è? | the arrows move between the three bubbles and the voice says each name; OK chooses |
| 7 | Eco | each arrow press is one step of the walk; the first note needs no press |

Printer key: hear the question again. Back: home screen (from there: camera menu). Home: arrows
choose the level, OK plays, printer key Do/Re, picture key the song.

Rungs a level does not use are drawn pale and without their numeral (a camera addition: with keys
they cannot be reached, so they should not look as if they could).

## What the camera does for it (all confirmed by the first run unless marked)

| Need | How |
|---|---|
| Picture | direct writes into the OSD draw buffer (`osd_get_buffer`), then `osd_present(1)`. On this camera the buffer is turned: pixel (x, y) is at `x*240 + (239 - y)` (`osd_rotation()` = 5) |
| Colours | `osd_set_palette(0, table)`: the default palette with our colours in entries 24..215, which it leaves unused; system colours untouched, so nothing has to be restored on leaving |
| Notes | `ui_snd_start` with PCM in memory: no delay |
| Voice, song | the MP3 library, pumped from the idle handler. Short clips carry half a second of silence so that they start and are not cut |
| Fresh card state | `fs_mount()` when the game opens: after a USB session the firmware otherwise still sees the card as it was |
| Key click | off while the game is open |

## Findings on the camera

- **First run:** home screen, ladder, octopus, notes, voice and song as intended.
- **Praise after an answer was hard to hear.** Cause (read from the code, not measured): every
  frame redrew the whole screen while the confetti and the hop were running, at the moment the
  voice started, which left the MP3 decoder too little processor time. Changed: the ladder
  screen without what moves is drawn once and copied; the confetti ends before the voice starts.
  Not yet confirmed by the owner.
- **Second run** (cheaper redraw, pale rungs): the owner: "game is ok".
- **Third build** (same game, more compact effect calls, the sector layout above): loaded into RAM
  at 11:31 for a retest; this is the build meant for flash.
- **"Not all rungs are active"** is the original's rule (levels 2 to 5 use only some rungs).
  Shown now by pale rungs, see above.

## Written to flash, 2026-12-11

| File | Flash offset | Sector |
|---|---:|---|
| `build/polipo-code.bin` (4,000 bytes) | `0x1b000` | `0x1b000` |
| `build/polipo-far.bin` (8,652 bytes) | `0x1ec40` | `0x1e000`, `0x1f000`, `0x20000` |
| `build/polipo-task.bin` (12 bytes) | `0x81108` | `0x81000` |
| `build/polipo-window.bin` (16 bytes, of which 8 differ) | `0x81114` | `0x81000` |

Each sector written and verified at the first attempt; whole flash equal to "before + the four
files"; 11,569 bytes changed; the audiobook player's code, the boot header and the loader are
unchanged. Before and after: `dump/20261211-113454-game-written/`.

To put the stock music player back: `axsector.py patch` with the same four ranges cut from
`flash-before.bin` there. `tools/axsector.py` now keeps its helper stubs and a 512-byte buffer at
`0x0201831c..0x020185ff`, old game code that nothing of ours uses.

## Not done yet

- `SAVE.DAT` (remembering level and scale across power-off).
- Card pulled while playing; low battery.
- A comparison of the session logic with polipo-rosso's own tests. (`game/host/` plays every level on
  the PC with right answers only; wrong answers and hints are not covered.)
