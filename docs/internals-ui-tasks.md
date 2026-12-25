# Internals: tasks, windows, keys and drawing

Firmware `20260914 V4.2`. Everything here was read from `listings/code-02000000.txt` and the RAM
snapshot; nothing was run on the camera. Purpose: what is needed to put our own code behind the
Game icon and draw our own screen.

Marks: **[disasm]** read directly from the code or data; **[guess]** inferred, not proven.
Names are ours. Addresses are RAM addresses; flash offset = address - `0x02000000` + `0x2200`.
Arguments are in `r3, r4, r5, r6, r7, r8`, then the stack; result in `r11`.

## 1. Task framework

A task is a 5-word entry `{name*, arg, open(), close(), idle()}`. [disasm]

- **Task list**: 14 pointers at `0x02084ff8` (BSS), filled at boot by `tasks_register`
  (`0x02000000`) through `task_register(id, entry)` (`0x02006cc0`). A task is identified by its
  index. [disasm]

  | id | task | entry |
  |---:|---|---:|
  | 1 | Power Off | `0x0207de54` |
  | 2 | Video Recorde | `0x0207deb4` |
  | 3 | Photo Encode | `0x0207d4c0` |
  | 4 | Play Back | `0x0207daa0` |
  | 5 | Audio Player | `0x0207ef00` |
  | 6 | Main menu | `0x0207f59c` |
  | 7 | Game menu | `0x0207f7e4` |
  | 8 | setting menu | `0x0207f788` |
  | 9 | usb device | `0x0207dea0` |
  | 11 | Game | `0x0207f7d0` |

  Ids 0, 10, 12, 13 are empty. Id 10 is special: requesting it leaves the main loop. [disasm]
- **State**: current entry `0x02084ff4`, current id `0x02084ff0`, requested id `0x02084fec`
  (`0xe` = none), previous id `0x02084fe8`. [disasm]
- **`task_switch(id, arg)`** `0x02006d58`: stores `arg` in the entry's second word, remembers the
  current id as "previous" and sets the requested id. It only requests; the switch happens in
  the main loop. Ignored while a switch to task 1 (power off) is pending. [disasm]
- **`task_main_loop`** `0x02006dec`: on a request it calls the old task's `close(arg)`, destroys
  all windows (`0x02027838`), calls the new task's `open(arg)`, then repeats
  `sys_poll()` (`0x02000478`) and `idle(arg)` until the next request. [disasm]
- **`sys_poll`** per pass: `0x02028fac` (not analysed), `sys_events(1)` (`0x0200d7d8`: key scan,
  card/USB/battery events, periodic messages, screen saver, auto power off), `msg_pump`
  (`0x020063a4`, one message per pass), `osd_present(0)` (`0x0204e06c`). [disasm]

So the three handlers are: **open** (once on entry), **close** (once on exit), **idle** (every
main-loop pass). Game menu: open `0x0201c3d0`, close `0x0201c44c`, idle `0x0201c3bc` (empty).

### Windows and message tables

Right after a windowed task's entry sits its **window descriptor**
`{msg_table*, layout*, hwin (run time), flag byte}`; for Game menu at `0x0207f7f8` =
`{0x0207f808, 0x0207f850, 0, 0}`. [disasm]

- **`window_open(desc, nargs, ...)`** `0x02013b74`: creates the window from the layout table
  (`0x02022394(layout, proc 0x020139c0, 0)`), installs the message table with
  `msg_table_install` (`0x02006270`), stores the handle in `desc[2]`, then sends window message
  `0x23`, which calls the task's handler for message `0x10`. [disasm]
- **Message table**: pairs `{u32 id, u32 handler}`, ended by an id above `0x2e` (stock tables end
  with `{0x2f, 0}`). `msg_table_install` clears a 47-slot dispatch array at `0x02084f20`, loads
  the defaults from `0x0207d420`, then the task's table. A second array at `0x02084e64` holds
  system handlers that run after the task's handler. [disasm]
- **Handler convention**: `handler(hwin r3, argc r4, argv r5)`. For queue messages `argc` is 1
  and `argv[0]` is the upper 16 bits of the message word (the key event). Stock handlers test
  `argc == 1 && argv[0] == 0` and return 0; the return value is not used by the pump. [disasm]
