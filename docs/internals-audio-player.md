# Internals: the stock "Audio Player" task and the MP3 library

Firmware `20260914 V4.2`. Read from `listings/code-02000000.txt` and the RAM snapshot; nothing here
was run on the camera. `[disasm]` = read directly from the code, `[guess]` = inferred. Names are ours.
Arguments are in `r3, r4, r5, r6, r7, r8` (then the stack), the result is in `r11`.

The decoder is libmad-shaped (stream at ctx+0x14, frame at ctx+0xa58, synth at ctx+0x408c,
callbacks for input / output / error) `[guess from structure offsets and return codes 0x10/0x20]`.

## 0. Task skeleton

- `[disasm]` Task entry `0x0207ef00`: name `Audio Player`, 0, open `0x02013e44`, close `0x02013ea0`,
  loop `0x02013ec4`. Directly after it, at `0x0207ef14`, the window descriptor:
  `{message table 0x0207ef24, widget table 0x0207ef84, 0, 0}`.
- `[disasm]` Task ids (pointer array at `0x02084ff8`): 1 Power Off, 2 Video, 3 Photo, 4 Play Back,
  **5 Audio Player**, 6 Main menu, **7 Game menu**, 8 setting menu, 9 usb device, 11 Game.
  `task_switch(id, arg)` is `0x02006d58`; the main menu's OK handler (`0x02016384`) maps its
  selection (`0x020886fc+0x6c`) 0..5 to tasks 3, 2, 5, 4, 7, 8.
- `[disasm]` **Open** `0x02013e44` does, in order: `0x02030f6c(0)`, `0x02003eb4(7)`, load resource 75
  (`0x02015944`) and resource 65 (`0x02015a04`) into malloc'd buffers, `mp3_lib_init(0x40, 0x900, 0x1000)`,
  `0x02003af8(1)`, `window_create(0x0207ef14, 0)` (`0x02013b74`). What the three unnamed calls do
  was not determined (`0x02030f6c` writes SPRs `0xb000/0xb014`; the other two touch the display
  driver state at `0x02085ad0`).
- `[disasm]` **Close** `0x02013ea0`: `dac_stop()`, `mp3_lib_free()`.
- `[disasm]` **Loop** `0x02013ec4` (called repeatedly by the task scheduler): if `mp3_state() == 1`
  it calls `mp3_step()`; when that returns 2 it posts `0x0002001b` to the message queue whose
  pointer is at `0x020886fc+0x80` (`queue_post` = `0x0201fe88`).

## 1. Starting a track

`audio_start_track()` at `0x02014820`, no arguments `[disasm]`:

1. Does nothing unless the SD state byte `0x020886fc+5` is 3 or 4 and the file count is non-zero.
2. If `mp3_state() != 0`: `mp3_stop()`. If the stored fd is >= 0: `fs_close(fd)`.
3. Builds the path on the stack: `"MP3/"` followed by `strcpy(path+4, names + index*129)`.
4. `fd = fs_open(path, 1)`; stored at state+0x1c. **The result is not checked.**
5. `mp3_play(fd, get_setting(30) * 10)`.
6. playing index = selected index; `total = mp3_total_seconds()`; current seconds = 0.

`mp3_play(fd, vol)` at `0x02056b44` `[disasm]`:

- resets decoder fields (data offset, buffer counter, state = 1, "DAC started" flag = 0), stores `vol`;
- resets the PCM ring (`0x02055f0c`) and initialises the decoder (`0x02056ea0`) with input callback
  `0x0205613c`, output callback `0x0205675c`, error callback `0x02056028` (returns 0);
- `size = fs_size(fd)`; if `size <= 0x1000` it returns without playing;
- `fs_lseek(fd, 0)`, `fs_read(fd, inbuf, 0x1000)`, then `id3_skip()` (`0x0205638c`): if the buffer
  starts with an `ID3` v2 header it seeks past the tag and reads again (done up to twice), and
  stores the skipped length in ctx+0x74cc;
