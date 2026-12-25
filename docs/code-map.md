# Code map

Functions and data identified in firmware `20260914 V4.2`. Addresses are RAM addresses;
flash offset = address - `0x02000000` + `0x2200`. Names are ours. The same table is in
`tools/analysis/symbols.py`, and the labels appear in `listings/code-02000000.txt`.

Calling convention as seen in the code: arguments in `r3`, `r4`, `r5`, result in `r11`, return
address in `r9`, stack pointer `r1`. A function returns with `jr r9` (`44004800`).

## Functions

| Address | Name | Notes |
|---:|---|---|
| `0x020000bc` | `boot_init` | Hardware init; draws the boot picture (call at `0x020002dc`) |
| `0x020004e0` | `boot_main` | `boot_init`, then `0x02005ac8`, then `sd_update` |
| `0x02005878` | `get_setting` | `r3` = setting index, returns its numeric value |
| `0x02005b04` | `show_image` | Draws a JPEG resource; returns -1 if decoding fails |
| `0x02005ce4` | `ui_sound_play` | Plays a WAV resource |
| `0x02005e88` | `power_screen` | `(a, b, mode)`: picks picture 70, 69 or 78 and sound 50 or 49; `a` = play the sound, `b` = wait for it |
| `0x0200d248`, `0x0200d318` | key sounds | Skipped while audio is playing |
| `0x0200338c` | `set_setting` | `(index, option text id)`, writes the array at `0x02080c20` |
| `0x02009630` | `photo_msg_10_open` | Camera task, message `0x10`; sets the volume at `0x02009788` |
| `0x020127e0`, `0x02012860` | settings menu option list | Select and open; apply the volume live for setting 30 |
| `0x020153ac` | `audio_msg_10_open` | Music player opens; loads the volume level |
| `0x02015108` | `audio_msg_1e_key` | Music player: volume up (max 7) or previous track |
| `0x02014f88` | `audio_msg_1f_key` | Music player: volume down (min 0) or next track |
| `0x02014820` | `audio_start_track` | |
| `0x020152a0` | `audio_scan_mp3_dir` | Uses the folder name `MP3/` |
| `0x02017dec` | `sd_update` | The `DestBin.bin` updater |
| `0x020283d4` | `icache_flush_all` | |
| `0x02028418` | `dcache_flush` | `(addr, len)`; does nothing for addresses below `0x44000` |
| `0x02028494` | `dcache_invalidate` | `(addr, len)` |
| `0x0202b0f8` | `spi_send_byte` | |
| `0x0202b14c` | `spi_recv_byte` | |
| `0x0202b258` | `spi_dma_rx` | Bulk receive by DMA |
| `0x0202b310` | `spi_cs` | Chip select |
| `0x02038180` | `flash_jedec_id` | |
| `0x020381e0` | `flash_write_enable` | |
| `0x02038298` | `flash_page_read` | |
| `0x02038310` | `spi_read` | `(flash_addr, buf, len)`; used for the backup |
| `0x02038404`, `0x02038458` | flash program | **Writes flash.** `0x02038458` is `flash_program(addr, buf, len)`; only `tools/axsector.py` calls it |
| `0x020384f4` | `flash_sector_erase` | **Erases 4 KiB.** Only `tools/axsector.py` calls it |
| near `0x02038584` | flash block erase | **Never call** (start address approximate) |
| `0x020385c4` | `flash_chip_erase` | **Never call** |
| `0x020422fc` | `usb_dbg_read` | Target of SDK table entry `0x118` |
| `0x02042374` | `usb_dbg_write` | Target of SDK table entry `0x110` |
| `0x0204429c` | `audio_busy` | Returns 1 while audio is playing |
| `0x02044390` | `dac_set_volume` | 0..100; wrapper that ends in `dac_volume_raw` |
| `0x02033ff4` | `dac_volume_raw` | 0..100, clamped; writes `v * 32767 / 100` to the DAC. 13 call sites |
| `0x0202cd60` | `dac_write_volume_reg` | 15-bit digital volume register |
| `0x02047350` | `jpeg_decode` | |