- **Message queue**: handle at `0x020886fc + 0x80`. `msg_post(queue, word)` `0x0201fe88`,
  `msg_get(queue, &empty_flag)` `0x0201ff7c`. Word = `id | event << 16`. [disasm]

A typical `open()` (Audio Player, `0x02013e44`): `0x02030f6c(0)`, `0x02003eb4(7)`, task-specific
setup, `osd_layer_init(1)` (`0x02003af8`, loads the default palette), then
`window_open(&desc, 0)`. What `0x02030f6c(0)` and `0x02003eb4(7)` do was not determined (they
look like "stop the camera/video layer source"). [disasm for the sequence, guess for the meaning]

## 2. Main menu: icon to task

Selection index is the byte at `0x020886fc + 0x6c` (0..5). The OK handler (`0x02016384`,
message `0x27`) maps it to a task id and calls `task_switch(id, 0)`: [disasm]

| index | 0 | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|---|
| task id | 3 Photo | 2 Video | 5 Audio | 4 Play Back | **7 Game menu** | 8 Settings |

The Game line is `020163dc: 9c600007  addi r3, r0, 0x7` (flash offset `0x185dc`).

**Recommended hook: replace the Game menu task in place.** Nothing in the main menu changes.
Either rewrite the entry and descriptor data, which is initial data stored in flash at the same
offset (RAM and flash agree there):

| What | RAM | flash offset | stock value |
|---|---:|---:|---|
| open / close / idle | `0x0207f7ec` / `f0` / `f4` | `0x819ec` / `f0` / `f4` | `0201c3d0` / `0201c44c` / `0201c3bc` |
| message table pointer | `0x0207f7f8` | `0x819f8` | `0207f808` |
| layout pointer | `0x0207f7fc` | `0x819fc` | `0207f850` |

or point the registration at a new entry: `02000084: ori r4, r4, 0xf7e4` (flash `0x2284`,
with the `movhi r4, 0x207` before it). Using a new task id instead (12 or 13) would need an extra
`task_register` call, for which the registration function has no room. [disasm]

The Game menu itself starts a game with `task_switch(0xb, 0)` after storing a function pointer in
`0x020897dc` (`0x0201cfa0`), and its back key does `task_switch(6, 0)`. The Game task's idle
handler (`0x0201bb1c`) runs the game as one blocking loop that reads the queue itself, then
switches back to task 7. [disasm]

## 3. Messages and keys

| id | meaning | source |
|---:|---|---|
| `0x10` | window opened (task init with the window handle) | `window_open` [disasm] |
| `0x11` | window closed | window message `0x24` [disasm] |
| `0x12` | window regained focus after a child closed | window message 2 [disasm] |
| `0x13` | window lost focus to a child | [disasm] |
| `0x09` | every 500 ms | `0x0200cad4` [disasm] |
| `0x0a` | every 200 ms | `0x0200cad4` [disasm] |
| `0x0b` | every second (RTC second changed) | `0x0200cad4` [disasm] |
| `0x01` | USB / charger state changed | `0x0200d5d4` [guess] |
| `0x02` | SD card: event 1 inserted, 2 removed | `0x0200cc18` [guess for the direction] |
| `0x03` | battery event | `0x0200cc18` [guess] |
| `0x1b` | Audio Player only: track finished (posted by its idle handler `0x02013ec4`) | [disasm] |
| `0x0c` | Game only: game tick from a timer callback | [disasm] |
| `0x1e`, `0x1f` | arrow keys (per the owner: long press volume, short press track) | key table |
| `0x27` | OK / enter (main menu and game menu start the selection) | key table [disasm] |
| `0x26` | back: Audio Player and Game menu return to the main menu | key table [disasm] |
| `0x29` | long press of the `0x26` key: power off (system handler `0x0200688c`) | [disasm] |
| `0x24` | extra key: in the main menu it opens Play Back | key table [disasm] |
| `0x23` | long press of the `0x24` key | [disasm] |
| `0x2c` | sixth key, used by the camera task and the games | key table [disasm] |