- calls the input callback once, then loops `mp3_step()` until the first PCM buffer has been handed
  to the DAC or **2000 ms** have passed. So `mp3_play` blocks, normally for about 16 decoded frames.

Required before: `mp3_lib_init(slots, slot_bytes, in_bytes)` (`0x020564b4`), which mallocs the
silence buffer, the ring (`slots * slot_bytes`), the decoder context (`0x74e0` bytes) and the
input buffer (`2 * in_bytes`); returns 0, or 1/2/3 if a malloc failed. The stock values are
`0x40, 0x900, 0x1000`, about 190 KiB in total. After: `mp3_stop()`, `fs_close(fd)`,
`mp3_lib_free()` (`0x02056620`).

The DAC is started by the library itself (`mp3_dac_start`, `0x020566c4`) once the ring is a quarter
full: `dac_volume_raw(vol)`, `dac_set_callback(0x020562d0)`, `dac_start(samplerate, buf, len)`.
`dac_start` returns -1 for a rate not in the table at `0x0206fa54` (48000, 44100, 32000, 24000,
22050, 16000, 12000, 11025, 8000). No separate amplifier or clock enable is called from the player
code that was read; whether one of the three unnamed open calls does that is not determined.

Output is **mono, left channel only**, 16-bit: the output callback converts `samples[0]` only `[disasm]`.

## 2. Stop, pause, resume

| Action | Call | Evidence |
|---|---|---|
| Stop | `mp3_stop()` `0x02056970`: `dac_stop()`, state = 0 | `[disasm]` |
| Pause | `mp3_pause()` `0x02056938`: state = 2. The DAC callback then stops the DAC at the end of the current buffer | `[disasm]` |
| Resume | wait until `audio_busy()` (`0x0204429c`) is 0, polling with `delay_ms(10)`, then `mp3_dac_start()` `0x020566c4` (sets state = 1) | `[disasm]` at `0x02014f00..0x02014f18` |
| State | `mp3_state()` `0x020569b4`: 0 stopped (or library not initialised), 1 playing, 2 paused | `[disasm]` |

While paused the loop handler does not decode (it only steps when state is 1).

## 3. Elapsed time and duration

- `[disasm]` `mp3_elapsed_ms()` `0x020569e4` = `buffers_played * 0x900 * 1000 / (2 * samplerate)`.
  `buffers_played` (ctx+0x74d4) is incremented by the DAC callback for each buffer handed over, so
  this is time since `mp3_play`, not a file position. The player shows `(ms + 600) / 1000`, clamped
  to the total.
- `[disasm]` `mp3_total_seconds()` `0x02056aac` = `(file size - ID3 length) * 8 / bitrate`, with the
  bitrate of the current frame header (ctx+0xa68). Correct for constant bitrate only `[guess]`.
- `[guess]` For MPEG-2 files (24 kHz and below, 576 samples per frame) the elapsed formula would
  run twice too fast, because it assumes 0x900 bytes per buffer.

## 4. Seeking

- `[disasm]` There is **no seek, fast-forward or position-setting function** in the library. The
  only `fs_lseek` calls in it are the two in `mp3_play` and the ones in `id3_skip`.
- `[disasm]` The decoder reads the file sequentially: the input callback (`0x0205613c`) moves the
  unconsumed tail of the input buffer to its start, `fs_read`s a multiple of 0x200 bytes from the
  fd behind it, and reports end of input when `consumed >= size` (input context +0x0c and +0x08).
- `[guess]` Starting at a byte offset ourselves, two ways, both untested:
  1. After `mp3_play(fd, vol)` returns: `fs_lseek(fd, off)` and set input context +0x0c to `off`.
     The decoder resynchronises on the next frame header; up to about 0.4 s from the file's start
     (already decoded into the ring) is heard first.
  2. Re-implement `mp3_play` in our code with the same calls (`0x02055f0c`, `0x02056ea0`,
     `fs_size`, `fs_lseek(fd, off)`, `fs_read`, set +0x0c/+0x14, input callback, step loop) so the
     first read is already at `off`. Cleaner, more code.