## Tasks

Each task has a table entry of name, 0 and three handlers, and a message table of
(message id, handler) pairs.

| Task name in firmware | Entry | First handler | Message table |
|---|---:|---:|---:|
| `Photo Encode` (camera) | `0x0207d4c0` | `0x02008048` | `0x0207d558` |
| `Play Back` | `0x0207daa0` | `0x0200a778` | |
| `Power Off` | `0x0207de54` | `0x0200c990` | |
| `usb device` | `0x0207dea0` | `0x0200d9cc` | |
| `Video Recorde` | `0x0207deb4` | `0x0200e958` | |
| `Audio Player` (MP3) | `0x0207ef00` | `0x02013e44` | `0x0207ef24` |
| `Main menu` | `0x0207f59c` | `0x02015b90` | `0x0207f5c0` |
| `setting menu` | `0x0207f788` | `0x02016434` | |
| `upgrade` | `0x0207f7a4` | `0x020182fc` | |
| `Game` | `0x0207f7d0` | `0x0201be54` | |
| `Game menu` | `0x0207f7e4` | `0x0201c3d0` | `0x0207f808` |

Audio Player messages: `0x10` open `0x020153ac`, `0x11` `0x02015ac4`, `0x1e` `0x02015108`,
`0x1f` `0x02014f88`, `0x24` `0x02014ce4`, `0x27` `0x02014dfc`, `0x26` `0x02014d44`,
`0x09` `0x02014bfc`, `0x0b` `0x02014c70`, `0x01` `0x0201571c`, `0x1b` `0x020149bc`.

Photo Encode messages: `0x10` open `0x02009630`, `0x11` `0x02008a58`, `0x12` `0x02008ebc`,
`0x27` `0x02008f2c`, `0x28` `0x02009884`, `0x24` `0x02009324`, `0x1e` `0x02009dfc`,
`0x1f` `0x02009384`, `0x26` `0x02009270`, `0x2c` `0x0200917c`, `0x01` `0x020090c4`,
`0x02` `0x02008468`, `0x03` `0x02008430`, `0x06` `0x02008148`, `0x0b` `0x020087e8`.

Only the handlers named in the function table above were read in detail. File types the firmware
knows: `.AVI`, `.JPG`, `.WAV`, `.MP3`; folders `VIDEO/`, `PHOTO/`, `AUDIO/`, `MP3/`.

## Data

| Address | Contents |
|---:|---|
| `0x0206df28` | Table of numeric values, one `u32` per option number |
| `0x0206e334` | String `DestBin.bin` (referenced at `0x02017e60` and `0x02017f08`) |
| `0x0207d0b8` | Settings menu: 16 items, see [settings-menu.md](settings-menu.md) |
| `0x0207d558` | Photo Encode task message table |
| `0x0207ef24` | Audio Player task message table |
| `0x02080c20` | Settings array: option id `0x81000001 + n` per setting |
| `0x020886fc` | State structure read during boot and by `power_screen`; `+0x70` is the volume level 0..7 |
| `0x02089e70` | USB mass-storage state |
| `0x02089eac` | Vendor command state |

## Working with the listing

```
python3 -I tools/analysis/gen.py                      # rebuild listings/code-02000000.txt
python3 -I tools/analysis/xref.py x 0x0206e334        # who references this address or string
python3 -I tools/analysis/xref.py d 0x02017dec 0x02017f40   # annotated disassembly of a range
python3 -I tools/analysis/callers.py 0x02044390       # callers of a function, and pointers to it
```

The listing covers `0x02000000..0x02070000`. The end of that range is constants and strings, which
show up as meaningless instructions. To add a name, edit `tools/analysis/symbols.py` and run
`gen.py` again.