**Keys** come from one ADC line, driver `ad-key` (device 6, ioctl `0x02002fc8`). The table at
`0x0207d020` has six 8-byte entries `{u16 message, u16 adc, u16 lo, u16 hi}`: [disasm]

| message | `0x2c` | `0x24` | `0x27` | `0x1f` | `0x1e` | `0x26` |
|---|---|---|---|---|---|---|
| ADC centre | 411 | 783 | 129 | 247 | 511 | 14 |

So the code knows **six physical keys**. Which printed symbol each one carries was not determined,
except what the handlers imply (table above).

**Key events** (upper 16 bits, from `0x02002f10`): **0 = pressed, 1 = held (repeats),
2 = released**. [disasm] The first "held" comes after 12 consecutive scans, then every 2 scans;
scans run at most once per 20 ms and once per main-loop pass. The Audio Player's "short press"
is really the release event, suppressed by a flag (`0x02085194`) if a hold happened.

Two keys are pre-processed in `0x02002e40`: the `0x26` key gives `0x26` only if released within
19 scans and `0x29` once held for 30; the `0x24` key gives `0x24` if released within 29 scans and
`0x23` once held for 30. For these, "pressed" and "released" arrive back to back. [disasm]

Scanning and posting: `sys_events` -> `0x0200cfe8` -> device ioctl 9 -> `msg_post`. If the
screen saver had switched the backlight off, the first key only wakes it. [disasm]

**Idle timers** (matter for a player): [disasm]

- Screen saver `0x0200ce84`: backlight off after setting 10 seconds without keys, in any task.
- Auto power off `0x0200d134(0)`: after setting 9 seconds without keys it does
  `task_switch(1)`. It is held off only for task 2 while recording, **task 5 while the decoder
  plays**, task 4 while playing, and task 9. A player living in task 7 is **not** exempt: it must
  call `0x0200d134(1)` regularly while playing (any non-zero argument clears the counter at
  `0x02085090`).

## 4. Drawing

### Display model

- **Two layers.** A video layer in YUV 4:2:0, 320x240 (115,200 bytes), used for camera preview and
  for JPEG backgrounds; and an **8-bit palette OSD layer, 320x240**, in which all widgets are
  drawn. [disasm]
- OSD state at `0x020875a4`: `u16` height 240, `u16` width 320 (`0x020875a6`), draw-buffer
  pointer at `0x020875ac` (`0x02133a40` in the snapshot, 76,800 bytes; a second buffer at
  `0x02146640`). `osd_get_buffer()` is `0x0204dfc4`. [disasm]
- **`osd_present(force)`** `0x0204e06c`: if anything was invalidated it copies the draw buffer to
  an OSD frame and shows it. Called once per main-loop pass, so widget changes appear by
  themselves. [disasm]
- **Palette**: 256 entries of `(alpha5 << 16) | RGB565`. Default = resource 67 (loaded by
  `osd_layer_init(1)`), the games use resource 68. Useful fixed entries, same in both: [disasm]

  | index | `0xf8` | `0xf9` | `0xfa` | `0xfb` | `0xfc` | `0xfd` | `0xfe` | `0xff` |
  |---|---|---|---|---|---|---|---|---|
  | colour | 50 % black | transparent | black | white | blue | green | red | transparent |

  Transparent pixels show the video layer. Stock screens use a transparent window background
  (`0xf9`) over a JPEG; a window background of `0xfa` should give plain black with no JPEG.
  [guess for the last sentence]
- The drawing routines handle a rotation setting (`0x0203578c`); do not assume the buffer is
  row-major 320 wide without checking that it returns 0. [disasm]

### Widgets: the simplest way to put text and numbers on screen

A **layout table** is a list of 48-byte entries ended by an entry whose first word is 0. The
first entry is the window frame. Entry fields: [disasm]