- Elapsed time restarts from 0 either way; add `off * 8 / bitrate` ourselves.

## 5. End of track

`[disasm]` Polled: `mp3_step()` (`0x02056b04`) decodes one frame per call and returns 0 normally,
1 when the input is exhausted but PCM is still queued, **2 when the input is exhausted and the ring
is empty**. The task loop turns 2 into message `0x1b`; its handler (`0x020149bc`) advances the
selected index (wrapping to 0) and calls `audio_start_track()`. `mp3_state()` stays 1 at the end;
nothing sets it to 0 by itself.

## 6. File list

`audio_scan_mp3_dir()` `0x020152a0` → file count `[disasm]`:

- FatFs-style calls: `findfirst(&dir, &info, "MP3", "*.*")` `0x02067d24`, `findnext(&dir, &info)`
  `0x02067c80`, `closedir(&dir)` `0x02067ba0`. The long file name is at `info + 0x1a`.
- Skips names starting with `.`; keeps a file only if `file_type(name)` (`0x02001274`) returns 3
  (`.MP3` / `.mp3`; the function returns 0 for AVI, 2 for WAV, 4 for JPG, -1 otherwise).
- Names are `strcpy`'d into a malloc'd array of **512 entries of 129 bytes** (`malloc(0x10200, 0x40)`,
  pointer at state+0x00). A name of 128 characters or more is not copied but still takes a slot
  (it stays empty). Stops after 512 entries.
- Order is directory order; there is no sorting. No subdirectories.
- Path for index `i`: `"MP3/"` + `names + i*129`, relative, no drive prefix.
- `[guess]` Names are single-byte strings in the card's code page (plain `strcpy`/`strlen` are used).

## 7. Messages

Handler signature `[disasm]`: `r3` = window handle, `r4` = parameter count, `r5` = pointer to the
parameters (words); returns 0. Every key handler first checks `r4 == 1`.

| Msg | Handler | What it does | Key / source |
|---:|---:|---|---|
| `0x10` | `0x020153ac` | Open: creates the progress bar, zeroes the state, mallocs the name array, scans `MP3/`, decodes background resource 18, shows volume, starts track 0 | window created `[disasm]` |
| `0x11` | `0x02015ac4` | Close: frees name array and background buffer, closes the fd, frees resource buffers | window closed `[disasm]` |
| `0x1e` | `0x02015108` | param 2: previous (index - 1, wraps); restarts playback only if state is 1 or 2; in list mode just moves the selection. param 1: volume + 1 (max 7), saved | arrow key; 1 = long, 2 = short (confirmed by owner) |
| `0x1f` | `0x02014f88` | Same with next / volume - 1 | other arrow key |
| `0x27` | `0x02014dfc` | param 0. List shown: play the selected entry and hide the list. Else playing → `mp3_pause()` and show widget 0x14; paused → resume; stopped → start track. Then re-applies the volume | **OK** key `[guess]`: the main menu uses `0x27` to enter the selected item `[disasm]` |
| `0x26` | `0x02014d44` | param 0. List shown: hide it. Else wait for `audio_busy() == 0`, `mp3_stop()`, `task_switch(6, 0)` = back to the main menu | a back / menu key `[guess]` |
| `0x24` | `0x02014ce4` | param 0. Toggles the "Music List" overlay; when showing it sets a countdown of 6 | a third key `[guess]`; in the main menu `0x24` switches to task 4 (Play Back) `[disasm]` |
| `0x09` | `0x02014bfc` | If playing: update the time labels and progress bar. Hides widget 0x14 if the SD state is 0 | periodic tick `[guess]` |
| `0x0b` | `0x02014c70` | Battery icon update; decrements the list countdown and hides the list at 0 | slower periodic tick, about 1 s `[guess]` |
| `0x01` | `0x0201571c` | SD state changed: state 0 or 2 → stop and clear the list; state 4 → rescan and start track 0; redraw | card inserted / removed `[guess]` |
| `0x1b` | `0x020149bc` | Track finished (param byte non-zero): next index, `audio_start_track()`, redraw | posted by the loop handler `[disasm]` |

