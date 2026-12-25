# Teaching a toy camera new tricks

[![CI](https://github.com/euler2dot7/kids-camera-ax3295b/actions/workflows/ci.yml/badge.svg)](https://github.com/euler2dot7/kids-camera-ax3295b/actions/workflows/ci.yml)
[![License: GPL v3+](https://img.shields.io/badge/license-GPL--3.0--or--later-blue.svg)](LICENSE)
![Chip: Buildwin AX3295B](https://img.shields.io/badge/chip-Buildwin%20AX3295B-8a2be2)
![CPU: OpenRISC little-endian](https://img.shields.io/badge/CPU-OpenRISC%20(LE)-orange)
![Firmware: 20260914 V4.2](https://img.shields.io/badge/firmware-20260914%20V4.2-lightgrey)
![Code: C and Python 3](https://img.shields.io/badge/code-C%20%7C%20Python%203-3776ab)
![Host: Linux](https://img.shields.io/badge/host-Linux-fcc624)
![Access: USB only](https://img.shields.io/badge/access-USB%20only%2C%20no%20soldering-2ea44f)

<p align="center"><img src="docs/img/menu.jpg" width="480" alt="The camera's new main menu: six tiles with a little dinosaur, the audiobook tile selected"></p>

It is a cheap children's camera: a small screen, six buttons, a handful of games and a music player that
forgets where you were the moment you switch it off. It would make a lovely audiobook player, if only
somebody had written one for it.

There is no SDK for it, no documentation, and no source code. There is a USB port.

Two days later the camera had an audiobook player that remembers every book, a music game about a red octopus, and
a menu full of dinosaurs. The case was never opened. This is the story of how that was done, and
everything needed to do it again.

| Switching on | The game | Switching off |
|---|---|---|
| ![Power-on picture](docs/img/power-on.jpg) | ![Home screen of the game](docs/img/game-home.png) | ![Power-off picture](docs/img/power-off.jpg) |

## A door in the USB port

Plugged into a PC, the camera claims to be a plain USB disk: `0219:3280`, "Buildwin Media-Player". A disk
understands a standard set of commands. This one understands one more, `0xCD`. It was already known from
[a project about a sibling camera](https://github.com/azbezd/charmera-sboy), and it does something remarkable: it
returns bytes from the camera's own memory. A second form of it writes bytes, and can then call any address
as a function.

That is the whole way in. No soldering, no exploit, just a service door the manufacturer left in place.

The first tool, [`axprobe.py`](tools/axprobe.py), only reads. It brought back two megabytes of RAM, and with them the
answer to the most important question: the program is copied from flash to RAM at power-on and **runs from
there**. So it can be changed while it runs, and switching the camera off undoes any mistake.

## First, a way back

Before touching anything we wanted a complete backup. The flash chip cannot be seen from outside, but
the firmware has a routine for reading it. That routine takes its arguments in one order, and the USB command delivers
them in another. Five instructions, placed in an unused corner of RAM, swap them around:

```
ori r6, r3, 0     ; r6 = buffer
ori r3, r5, 0     ; r3 = flash address
ori r5, r4, 0     ; r5 = length
ori r4, r6, 0     ; r4 = buffer
j   spi_read      ; the firmware's own routine
```

Four megabytes, read twice, compared, identical. From then on every experiment had a way home.

## Reading a program without names

The chip is an OpenRISC, a processor rarely met in the wild, in an even rarer variety: little-endian and without
delay slots. The firmware is about half a megabyte of code with no names in it at all.

So we looked for things that could not hide. Strings such as `Main menu` and `Audio Player` led to a table of
*tasks*, the firmware's table of contents. Every task has three functions (open, close, idle) and a list
of messages it reacts to; every key press is such a message. From there the map grew: how a window
opens, how text is drawn, how the stock player feeds its MP3 decoder, how a file is read from the card.

The result is a [code map](docs/code-map.md) and a small header, [`fw.h`](player/fw.h), that lets ordinary C code
call the firmware as if it were a library. The one missing piece was a compiler, since no stock one supports this
processor. GCC with nine small edits does; the scripts for it come from
[another sibling project](https://github.com/andrewspode/hx3302b-x9s-camera).

## Moving in

New code needs somewhere to live. The camera's four stock games were the obvious thing to give up: their code
became free space, their variables became ours, and their tile in the menu became the way in. Three function
pointers in the task table now lead to our program, and the menu itself never noticed.

Every version was tried the same way:

```mermaid
flowchart LR
    A[Write C] --> B[Compile] --> C[Load into RAM<br>over USB] --> D{Works?}
    D -- no --> E[Switch off:<br>all undone] --> A
    D -- yes --> F[Dry run:<br>which sectors?] --> G[Write only<br>those sectors] --> H[Read back,<br>compare everything]
```

The first run on the camera went better than expected: *"I select games and I see player, everything seems to work
well."* Then the interesting part began.

**The sound that died.** After every key press the book went silent until it was paused and restarted. The culprit was
the firmware's key click: it borrows the audio output and never gives it back, except to the
manufacturer's own player. Our programs now turn the click off while they are open.

**The cable that switched the camera off.** Unplugging in USB mode powers the camera down, and with it goes any
code just loaded into RAM. The fix is three instructions that ask for the main menu while the cable is still in.

**The octopus that stuttered.** When confetti flew, the game's voice broke up: redrawing 76,800 pixels for each frame left
the MP3 decoder no time. Now the still part of the picture is drawn once and copied.

## The two programs

### An audiobook player

It plays the MP3 files in the folder `MP3/` and does what the stock player could not: it remembers the place in
*every* book, skips 30 seconds back or forward, and shows the title and the time in letters one can read. Change
books, leave for the menu, come back tomorrow: each one continues a few seconds before the place where it stopped.
More in [audiobook-player.md](docs/audiobook-player.md).

<p align="center"><img src="docs/img/player-background.jpg" width="320" alt="The background picture of the audiobook player"><br>
<em>The player's background. Title, time and progress bar are drawn over it by the firmware.</em></p>

### Il polipo rosso

A port of [a music game](https://github.com/euler2dot7/polipo-rosso) for the browser and Android: a red octopus
climbs a ladder of notes, first by ear, then by name. Seven levels, a sung reward after each, and all of it squeezed
into 12.7 KB of code and six keys. More in [polipo-game.md](docs/polipo-game.md).

| Up or down? | Where is it? | Seek |
|---|---|---|
| ![Level 1](docs/img/game-level-1-up-or-down.png) | ![Level 2](docs/img/game-level-2-where.png) | ![Level 3](docs/img/game-level-3-seek.png) |
| **Find the note** | **Which note is it?** | **Right!** |
| ![Level 5](docs/img/game-level-5-find-five.png) | ![Level 6](docs/img/game-level-6-name.png) | ![A right answer with confetti](docs/img/game-right-answer.png) |

These are not photographs. The same `polipo.c` that runs on the camera also compiles for the PC, where
[a small host](game/host/host.c) stands in for the firmware, plays all seven levels and saves the screens.

## The careful part: writing it down for good

The manufacturer's way to change the firmware is a file on the SD card. Reading that updater's code was enough to
rule it out: it erases the *entire* chip first, verifies no checksum, and has nothing to fall back on if
the battery dies halfway.

But the camera also writes to its flash every time you change a setting: one sector of 4 KB, erased and rewritten.
Those are ordinary functions, and by now we could call any function. So
[`axsector.py`](tools/axsector.py) replaces only the sectors that must change, reads each one back, and compares the
whole chip before and after. We tried it on an empty sector first, then on a single byte of a forgotten picture, and
only then on the player.

One hundred sectors later, every one had verified at the first attempt. And because the tools list each piece they
install, one command can still prove that the camera holds the stock firmware plus exactly what is built from
this repository, and another prints the way back to stock.

## A new face

Menus, greetings and backgrounds are 320x240 JPEGs packed end to end in the flash, so a new picture must
be exactly as long as the old one. [`mkpicture.py`](tools/mkpicture.py) finds the best quality that fits and pads the
rest. The main menu is really seven pictures, one for each tile that can be selected and one for none:

![All seven menu pictures](docs/img/menu-all-seven.jpg)

## Do it yourself

> [!WARNING]
> Every address here belongs to **one firmware build, `20260914 V4.2`**. The tools check this and refuse anything
> else; please leave those checks in. Writing to flash can make a camera unusable. You do this at your own risk.

You need Linux, Python 3 with Pillow, and the camera. The manufacturer's firmware is **not** in this repository: you
make your own backup, which you want anyway.

```sh
# camera on, plugged in, card unmounted; /dev/sdX is the camera
sudo python3 -I tools/axprobe.py /dev/sdX      # 1. snapshot of the memory
mv dump/<time> dump/20261210-125638            #    the name the tools expect
sudo python3 -I tools/axflash.py /dev/sdX      # 2. backup of the flash, read twice
mv dump/<time>-flash dump/20261210-130158-flash
python3 -I tools/extract_resources.py          # 3. pictures, sounds and fonts from it
```

With the compiler built ([howto.md, step 4](docs/howto.md#4-build-the-compiler-once)):

```sh
python3 -I tools/mkpicture.py                         # pictures
python3 -I player/build.py -DFEATURE_BOOKMARK_FILE    # player; prints the command to try it in RAM
python3 -I game/build.py                              # game; the same
python3 -I tools/axstate.py command                   # prints the command that installs everything
```

The printed install command only *lists* what it would write until you add `--yes-write-flash`. Before you do, read
[flash-over-usb.md](docs/flash-over-usb.md), and for every step in detail, [howto.md](docs/howto.md).

## A different camera?

Then the addresses are useless and the method is everything. The **[porting guide](docs/porting-guide.md)**
walks through it in order: identify the device, read its memory, find the flash routine, map the
firmware, find a home for new code, try it in RAM, and only then write. It also lists every constant in the tools that has
to change, and the surprises to expect.

## Where to read on

| About | Read |
|---|---|
| Doing this to another camera | [porting-guide.md](docs/porting-guide.md) |
| Every step as a procedure, and how to undo it | [howto.md](docs/howto.md) |
| What happened hour by hour, dead ends included | [history.md](docs/history.md) |
| The hardware and the USB command | [device.md](docs/device.md) |
| Safe flash writing, and what is in which sector | [flash-over-usb.md](docs/flash-over-usb.md), [flash-layout.md](docs/flash-layout.md), [updater.md](docs/updater.md) |
| Tasks, windows and keys | [internals-ui-tasks.md](docs/internals-ui-tasks.md) |
| Drawing and sound | [internals-drawing-and-sound.md](docs/internals-drawing-and-sound.md), [audio-volume.md](docs/audio-volume.md) |
| The MP3 decoder and the file system | [internals-audio-player.md](docs/internals-audio-player.md), [internals-filesystem.md](docs/internals-filesystem.md) |
| Functions, resources, settings | [code-map.md](docs/code-map.md), [resources.md](docs/resources.md), [settings-menu.md](docs/settings-menu.md) |
| Changing pictures; why photos look as they do | [pictures.md](docs/pictures.md), [photo-quality.md](docs/photo-quality.md) |
| What is installed now, all tools and folders | [this-camera.md](docs/this-camera.md) |

## What is still open

- The game does not yet remember its level when the camera is switched off.
- Pulling the card while a book plays, and automatic power-off, have not been tested.
- The photos are still those of a toy camera. [What we know so far](docs/photo-quality.md).
- The tools support one firmware. One description file per firmware would open the door to more cameras.

If you try this on another camera, an issue with its USB id, version string and what you found would help the next
person. Please do not attach firmware dumps: they belong to the manufacturer, and they can contain your photos.

## Credits and licences

- This project: [GPL-3.0-or-later](LICENSE). The game is a port of
  [polipo-rosso](https://github.com/euler2dot7/polipo-rosso), under the same licence; its piano (FluidR3_GM by Frank Wen,
  CC BY 3.0) and font (Baloo 2, OFL 1.1) are credited there.
- `tools/third_party/charmera-sboy/`: OpenRISC decoder from [azbezd/charmera-sboy](https://github.com/azbezd/charmera-sboy)
  (commit `f9d68df`, MIT), which also documented the USB command.
- `tools/third_party/hx3302b/toolchain/`: compiler scripts from
  [andrewspode/hx3302b-x9s-camera](https://github.com/andrewspode/hx3302b-x9s-camera) (commit `09d0343`, GPL-3.0-or-later).
- Not affiliated with Buildwin or the camera's manufacturer. All function names are ours; the firmware has none.
