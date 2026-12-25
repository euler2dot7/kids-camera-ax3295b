# Replacing pictures

All of this has been done: see the three "Done on 2026-12-11" sections, and `tools/mkpicture.py`,
which makes the files. The part before them is the first analysis of 10 December, kept because the
facts in it still hold; its procedure (through the SD-card updater) was **not** the one used.

The source pictures named here (`boot.png`, `shotdown.png`, ...) are in `art/`.

## Where it is

| | |
|---|---|
| Resource | 70 (`dump/20261210-130158-flash/resources/070.jpg`) |
| Flash offset | `0x1b5010` |
| Slot length | 41,983 bytes. The next resource (71) starts right after it at `0x1bf40f` |
| Format | JPEG 320x240, baseline, 4:2:0 chroma subsampling |
| Sound played with it | resource 50 |

The power-off screen is resource 69 (`0x1aa467`, 43,945 bytes), with sound 49.

## How the code uses it

`power_screen(a, b, mode)` at `0x02005e88` picks the picture and the sound:

| mode | picture | sound |
|---|---|---|
| 1 | 70 (WELCOME) | 50 |
| 2 | 78 (battery) | 49 |
| other | 69 (SHUTDOWN) | 49 |

The sound is played only if `a` is non-zero, and if `b` is non-zero the function waits until the
sound has finished.

During boot (`0x020000bc`, call at `0x020002dc`) there are two paths. A value is read at
`0x02000280`; if it is zero the call is `power_screen(1, 1, 1)`: WELCOME with its jingle. If it
is non-zero the call is `power_screen(0, 0, 2)`: the battery picture, silent. What that value is
was not traced; the picture suggests "switched on by plugging in the charger".

The picture is drawn by `show_image` (`0x02005b04`), which calls the JPEG decoder
(`0x02047350`). If the decoder reports an error, `show_image` returns -1 and boot carries on
without a picture.

## Requirements for a replacement

- 320x240, baseline JPEG (not progressive), 4:2:0, to match what the decoder is known to handle.
- **At most 41,983 bytes.** If smaller, update the length field of directory entry 70
  (at `0x84000 + 8*70 + 4`) or pad the file to the original length.
- The other screens were made with ordinary tools and carry assorted metadata segments, so the
  decoder is not picky about those. Stripping metadata is still the safer choice.

## Procedure

1. Scale and crop the new picture to 320x240 and save it as baseline JPEG, lowering quality until
   it fits the slot.
2. Copy `flash.bin`, write the JPEG at `0x1b5010`, fix the length, and change the time stamp at
   `0x83fc4`. Nothing else changes; the first `0x2200` bytes and all code stay identical.
   (`tools/axpatch.py` has no option for this yet; it would be a small addition.)
3. Compare the result with `flash.bin`: only the slot, one directory field and the stamp may differ.
4. Flash it through the updater as described in [updater.md](updater.md).

## Risk

The edit itself is simple and confined to one slot. The risk is the same as for any update: the
erase-then-write updater has never been run on this camera and has no recovery path short of a
clip programmer. One extra point is specific to this picture: it is drawn **before** the SD update
check, so if a new JPEG made the decoder hang instead of failing cleanly, the card could no longer
be used to undo it. Keeping the encoding parameters the same as the original makes that unlikely.

A harmless test before flashing: put the new JPEG in the card's photo folder and see whether the
camera's own playback shows it. It is not confirmed that playback lists files the camera did not
take, so this may not work.

## Done on 2026-12-11: the power-off picture (resource 69)

Replaced over USB with `tools/axsector.py`, at the owner's request, by a 320x240 crop of
`shotdown.png` ("Пока Юрий!"). **Not yet seen on the camera** when this was written.

How the file was made so that as little as possible had to be rewritten (`build/shutdown-069.bin`,
43,945 bytes, exactly the old length, so the resource directory is untouched):