For `0x24`, `0x26`, `0x27` the handlers act only when the first parameter is 0; for the arrows only
on 1 or 2 `[disasm]`. Which physical button produces which id was not traced (the key driver was
not read).

A byte at `0x02085194` is set after a long-press volume change and makes the next short-press
event be swallowed once `[disasm]`.

## 8. Drawing

The screen is a window built from a static widget table; the code only changes widget properties.

| Address | Proposed name | Args | Notes |
|---:|---|---|---|
| `0x02013b74` | `window_create` | desc, 0 | desc = `{msg table, widget table, 0, 0}` `[disasm]` |
| `0x02022444` | `widget_get` | window, id | returns the widget handle `[disasm]` |
| `0x02026d00` | `widget_set_content` | widget, value | label: `char *` (plain ASCII, e.g. `"00:00"`, file names); image: `0x800000nn` icon id `[disasm]` |
| `0x02026c40` | `widget_set_visible` | widget, 0/1 | `[disasm]` |
| `0x02026cc4` | `widget_is_visible` | widget | `[disasm]` |
| `0x02026c0c` | `widget_set_colour_e` | widget, colour byte | command 0xe; used with 0xfa, 0xf3, 0xfb `[disasm]`; which colour (text or fill) `[guess]` |
| `0x02026bd8` | `widget_set_colour_d` | widget, colour byte | command 0xd; used with 0xf1 on the progress bar `[disasm]` |
| `0x02025174` | `progress_create` | x, y, w, h, 0, 8, stack: 0 | player uses (20, 216, 280, 10); handle stored at `0x020851a8` `[disasm]` |
| `0x02027574` | `progress_set` | widget, percent | `[disasm]` |
| `0x02025ef8` | `widget_send` | widget, command block | all of the above are wrappers around this `[disasm]` |
| `0x020202b8` | `jpeg_to_buffer` | resource id, Y buffer, UV buffer, w, h | player decodes **resource 18** into a `w*h*3/2` buffer `[disasm]` |
| `0x02014740` | `audio_draw_background` | none | copies that buffer into the display layer (`0x02003d68`, `0x0203f4dc`, `0x02003d24`) `[disasm]`; layer API details not determined |
| `0x02035650` | `screen_get_size` | `u16 *a, u16 *b` | `[disasm]`; which is width `[guess]` |

Widget table at `0x0207ef84`, records of 0x30 bytes: `+0` constructor, `+4` id (u16), `+6` x, `+8` y,
`+0xa` w, `+0xc` h (all u16), `+0x14` image id or `0x7fffffff`, `+0x1c` text pointer or `0x7fffffff`,
`+0x20` low byte font number, next byte colour `[guess for the last two]`. Constructors:
`0x020226b8` window frame, `0x0202295c` image, `0x020257c0` text label, `0x02025480` filled box.
A record with constructor 0 ends the table.