| offset | field |
|---:|---|
| `+0x00` | creator function: `0x020226b8` frame, `0x0202295c` image, `0x020257c0` text, `0x02025480` filled rectangle |
| `+0x04` | `s16` widget id (frame: -1) |
| `+0x06`, `+0x08`, `+0x0a`, `+0x0c` | `s16` x, y, w, h in 320x240 coordinates |
| `+0x0e` | `u16` style (frame: 8, widgets: 0) |
| `+0x10` | background colour byte (`0xff` = none) |
| `+0x14` | image id `0x800000NN` for image widgets, else `0x7fffffff` |
| `+0x1c` | text: a text id `0x81000000 + n` or **a pointer to a plain ASCII string**; else `0x7fffffff` |
| `+0x20`, `+0x21`, `+0x22` | text: font (1 or 2), colour, alignment (bit 0 left, bit 2 right, else centred). Rectangle: colour in `+0x21` [guess] |
| `+0x28..0x2f` | more style bytes; copy them from a stock entry of the same kind |

The stock Audio Player layout (`0x0207ef84`) is a ready example: it has text widgets pointing at
`"00:00"`, `"Music List"` and `"000/000"` buffers in RAM and overwrites those buffers at run
time, six list rows for file names, rectangles and icons. [disasm]

Run-time calls (all take the widget handle first): [disasm]

| Address | Name | Args | What it does |
|---:|---|---|---|
| `0x02022444` | `win_child(hwin, id)` | window, widget id | returns the widget handle or 0 |
| `0x02026d00` | `widget_set_res(h, res)` | text id, string pointer or image id | sets it and redraws; a pointer always redraws, an id only if it changed |
| `0x02026c40` | `widget_show(h, on)` | 0 / 1 | show or hide (redraws only on change) |
| `0x02026cc4` | `widget_visible(h)` | | returns 0 / 1 |
| `0x02026bd8` | `widget_set_bg(h, colour)` | | window message `0xd` [guess for the meaning] |
| `0x02026c0c` | `widget_msg_e(h, byte)` | | window message `0xe`, not analysed |
| `0x02025ef8` | `win_send(h, msg*)` | `{u32 id, ?, ?, u32 param}` | direct window message |
| `0x020275d4` | `win_top()` | | current top window |
| `0x0202681c` | `win_destroy(&h)` | | |

Pattern used by the stock code to update a label:
`widget_set_res(win_child(hwin, 21), time_string)`.

### Lower-level primitives

| Address | Name | Args | Notes |
|---:|---|---|---|
| `0x0204ef50` | `osd_fill_rect(rect*, colour)` | rect = `{s16 x0, s16 x1, s16 y0, s16 y1}` inclusive | 22 callers [disasm] |
| `0x0204fd10` | `osd_draw_text(rect*, clip*, res, align, font, colour, [sp] bg, [sp+4] 0xff)` | `res` as for `widget_set_res` | args read from the text widget's paint code [disasm]; fonts not analysed |
| `0x0204f8dc` | `osd_draw_image(rect*, clip*, image id, align, ...)` | | arguments only partly read [guess] |
| `0x02050bcc` | `res_lookup(id, &w, &h)` | `0x81......` text, `0x80......` icon | [disasm] |
| `0x02005b04` | `show_image(res id)` | JPEG resource, full screen, video layer | already known |
| `0x020202b8` | `jpeg_res_decode(res id, y_buf, uv_buf, w, h)` | returns 0 on success | decodes to YUV 4:2:0 [disasm] |
| `0x02035650` | `lcd_get_size(&w, &h)` | `u16` each | [disasm] |
| `0x02003d68` / `0x02003d24` | get a video-layer frame / show it | | used by the main menu to show its JPEG: decode, copy to `frame + 4`, show. Argument details not fully read [guess] |
| `0x0204da1c` | `res_addr(id)` | | flash address of a resource or -1 [disasm] |
| `0x0204dab0` | `res_size(id)` | | [disasm] |
| `0x0204db30` | `res_read(flash_addr, buf, len)` | | wrapper around `spi_read` [disasm] |
| `0x0201ad9c` | `res_load_alloc(id)` | | malloc + read a whole resource. **Inside the game code range but also called by the USB task** (`0x0200dae0`) [disasm] |

Icon ids `0x800000NN` are indexes into an icon table (probably resource 71), not resource
numbers. [guess] The digit bitmaps (resources 52..64) were not seen being drawn by the widget
code; with ASCII text widgets they are not needed.

Drawing straight into the OSD buffer also needs the "dirty" state that `osd_present` tests
(`0x020275f4`); how to set it by hand was not determined. Using widgets avoids the question.