| Part | Bytes | Content |
|---|---:|---|
| start | 3,218 | the original file's SOI, APP0, APP1 and APP2 segments, unchanged: the first sector of the slot, which also holds the end of the default palette (resource 67), is not rewritten |
| padding | 54 | one more APP2 segment of zeros, to make the length come out exactly |
| picture | 40,657 | quantisation tables, SOF0, the four standard Huffman tables, scan, EOI. Pillow, quality 94, baseline, 4:2:0, `optimize=False` |
| end | 16 | the original file's last 16 bytes, unchanged: they lie in the sector that also holds the start of the power-on picture, which is therefore not rewritten. They follow our EOI and should be ignored |

Ten sectors were rewritten, `0x1ab000` to `0x1b4000`, all of them entirely inside this picture.
Each verified; whole flash equal to "before + the new slot content". Before and after are in
`dump/20261211-102000-shutdown-picture/`.

To put the original back: `axsector.py patch 0x1aa467:dump/20261210-130158-flash/resources/069.jpg`.

If the camera does not show the picture, the two assumptions to look at are the 16 bytes after
EOI and the second APP2 segment.

## Done on 2026-12-11, 10:29: power-on picture, menu icon, player background

Same recipe, built by `tools/mkpicture.py`, written with `tools/axsector.py` in one run
(85 sectors, 27 seconds, every sector verified at the first attempt, whole flash equal to the
wanted content). **Not yet seen on the camera** when this was written.

| Resource | Source | What | Sectors |
|---|---|---|---|
| 70 | `boot.png` | power-on picture, quality 92. The slot's last 1,040 bytes share a sector with resource 71 (text or glyph table) and were left as they are, after our EOI | `0x1b5000`..`0x1be000` |
| 38..44 | `player_icon.png` | the seven main menu pictures, with the game pad tile replaced by the icon: 74x74 at (123,139), and 96x96 at (112,129) in picture 39, where it is selected. Quality 92 to 93. The first sector of 38 (shared with icon 37) and the last of 44 (shared with resource 45) were not rewritten | `0x12c000`..`0x169000` |
| 20 | `bg_player.png` | background of the audiobook player, quality 96, 46,694 bytes at the start of a 108,000-byte slot that held raw data of a game; the rest of the slot keeps the old data | `0xfd000`..`0x108000` |
| player | | `BACKGROUND_RES` 18 -> 20 | `0x1e000` |

Recovery path if a picture ever stops the camera at power-on: **switch it on with the USB cable
already plugged in.** Read from the boot code, not tried: with USB power present, `boot_init`
shows the battery picture (resource 78) instead of the power-on picture, and `boot_main` goes
straight to the USB task instead of the main menu, so neither replaced picture is decoded and
`axsector.py` can put the originals back.

## Done on 2026-12-11, 11:30: new main menu

`tools/mkpicture.py` now builds the seven menu pictures from the owner's files, not from the stock
pictures: `main page background.png` (cropped to 4:3) and six tiles, each a rounded square of 74 px
with a thin dark rim, or 96 px with a white rim in the picture where it is selected.

| Selection | Task | Tile centre | File | Picture with it selected |
|---:|---|---|---|---:|
| 0 | photo | (61, 65) | `camera.png` | 41 |
| 1 | video | (160, 65) | `video.png` | 44 |
| 2 | music player, to become the game | (259, 65) | `game.png` | 40 |
| 3 | play back | (61, 177) | `pucures.png` | 42 |
| 4 | audiobook player | (160, 177) | `player_icon.png` | 39 |
| 5 | settings | (259, 177) | `settings.png` | 43 |

The selection-to-picture table is the firmware's own, at `0x0206e2d4` (41, 44, 40, 42, 39, 43);
picture 38, with nothing selected, is shown first when the menu opens. Quality 84 to 88 (the new
background has more detail than the old one, in the same slots). Written with `axsector.py`:
62 sectors, each verified, whole flash equal to the wanted content; the two end sectors shared
with other data were again left untouched. Before and after: `dump/20261211-113039-menu-v2/`.
