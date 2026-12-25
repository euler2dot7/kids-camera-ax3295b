# File system layer and settings storage

Firmware `20260914 V4.2`. Read from `listings/code-02000000.txt` and the RAM snapshot only; nothing
here was run on the camera. Each statement is marked **[disasm]** (read directly from the code or
the dump) or **[guess]** (inferred). Names are ours.

Calling convention: arguments in `r3`, `r4`, `r5`, `r6`; result in `r11`.

## Summary

- The firmware contains **FatFs** (ChaN), about R0.13, with long file names, exFAT, fast seek and
  code page 936 (GBK). **[disasm]** for the features, **[guess]** for the exact release.
- Above it sits a thin **wrapper with integer file handles 0..3**. All firmware code that reads or
  writes files uses the wrapper (18 callers of open, 26 of read, 23 of write). Our code should
  too. **[disasm]**
- Directories are listed by calling FatFs directly (`f_findfirst` / `f_findnext` / `f_closedir`).
  There is no wrapper for that. **[disasm]**
- Paths are plain 8-bit strings relative to the card root, with `/`, no drive prefix:
  `"DestBin.bin"`, `"MP3/NAME.MP3"`. **[disasm]**
- Settings live in one 4 KiB sector of the SPI flash at `0x205000`, not on the card. **[disasm]**
- A small bookmark file on the SD card is feasible with calls the firmware already uses for its
  own hidden index file `VIDEO.LST`. **[disasm]** for the sequence, untested for our use.

## 1. Wrapper layer (use this for files)

Four slots of `0x24c` bytes at `0x02087900`: a 16-bit "in use" flag at +0, then a FatFs `FIL`
(`0x248` bytes) at +4. A handle is the slot index. **[disasm]**

| Address | Name | Arguments | Returns | Notes | Conf. |
|---:|---|---|---|---|---|
| `0x02061b68` | `fs_mount` | (argument ignored) | 0 or -1 | Clears the `FATFS` at `0x02098b00` and all four slots, then `f_mount(&fs, "", 1)`. Closes nothing cleanly: do not call while files are open | disasm |
| `0x02061b18` | `fs_slots_clear` | none | 0 | `memset` of the four slots | disasm |
| `0x02061bc8` | `fs_open` | `r3` path, `r4` mode | handle 0..3, or -1 | First free slot; `f_open(slot+4, path, mode & 0xff)`. The FatFs error code is lost | disasm |
| `0x02061c90` | `fs_close` | `r3` handle | 0 or -1 | Frees the slot, then `f_close` (which syncs) | disasm |
| `0x02061d08` | `fs_read` | `r3` handle, `r4` buf, `r5` len | bytes read, or -1 | `f_read` | disasm |
| `0x02061d80` | `fs_write` | `r3` handle, `r4` buf, `r5` len | bytes written, or -1 | `f_write` | disasm |
| `0x02061df8` | `fs_lseek` | `r3` handle, `r4` offset | the offset on success; -1 bad handle, -2 not open, -3 seek error | Absolute only. The offset is sign-extended to 64 bits. A third argument is passed by some callers and ignored | disasm |
| `0x020620bc` | `fs_size` | `r3` handle | size (low 32 bits), or -1 | Reads `FIL.obj.objsize` (slot +0x10). 20 callers | disasm |
| `0x020622a8` | `fs_tell` | `r3` handle | position (low 32 bits), or -1 | Reads `FIL.fptr` (slot +0x30). 2 callers | disasm |
| `0x020622f4` | `fs_sync` | `r3` handle | 0 or -1 | `f_sync`. **No caller in the firmware**, so the wrapper itself is unexercised; `f_sync` is exercised through `f_close` | disasm |
| `0x020621f4` | `fs_fastseek_on` | `r3` handle | 0 or -1 | Sets `FIL.cltbl` to a shared table at `0x0208a6cc` (first word `0x1000`) and calls `f_lseek(fp, CREATE_LINKMAP)`. One caller, in Play Back. One file at a time | disasm |
| `0x02062154` | `fs_free_sectors` | none | free space in 512-byte sectors | `f_getfree("")`, clusters x cluster size | disasm |
| `0x02062024` | `fs_cluster_bytes` | none | cluster size in bytes | `fs.csize << 9` | disasm |
| `0x02061e7c`, `0x02061efc`, `0x02061f7c`, `0x02062048`, `0x02062108` | raw sector helpers | | | Bypass FatFs for video recording and playback (go through the disk I/O pointers). Not needed, not analysed | disasm / guess |