| Id | Kind | x, y, w, h | Use |
|---:|---|---|---|
| `0xffff` | frame | 0, 0, 320, 240 | the window |
| 0 | image `0x80000009` | 2, 0, 40, 36 | mode icon |
| 1 | image | 50, 0, 32, 32 | SD icon: `0x80000025` if SD state non-zero, else `0x80000026` |
| 3 | image `0x80000010` | 118, 4, 24, 24 | speaker icon `[guess]` |
| 0x13 | label | 150, 0, 48, 32 | volume digit (2-char string at `0x020851a4`) |
| 2 | image | 287, 0, 33, 32 | battery: `0x80000012`..`0x80000016` |
| 0x17 | label | 32, 30, 256, 28 | current file name |
| 0x14 | image `0x80000019` | 140, 100, 48, 48 | pause icon |
| 0x15 | label | 10, 190, 64, 28 | elapsed `MM:SS` (string at `0x0207f58c`) |
| 0x16 | label | 240, 190, 64, 28 | total `MM:SS` (string at `0x0207f584`) |
| 4 | box | 32, 32, 256, 176 | list background |
| 5 | label | 32, 32, 256, 28 | `Music List` |
| 6..0xb | box | 32, 62 + 20n, 256, 20 | list row highlight |
| 0xc..0x11 | label | 40, 62 + 20n, 248, 20 | list rows (6 visible names) |
| 0x12 | label | 32, 180, 256, 28 | `000/000` index / count |
| 0x18..0x1d | box | 38 + 20n, 80, 10, 100 | six vertical bars, always hidden by the code read |

The mapping from `0x800000nn` icon ids to resource numbers was not determined.

## 9. State

Player state at `0x020851ac`, 0x28 bytes, zeroed at open `[disasm]`:

| Offset | Field |
|---:|---|
| +0x00 | pointer to the name array (512 x 129 bytes) |
| +0x08 | file count |
| +0x0c | selected index |
| +0x10 | playing index |
| +0x14 | list overlay shown (0/1) |
| +0x18 | list auto-hide countdown |
| +0x1c | fd of the open file, -1 if none |
| +0x20 | total seconds |
| +0x24 | current seconds |

Other player globals `[disasm]`: `0x020851a8` progress bar handle; `0x020851a4` volume string;
`0x020851a0` background buffer; `0x0208519c`, `0x0208519e` screen size (u16 each);
`0x02085190`, `0x0208518c` buffers holding resources 75 and 65; `0x02085194` long-press flag.

MP3 library `[disasm]`:

| Address | Contents |
|---:|---|
| `0x0208a4c0` | pointer to the decoder context (0x74e0 bytes, malloc'd; 0 when the player is closed) |
| ctx+0xa68, +0xa6c | bitrate, sample rate of the current frame |
| ctx+0x74b4 | input buffer size (0x1000) |
| ctx+0x74c0, +0x74c4 | ring slots (0x40), bytes per slot (0x900) |
| ctx+0x74cc | ID3 length skipped at the start |
| ctx+0x74d0 | volume 0..100 passed to `mp3_play` |
| ctx+0x74d4 | PCM buffers handed to the DAC since `mp3_play` |
| ctx+0x74dc | 1 once the DAC has been started for this track |
| ctx+0x74dd | state: 0 stopped, 1 playing, 2 paused |
| `0x0208a4a8` | input context: +0 fd, +4 memory source (0 for files), +8 file size, +0xc bytes consumed, +0x10 input buffer, +0x14 bytes in buffer |
| `0x0208a4c4` | ring header: u16 capacity, count, read index, write index; then 8 bytes per slot (pointer, length) |
| `0x02087900` | file table: 4 slots of 0x24c bytes (u16 in-use, FatFs file object at +4) |

Global state `0x020886fc` `[disasm]`: +5 SD state (3 or 4 = usable; 4 at snapshot), +0x6c main
menu selection, +0x70 volume level, +0x80 pointer to the message queue.

## Function table

| Address | Proposed name | Args → result | Confidence |
|---:|---|---|---|
| `0x020564b4` | `mp3_lib_init` | slots, slot_bytes, in_bytes → 0 ok | disasm |
| `0x02056620` | `mp3_lib_free` | none | disasm |
| `0x02056b44` | `mp3_play` | fd, vol 0..100; blocks up to 2 s | disasm |
| `0x02056cdc` | `mp3_play_mem` | ptr, size, vol; no callers in the firmware | disasm, unused |
| `0x02056b04` | `mp3_step` | none → 0 / 1 / 2 (2 = finished) | disasm |
| `0x02056f70` | `mp3_decode_frame` | none → 1 at end of input | disasm |
| `0x020566c4` | `mp3_dac_start` (resume) | none | disasm |
| `0x02056938` | `mp3_pause` | none | disasm |
| `0x02056970` | `mp3_stop` | none | disasm |
| `0x020569b4` | `mp3_state` | → 0 / 1 / 2 | disasm |
| `0x020569e4` | `mp3_elapsed_ms` | → ms since play | disasm |
| `0x02056aac` | `mp3_total_seconds` | → seconds | disasm |
| `0x0205613c` | `mp3_input_cb` | input ctx, stream → 0, or 0x10 at end | disasm |
| `0x0205675c` | `mp3_output_cb` | ctx, header, pcm → 0; waits up to 5 x 20 ms if the ring is full | disasm |
| `0x020562d0` | `mp3_dac_cb` | flags (bit 1 = need next buffer, bit 2 = stop when paused) | disasm; flag meaning guess |
| `0x0205638c` | `mp3_id3_skip` | none | disasm |
| `0x02033f1c` | `dac_start` | rate, buf, len → 0 / -1 | disasm |
| `0x02034058` | `dac_queue` | buf, len | disasm |
| `0x0203407c` | `dac_set_callback` | fn | disasm |
| `0x02033fc8` | `dac_stop` | none | disasm |
| `0x02061bc8` | `fs_open` | path, mode (1 = read) → fd 0..3 or -1 | disasm; other mode values not checked |
| `0x02061c90` | `fs_close` | fd → 0 / -1 | disasm |
| `0x02061d08` | `fs_read` | fd, buf, len → bytes or -1 | disasm |
| `0x02061d80` | `fs_write` | fd, buf, len → bytes or -1 | disasm |
| `0x02061df8` | `fs_lseek` | fd, absolute offset → offset or negative; `r5` is ignored | disasm |
| `0x020620bc` | `fs_size` | fd → size (low 32 bits) or -1 | disasm |
| `0x02067d24` | `fs_findfirst` | dir, info, path, pattern → 0 ok | disasm |
| `0x02067c80` | `fs_findnext` | dir, info → 0 ok | disasm |
| `0x02067ba0` | `fs_closedir` | dir | disasm |
| `0x02001274` | `file_type` | name → 0 AVI, 2 WAV, 3 MP3, 4 JPG, -1 | disasm |
| `0x02039b28` | `malloc_aligned` | size, alignment → pointer or 0 | disasm; alignment meaning guess |
| `0x02039bf8` | `free` | pointer | disasm |
| `0x0206ac10` | `memset` | dst, value, len | disasm |
| `0x0206a918` | `memcpy` | dst, src, len | disasm |
| `0x0206b1c8` | `strcpy` | dst, src | disasm |
| `0x0206b288` | `strlen` | s | disasm |
| `0x020200d4` | `ticks_ms` | → counter at `0x02085878` | disasm; unit ms is a guess from the 2000 and 20 constants |
| `0x020200f4` | `delay_ms` | n; busy-waits on that counter | disasm |
| `0x02006d58` | `task_switch` | task id, arg | disasm |
| `0x0201fe88` | `queue_post` | queue, message word → 0 ok | disasm |
| `0x0204da1c`, `0x0204dab0`, `0x0204db30` | resource handle, size, read | id → handle; id → size; handle, buf, size | disasm for use, names guess |

## Not determined

- Which physical buttons send `0x24`, `0x26`, `0x27`, and who sends `0x09` / `0x0b` and how often.
- What `0x02030f6c(0)`, `0x02003eb4(7)`, `0x02003af8(1)` and `0x02028fac()` (called inside
  `mp3_play`) do, and whether our own task must repeat them before audio works.
- `fs_open` modes for writing or creating (needed for a bookmark file).
- The encoding of file names with non-ASCII characters and what the label font can draw.
- Behaviour with VBR files, and with files of 4 KiB or less (not played).
