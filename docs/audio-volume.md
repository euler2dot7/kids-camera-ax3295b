# Audio and volume

Question that started this: can the volume be changed, in particular when playing audio files (MP3)?

> An earlier version of this page said the music player had no volume control and that the scale
> went up to 80 %. Both were wrong: the handler studied then belongs to the camera task, not the
> music player. This version is checked against the task table and the decoded menu text.

## Summary

- There is **one volume level, 0 to 7**, stored as setting 30. The settings menu entry is called
  **Volume** and lists 0, 1, 2, 3, 4, 5, 6, 7.
- **The music player has its own volume keys.** They change the same level, live, and save it.
- Level *n* drives the DAC at *n* x 10 % of its range. So the loudest stock setting, level 7, is
  **70 %** of what the DAC can do.
- When the camera's RAM was read, the level was **1** (10 %). That alone explains quiet playback.

## The pieces

**Low-level routine**, `dac_volume_raw(v)` at `0x02033ff4`. Every volume change ends here:

```
02034018: bca30064  sfleui r3, 0x64      ; v <= 100 ?
02034024: 9ca00064  addi   r5, r0, 0x64  ; else v = 100
02034030: b866000f  slli   r3, r6, 15
02034034: 9c800064  addi   r4, r0, 0x64
02034038: e0633002  sub    r3, r3, r6    ; v * 32767
0203403c: e0632309  div    r3, r3, r4    ; / 100
02034040: 07ffe348  jal    0x0202cd60    ; write the 15-bit volume register of the DAC
```

It has 13 call sites. Those that take the user's setting all compute `level * 10`:

| Where | What |
|---|---|
| `0x02012840`, `0x02012a50`, `0x02012af0` | settings menu, while moving through the Volume list |
| `0x02015274` | music player, volume up key |
| `0x020150dc` | music player, volume down key |
| `0x02014f54` | music player, message `0x27` |
| `0x020148f8` | music player, when a track starts: hands `level * 10` to the decoder (`0x02056b44`), which applies it at `0x020566ec` |
| `0x02045644` | audio start in the playback library (`0x02045010`) |
| `0x020443cc` | inside `dac_set_volume` (`0x02044390`), used for jingles, key sounds and the camera task |

**Music player keys.** The "Audio Player" task (message table at `0x0207ef24`) handles two key
messages, each with two kinds of press:

| Message | Handler | Event 1 = long press | Event 2 = short press |
|---|---|---|---|
| `0x1e` | `0x02015108` | volume up, stops at 7 | previous track |
| `0x1f` | `0x02014f88` | volume down, stops at 0 | next track |

Confirmed on the camera by the owner (2026-12-10): these are the arrow keys. **A long press
changes the volume, a normal press changes the track.** So in the key messages event 1 is the
long press and event 2 the short one.

```
02015210: 8c620070  lbz    r3, 0x70(r2)  ; current level
02015214: 9c630001  addi   r3, r3, 0x1
0201521c: bc430007  sfgtui r3, 0x7       ; more than 7 ?
0201522c: 9ca00007  addi   r5, r0, 0x7   ; then 7
...
0201524c: 9c60001e  addi   r3, r0, 0x1e  ; setting 30
02015254: 07ffb84e  jal    set_setting   ; store text id 0x8100001f + level
02015274: 04007b60  jal    dac_volume_raw ; level * 10
```

**Settings menu.** Item 11 of the menu table (`0x0207d0b8`) is setting 30, title "Volume", with 8
options. The decoded table is in [settings-menu.md](settings-menu.md). If the camera's screen shows
only three of them at a time, the list scrolls: the list is created with all 8 entries
(`0x020128c8`).

While a jingle or song is playing, key sounds are skipped (`0x0204429c` reports "busy").

## What to try first, with no risk

1. Settings, Volume: scroll down past 3 to **7**.
2. Or in the music player, hold an arrow key while a song plays.

Going from level 1 to level 7 is seven times the amplitude.

## Firmware options if level 7 is still too quiet

Flashing carries the risk described in [updater.md](updater.md). Neither option has been flashed.

| Goal | How | Effect |
|---|---|---|
| Louder | `tools/axpatch.py --boost` | Level 7 becomes 100 % of the DAC range instead of 70 %. Changes the three `0x64` constants above to `0x46` (70): clamp at 70, divide by 70. About +3 dB at every level, for music, jingles and key sounds alike |
| Quieter maximum (child's ears) | `tools/axpatch.py --max-volume N` | Clamps everything at N %. Changes the two clamp constants |

+3 dB is audible but not dramatic. There is nothing more to gain from this routine: 100 % is the
top of the register. Past that, the remaining lever needs no firmware change at all: make the MP3
files themselves louder on the PC (normalise or compress them).

Whether the DAC scale is linear in loudness was not measured, and the analogue amplifier settings
were not examined.

## Built-in sounds

Eight WAV resources: 26, 29, 46, 47, 48, 49, 50, 51. All are 16-bit PCM, 16 kHz mono, except 26
(22.05 kHz stereo). 49 is the power-off jingle and 50 the power-on jingle. Their peaks are close to
full scale, so they can be made quieter but not louder. `tools/axpatch.py --wav-gain DB [--only ID...]`
rescales the samples in place without changing any length.