## 5. Reclaimable space (Game and Game menu)

**Code**: `0x0201831c .. 0x0201fb8f`, 30,836 bytes, is used only by the two game tasks, with one
exception. [disasm]

| Range | Size | |
|---|---:|---|
| `0x0201831c .. 0x0201ad9b` | 10,880 | free |
| `0x0201ad9c .. 0x0201ae1f` | 132 | `res_load_alloc`, **keep** (USB task calls it) |
| `0x0201ae20 .. 0x0201fb8f` | 19,824 | free |

Checked over the whole code: no call or jump from outside lands in the range except
`0x0200dae0 -> 0x0201ad9c`, and the only pointers to its functions are the two task entries, the
Game menu message table and the four game pointers at `0x0206e560`. The functions before it
(`0x020182fc` upgrade task) and after it (`0x0201fb90` onward: timers and queue) are shared.
Flash offsets of the range: `0x1a51c .. 0x21d8f`.

**Data** [disasm unless marked]:

| Address | Contents |
|---:|---|
| `0x0206e53c .. 0x0206e56f` | names `Game`, `Game menu`, transition config, 4 game function pointers; game constant tables follow (end not determined) |
| `0x0207f7b8 .. 0x0207f7cf` | game settings words |
| `0x0207f7d0`, `0x0207f7e4` | the two task entries (must stay valid, see section 2) |
| `0x0207f7f8 .. 0x0207f8af` | Game menu window descriptor, message table, layout |
| `0x0207f8b0 .. 0x0207f917` | game tables [guess for the end; `0x0207f918` is used by other code] |
| `0x020851f8 .. 0x02085833` | game variables (BSS), 1,596 bytes; no other code names an address in it |
| `0x020897d0 .. 0x0208983f` | game variables (BSS), 112 bytes; `0x020897dc` = selected game function |

The check for RAM variables only covers addresses built with `movhi`/`ori`; access through
computed pointers cannot be excluded.

**Resources** named by constant only in game code: 20, 25, 31, 32, 35; plus 26 and 46 loaded as
sounds by `0x0201bcd0`. By appearance the game set is 19..25 and 27..35 (about 200 KiB), but
several loads use computed ids, so this is a [guess].

## 6. Heap, time, timers

| Address | Name | Args | Notes |
|---:|---|---|---|
| `0x02039b28` | `malloc(size, align)` | align 0x20 or 0x40 in stock calls | returns 0 on failure [disasm] |
| `0x02039bf8` | `free(ptr)` | | [disasm] |
| `0x0206a918` | `memcpy(dst, src, n)` | | [disasm] |
| `0x0206ac10` | `memset(dst, value, n)` | | seen with value 0 [guess for the middle argument] |
| `0x020200d4` | `tick_ms()` | | counter at `0x02085878`, advanced by 10 in a 10 ms interrupt [disasm] |
| `0x020200f4` | `delay_ms(ms)` | | busy wait on the tick [disasm] |
| `0x02020190` | `timer_create(period_ms, callback)` | returns slot pointer or 0 | 8 slots at `0x0208587c`; **callbacks run in the tick interrupt** [disasm] |
| `0x0202021c` | `timer_kill(slot)` | | [disasm] |
| `0x02006cf8` / `0x02006d18` | `task_prev()` / `task_current()` | | [disasm] |
| `0x020023b0` | `dev_ioctl(handle, cmd, arg)` | | drivers: battery, sd-card, lcd, usb, led, cmos-sensor, ad-key (table at `0x0207cf60`) [disasm] |

For a windowed task no timer is needed: messages `0x0a` (200 ms), `0x09` (500 ms) and `0x0b`
(1 s) arrive through the message table.

## Not determined

- The printed symbol on each of the six keys.
- What `0x02030f6c(0)`, `0x02003eb4(7)`, `0x02028fac` and `0x02025d54` do.
- Fonts 1 and 2: sizes and which characters the ASCII path can draw.
- Exact arguments of `osd_draw_image` and of the video-frame calls.
- Whether a window background of `0xfa` (black) works without a JPEG behind it.
- Free RAM for extra code or buffers beyond the game ranges above (heap layout not studied).