Open modes seen in callers, standard FatFs values **[disasm]**:

| Mode | Meaning | Used by |
|---:|---|---|
| 1 | read | updater, audio player (`0x020148d0`), playback |
| 3 | read + write, file must exist | `VIDEO.LST` (`0x020043c8`, `0x020047a8`), video |
| 7 | read + write + create new (fails if it exists) | `VIDEO.LST` (`0x020043e4`), photo (`0x02007448`) |
| 11 | read + write + create always (truncate) | video (`0x0200e7b0`) |

`0x10` (open always) and `0x30` (append) are standard FatFs but not used by any caller. **[guess]**
that they work.

Limits: at most 4 files open in the whole firmware. The audio player keeps one open while a track
plays (handle stored at `0x020851ac + 0x1c`). The wrapper has no locking. **[disasm]**

## 2. FatFs functions called directly

Identified by their callers and by their order, which matches the FatFs source file. They return a
FatFs `FRESULT` (0 = OK).

| Address | Name | Arguments | Evidence | Conf. |
|---:|---|---|---|---|
| `0x0206659c` | `f_mount` | fs, path, opt | called by `fs_mount` | disasm |
| `0x0206664c` | `f_open` | fp, path, mode | called by `fs_open` | disasm |
| `0x02066b10` | `f_read` | fp, buf, len, *done | | disasm |
| `0x02066e1c` | `f_write` | fp, buf, len, *done | | disasm |
| `0x020671ac` | `f_sync` | fp | called by `f_close` | disasm |
| `0x02067428` | `f_close` | fp | | disasm |
| `0x02067474` | `f_lseek` | fp, offset low (`r4`), offset high (`r5`) | 64-bit offset | disasm |
| `0x02067a70` | `f_opendir` | dp, path | called by `f_findfirst` | disasm |
| `0x02067ba0` | `f_closedir` | dp | `0x0201538c`, `0x02001f8c` | disasm |
| `0x02067bdc` | `f_readdir` | dp, fno (0 = rewind) | called by `f_findnext` | disasm |
| `0x02067c80` | `f_findnext` | dp, fno | `0x02015380`; matches `fno+0x1a` against the pattern at `dp+0x48` | disasm |
| `0x02067d24` | `f_findfirst` | dp, fno, path, pattern | `0x02015314` with `"MP3"`, `"*.*"` | disasm |
| `0x02067d78` | `f_stat` | path, fno | no caller; shape matches (returns 6 for the root) | guess |
| `0x02067e00` | `f_getfree` | path, *nclst, **fs | `0x0200d874` | disasm |
| `0x020680cc` | `f_truncate` | fp | by position only, no caller | guess |
| `0x02068248` | `f_unlink` | path | 9 callers, each with one path argument | disasm (role), guess (name) |
| `0x020683c8` | `f_mkdir` | path | called with `"VIDEO"`, `"PHOTO"`, `"MP3"` at `0x0200d490..0x0200d4f8` | disasm |
| `0x02068648` | `f_rename` | old, new | `0x0200e654`, `0x0200e830` | disasm (role) |
| `0x02068928` | `f_chmod` | path, attr, mask | `0x020043fc` with attr = mask = 6 (hidden + system) right after creating `VIDEO.LST` | guess |
| `0x020690c4` | `f_mkfs` | | called from the settings menu (Format). **Never call** | guess |

Structure sizes the caller must provide **[disasm]**, from the stack frames of
`audio_scan_mp3_dir` (`0x020152a0`) and `0x02001ddc`:

| Structure | Size | Fields that matter |
|---|---:|---|
| `FIL` | `0x248` | inside the wrapper slots; never allocate one yourself |
| `DIR` | `0x4c` | opaque; pattern pointer at +0x48 |
| `FILINFO` | `0x11c` | +0 size (64-bit, low word first), +8 date, +0xa time, +0xc attributes, +0xd short name (13 bytes), **+0x1a long name** (up to 255 bytes + NUL) |
| `FATFS` | `0x23c` | the single instance at `0x02098b00` |

An empty name (`fno[0x1a] == 0`) marks the end of the listing. **[disasm]**

