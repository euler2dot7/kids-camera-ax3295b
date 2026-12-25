# Internals: drawing on the screen and playing sound from our own code

Read from the listing on 11 December for the game; **used** = our game or player calls it on the
camera and it works; **read** = taken from the code only. C prototypes are in `player/fw.h`,
addresses in `fw/fw-symbols.ld`.

## Drawing

| Fact | Status |
|---|---|
| The OSD layer is 320x240, 8 bits per pixel, palette. `osd_get_buffer()` `0x0204dfc4` returns the draw buffer | used |
| **The buffer is rotated.** `osd_rotation()` `0x0203578c` returns 5 on this camera: pixel (x, y) is at `x*240 + (239 - y)`. Other values: 0 `y*320 + x`; 3 `(239-y)*320 + (319-x)`; 4 `(319-x)*240 + y` | 5 used, others read |
| After drawing, `osd_present(1)` `0x0204e06c` copies the buffer to the screen. The main loop calls `osd_present(0)`, which does nothing for direct drawing | used |
| No window is needed to present, but one is needed to receive keys. A layout with only the frame entry is enough | used |
| The frame repaints its area when the window opens or regains focus (message `0x12`): redraw then | used |
| `osd_fill_rect(rect {x0,x1,y0,y1} inclusive, colour)` `0x0204ef50` handles the rotation itself | read; the game uses its own fill |
| `osd_draw_text(rect, clip, text, font, align, colour, [stack] background, [stack] ?)` `0x0204fd10`: **font before alignment** (the note in internals-ui-tasks.md has them swapped) | read |
| No sprite or BMP drawing exists outside the old game code. The game has its own (`sprite()` in `game/polipo.c`) | |
| Redrawing all 76,800 pixels every frame while an MP3 plays starves the decoder: the voice breaks up. Draw the fixed part once into a buffer and copy it (`fw_memcpy`) | used |

Palette: 256 entries of `(alpha5 << 16) | RGB565`, alpha 31 = opaque, at hardware address
`0x00050000`. `osd_set_palette(0, table)` `0x020367cc` copies 1 KiB there and commits (used).
The default palette is resource 67, loaded by `osd_layer_init(1)`; only about 31 of its entries
hold colours. Entries 24..215 are unused, and the game puts its colours there, so nothing has to
be restored when it closes. Fixed entries: `0xf8` half black, `0xf9` and `0xff` see-through,
`0xfa` black, `0xfb` white, `0xfc` blue, `0xfd` green, `0xfe` red. Resource 68 is never loaded
by the stock firmware.

The stock games did not use the draw buffer: they drew into the hardware frame that is not on
screen (`0x02003db0(1)`), flushed the cache, showed it (`0x02003e68(1, frame)`) and committed
(`0x0202f328()`). Their loop ran inside the idle handler and scanned keys and fed the watchdog
(`0x02028fac`) itself. A normal windowed task needs none of that.

## Sound from memory

`ui_snd_start(block)` `0x02043fc4` plays 16-bit mono PCM straight from RAM and returns at once
(used, for the piano notes):

```c
struct ui_snd { u8 format /* 6 */, shift /* 1 */; u16 rate; u32 bytes; u16 source /* 2 = memory */, pad; const void *data; };
```

- Rates the DAC accepts: 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000.
- No queue: it returns -1 while a sound plays. To interrupt: `ui_snd_stop()` `0x02043d48`, then start.
- `audio_busy()` `0x0204429c` is this player's flag (0 idle, 1 playing), **not** the MP3 decoder's.
- Volume: `dac_set_volume(0..100)` `0x02044390` before starting. Volume 0 switches the output stage off.
- The buffer must stay valid while it plays; length a multiple of 4; call
  `dcache_writeback(buf, len)` `0x02028494` after filling it.
- The firmware's own `ui_sound_play(resource)` `0x02005ce4` has faults (frees the buffer while
  it plays, wrong length on long sounds): do not use it.

## The two sound paths together

Neither the click/jingle player nor the MP3 library checks whether the other has the DAC.

| Going from | to | Do |
|---|---|---|
| MP3 | a note | `mp3_stop()`, close the file, then `ui_snd_start` |
| a note | MP3 | `ui_snd_stop()` if `audio_busy()`, then `mp3_play` |

- The firmware's **key click** is such a sound: it plays on every key press unless the current
  task is 5 with an MP3 playing or paused, or 3, or 9. In any other task it silences a playing
  MP3 until `mp3_dac_start()`. Our tasks clear the byte `0x020886fc + 7` while open and restore it.
- `mp3_play` refuses files not larger than the input buffer (`0x1000` with the stock setup), and
  the DAC starts only once a quarter of the ring is filled (about 0.4 s of audio). A shorter clip
  never starts by itself. The game's clips carry half a second of silence; as a second line,
  when `mp3_step()` returns 1 and the DAC was never started, the game calls `mp3_dac_start()`.
- MPEG-2 files (24 kHz) should decode (libmad's header code is there); the game's clips were
  re-encoded to MPEG-1 44.1 kHz mono anyway.
- A finished MP3 keeps the DAC running on silence until `mp3_stop()`.

Driving the DAC directly (`dac_start(rate, buf, len)` `0x02033f1c`, `dac_queue` `0x02034058`,
`dac_set_callback` `0x0203407c`; the callback runs in the interrupt with flag 2 = queue the next
buffer, 4 = ran dry) was read but not used.

## Memory, time, card

- Heap: `0x02098d40`..`0x023fec00` (so the RAM is at least 4 MiB); 2.8 MiB were free in the
  snapshot. `fw_malloc(size, align)` rounds the size to 64 bytes and ignores `align`.
- `tick_ms()` `0x020200d4` counts in steps of 10 ms. `rtc_seconds()` `0x02036a8c`. No hardware
  random source was found; the game seeds from both at the first key.
- `fs_mount()` `0x02061b68` mounts the card afresh and closes every open file. The game calls it
  when it opens, because after a USB session the firmware still sees the card as it was.
