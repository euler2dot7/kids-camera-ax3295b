# State of this camera, and the project's directory

As of 11 December 2026.

| | |
|---|---|
| Firmware | stock `20260914 V4.2`; 101 of its 1,024 flash sectors differ from the backup: 100 written by us, one is the camera's own settings sector |
| Menu tile, top right (was: music player) | the game «Il polipo rosso» ([polipo-game.md](polipo-game.md)) |
| Menu tile, bottom middle (was: games) | the audiobook player ([audiobook-player.md](audiobook-player.md)) |
| Pictures | power-on, power-off, the seven main menu pictures, the player's background ([pictures.md](pictures.md)) |
| No longer reachable | the four stock games and the stock music player (their code is still partly there, unused) |
| Untouched | boot header, loader, everything else in the firmware, the settings, the photos stored inside the camera |
| SD card | `POLIPO/` (the game's files), `ABOOK.DAT` (the player's saved positions) |
| Flash image as it is now | `dump/20261211-113454-game-written/flash-after.bin`, sha256 `49abfa1c…22c952` (not published) |
| Stock backup | `dump/20261210-130158-flash/flash.bin`, sha256 `a799e5d4…3ec998` (not published) |

`python3 -I tools/axstate.py verify` proves the last two lines against each other: the current image is the
backup plus exactly the 17 pieces that `tools/build_all.py` builds from the sources here (and the settings sector).

Not confirmed: that the game starts from flash after a power cycle. It was played from RAM and the flash
content was verified; no report of the first start was recorded.

## Directory

| Path | Contents | In git |
|---|---|---|
| `art/` | the source pictures: power-on, power-off, backgrounds, six menu tiles | yes |
| `docs/` | documents; `docs/img/` the screens | yes |
| `fw/fw-symbols.ld`, `player/fw.h` | names, addresses and C prototypes of the firmware routines our code calls | yes |
| `player/` | the audiobook player, its build script, and `keytest.py`, the first test program | yes |
| `game/` | the game, its link and build scripts; `game/host/` runs it on the PC | yes |
| `tools/` | every tool, table below | yes |
| `dump/` | memory snapshots, the backup, the flash before and after every write | **no**: firmware, stored photos |
| `listings/`, `images/` | disassembly and contact sheets of the stock firmware; made by `tools/analysis/gen.py` | **no**: firmware |
| `toolchain/` | the C compiler for this CPU ([howto.md](howto.md#4-build-the-compiler-once)) | no: built |
| `build/` | everything the build scripts produce | no: built |

## Tools

All Python 3. Pillow is needed for the picture tools, ffmpeg for `mkassets.py`. Every address in them belongs to
firmware `20260914 V4.2`; the tools that talk to the camera check the device and the code they rely on first and
stop at any difference.

| Tool | What it does | Touches the camera? |
|---|---|---|
| `tools/axprobe.py /dev/sdX` | reads RAM, SRAM and boot ROM | reads only |
| `tools/axflash.py /dev/sdX` | full flash backup, read twice and compared | 20 bytes of RAM |
| `tools/axload.py /dev/sdX ADDR:FILE…` | puts code or data into the camera's RAM to try it; gone at power-off | RAM only |
| `tools/axsector.py /dev/sdX trial\|patch …` | rewrites single flash sectors, each verified, with full reads before and after | **flash**, only with `--yes-write-flash` |
| `tools/axstate.py verify\|command\|restore` | the list of our flash changes; checks an image against it; prints the install or restore command | no |
| `tools/extract_resources.py` | cuts the built-in pictures, sounds and fonts out of a backup | no |
| `tools/build_all.py` | rebuilds pictures, player and game, then runs `axstate.py verify` | no |
| `tools/mkpicture.py` | builds the replacement pictures from `art/` | no |
| `tools/mkassets.py` | builds the game's card folder `build/POLIPO/` from polipo-rosso | no |
| `player/build.py`, `game/build.py` | compile the player and the game | no |
| `game/host/render.py` | plays the game on the PC and saves its screens | no |
| `player/keytest.py`, `tools/or1kasm.py` | the hand-assembled key-test program and its small assembler | no |
| `tools/axpatch.py` | builds a patched `DestBin.bin` for the manufacturer's updater. **Never used on the camera** | no |
| `tools/analysis/` | `gen.py` (listing, tables, contact sheets), `xref.py`, `callers.py`, `spi_scan.py`, `symbols.py` | no |
| `tools/check_repo.py` | no firmware tracked, links valid, Python compiles | no |