How the stock player lists `MP3/` (`0x020152a0`) **[disasm]**: copy `"MP3/"` without the trailing
slash, `f_findfirst(dp, fno, "MP3", "*.*")`, then for each entry skip names starting with `.`,
keep those where `0x02001274(name)` returns 3 (MP3 by extension) and whose length is at most 127,
`strcpy` the name into a list of 129-byte records (pointer at `0x020851ac`), at most 512 entries,
`f_findnext`, finally `f_closedir`. To open a track it builds `"MP3/" + name` and calls
`fs_open(path, 1)` (`0x020148a0..0x020148d0`).

## 3. Paths and names

- No drive prefix; the mount path is the empty string at `0x0206e822`. **[disasm]** A `"0:"`
  prefix probably also works. **[guess]**
- Separator `/`. Paths are relative to the card root. Whether a current directory exists
  (`f_chdir`) was not determined; no caller uses one.
- Folder constants: `"VIDEO/"` `0x0206deb3`, `"PHOTO/"` `0x0206deba`, `"AUDIO/"` `0x0206dec1`,
  `"MP3/"` `0x0206e24a`, `"/"` `0x0206e24d`, `"*.*"` `0x0206def8`. **[disasm]**
- **Long file names are on.** Names are 8-bit strings (`TCHAR` = `char`), ASCII plus **GBK
  (code page 936) double-byte** for everything else, Cyrillic included. Not UTF-8, not UTF-16.
  **[disasm]**: `ff_uni2oem` (`0x0206a5e0`) and `ff_oem2uni` (`0x0206a6a8`) test for code page
  `0x3a8` = 936 and binary-search tables of `0x5520` four-byte entries.
- **The GBK tables are only loaded while the stock Audio Player task is open.** Its start handler
  (`0x02013e44`) calls `0x02015944` and `0x02015a04`, which read resource 75 into a buffer pointed
  to by `0x02085190` (Unicode to GBK) and resource 65 into `0x0208518c` (GBK to Unicode), 87 KiB
  each, from the heap. Its close handler frees them (`0x020159c0`, `0x02015a80`). In the snapshot
  both pointers are 0. **[disasm]** With the pointers at 0 the search runs on whatever is at
  address 0, so any non-ASCII character in a name is converted wrongly. **[guess]** for the exact
  effect. Our player must call the two load functions when it starts and the two free functions
  when it ends, or restrict itself to ASCII names.
- `0x0206a544(src, dst)` converts a GBK string to 16-bit Unicode (one caller, `0x02051c20`).
  **[disasm]**
- exFAT support is compiled in (64-bit sizes, extra `FIL` fields, `FATFS.dirbuf`). The card in the
  snapshot is FAT32 with 32 KiB clusters. **[disasm]**

## 4. Card state

Byte at `0x020886fc + 5` (`0x02088701`), maintained by the card poll `0x0200d5d4` **[disasm]**:

| Value | Meaning |
|---:|---|
| 0 | no card |
| 1 | card detected, mount pending (transitional) |
| 2 | mount failed |
| 3 | mounted, card full (free space 0) |
| 4 | mounted, ready |

The stock player refuses to start a track unless the value is 3 or 4 (`0x0201483c`). The updater
only requires non-zero and mounts by itself. Free space in KiB is kept at `0x020886fc + 0x54`.
For our code: require 3 or 4 before any file call; require 4 before writing. Do not call
`fs_mount` ourselves.

After mounting, the firmware creates `VIDEO`, `PHOTO` and `MP3` if missing (`0x0200d44c`) and
scans `VIDEO/` and `PHOTO/` with `0x02001ddc`. **That scan deletes every file smaller than 512
bytes in those two folders** (`0x02001ec8..0x02001f1c`). **[disasm]** `MP3/` is not scanned that
way.

## 5. Settings storage

**[disasm]** throughout.

- `set_setting` (`0x0200338c`) only writes RAM: `array[index] = value` for index 0..126, array at
  `0x02080c20`. `0x020033c8` reads the raw word back.
- `settings_save` (`0x020030d4`) stores a checksum in word 127 (sum of words 0..126, or
  `0xaa55aa55` if that sum is 0), then **erases the 4 KiB flash sector** at the address held in
  `0x02080c00` (`flash_sector_erase`, `0x020384f4`) and programs the 512-byte array in two
  256-byte pages (`0x02038458(addr, buf, len)`). It refuses addresses below `*0x0208a04c`
  (`0x84000`) or above `0x3fdfff`.
- The address is `0x205000` in the snapshot: the first sector boundary after the last resource.
  It is computed by `0x0204d9a8`. `flash.bin` at `0x205000` equals the RAM array.
- `settings_load` (`0x020032dc`) reads the 512 bytes with `spi_read`, checks the checksum, and on
  mismatch zeroes the array and calls `settings_defaults` (`0x02003194`), which saves.
- Callers of `settings_save`: defaults, the Power Off task (`0x0200c9b4`), the settings menu
  (`0x02012d4c`), and the music player's two volume keys (`0x020150c4`, `0x02015278`).
- The defaults routine writes indices up to 38. Words 40..126 are zero in the snapshot and no code
  that was read touches them.

## 6. Storing a bookmark

**Recommended: a small file in the card root.** Known-good sequence, copied from the firmware's
own `VIDEO.LST` handling (`0x020043bc..0x020043fc` and `0x020047a4..0x020047d8`):

```
fd = fs_open("ABOOK.DAT", 3);              /* existing file, read + write */
if (fd < 0) fd = fs_open("ABOOK.DAT", 7);  /* else create it */
if (fd < 0) give up;
fs_lseek(fd, 0);
fs_write(fd, buf, len);                    /* fixed length, overwrite in place */
fs_close(fd);                              /* f_close syncs */
```

The firmware also hides its file with `f_chmod(path, 6, 6)`; optional.

Points to respect:

- Keep the file out of `VIDEO/` and `PHOTO/` (files under 512 bytes are deleted there).
  The root or `MP3/` is fine; the stock player ignores non-MP3 names.
- Write a fixed-size record over the old one. Overwriting inside an allocated cluster changes no
  FAT chain, so a power cut can damage only that record. Add a checksum and keep two copies.
- The audio file stays open during playback, so the bookmark needs a second handle. Four exist.
- Write on pause, stop, track change and before power-off, not continuously.
- Do nothing with files while the camera is in USB mode: the PC owns the card then.

**Alternative: spare words of the settings array** (indices 40..126) followed by
`settings_save`. It survives card changes, but every save erases and rewrites a flash sector, a
bad checksum resets all settings to defaults, and it is a flash write. Not recommended as the
main store.

## Data addresses

| Address | Contents | Conf. |
|---:|---|---|
| `0x02087900` | 4 file slots x `0x24c` (flag, `FIL`) | disasm |
| `0x02098b00` | `FATFS` (`0x23c` bytes); +0 type (3 = FAT32), +0xa cluster size in sectors | disasm |
| `0x02088230`, `0x02088430` | FatFs long-name buffer and directory buffer (pointers in `FATFS` +0xc, +0x10) | disasm |
| `0x0208a6cc` | shared fast-seek cluster table | disasm |
| `0x0208518c`, `0x02085190` | pointers to the GBK tables (0 unless loaded) | disasm |
| `0x020851ac` | audio player state: +0 name list (129-byte records), +0xc current index, +0x1c open handle | disasm |
| `0x02088701` | card state byte (see section 4) | disasm |
| `0x02080c00` | flash address of the settings sector (`0x205000`) | disasm |
| `0x02080c20` | settings array, 127 words + checksum | disasm |
| `0x02080e58`, `0x02080e54` | `VIDEO.LST` file name and its handle | disasm |
| `0x0208e6cc..0x0208e6e0` | disk I/O pointers set at boot by `0x020623d4`: RTC time `0x02036a58`, write `0x02037f10`, status `0x02037ee8`, read `0x02037fe0`, init `0x020378d4` | disasm |

Helpers seen next to the file code **[disasm]**: `memcpy` `0x0206a918`, `memset` `0x0206ac10`,
`strcpy` `0x0206b1c8`, `strcat` `0x0206ae10`, `strlen` `0x0206b288`, `memcmp` `0x0206a868`,
file type by extension `0x02001274` (3 = MP3), heap `alloc(size, align)` `0x02039b28` and `free`
`0x02039bf8`, resource address / size / read by id `0x0204da1c` / `0x0204dab0` / `0x0204db30`.

## Not determined

- Whether `fs_read` / `fs_write` buffers need a particular alignment. The SD driver transfers one
  sector at a time through `0x020376c8(buf, sector, write)`; its DMA requirements were not read.
  Firmware callers use heap buffers aligned to 32 bytes or word-aligned static buffers, so do the
  same.
- Whether FatFs file locking, relative paths or re-entrancy are compiled in.
- The exact FatFs release.
- `fs_sync`, `f_stat` and `f_truncate` have no callers, so they are untested code paths.
- What a wrong GBK conversion does to a listing in practice.
- Nothing here has been executed from our own code yet.
