#!/usr/bin/env python3
"""Regenerate the derived files from the two dumps.

    python3 -I tools/analysis/gen.py

Writes:
    listings/code-02000000.txt      annotated OR1K disassembly of the main code
    docs/resources.md               table of the 80 built-in resources
    docs/settings-menu.md           the settings menu and the English text table, decoded
    images/resources-jpeg.jpg       labelled contact sheet of the JPEG resources
    images/resources-bmp.png        labelled contact sheet of the BMP icons (enlarged)
"""
import hashlib
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools", "third_party", "charmera-sboy"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from or1k_inspect import decode  # noqa: E402
from symbols import SYMBOLS  # noqa: E402

RAM = os.path.join(ROOT, "dump", "20261210-125638", "ram-02000000.bin")
FLASH = os.path.join(ROOT, "dump", "20261210-130158-flash", "flash.bin")
RES = os.path.join(ROOT, "dump", "20261210-130158-flash", "resources")
BASE, CODE_LEN, RES_DIR = 0x02000000, 0x70000, 0x84000
JR_R9 = 0x44004800

ROLES = {
    0: "binary, not decoded",
    18: "background: children with deer",
    19: "background: meadow with « » arrows (selection screen)",
    20: "binary, 108000 bytes, looks like raw pixel data; not decoded",
    21: "plain background, dark blue", 22: "plain background, purple",
    23: "plain background, teal", 24: "plain background, black",
    26: "sound (short click)", 29: "sound",
    34: "game panel with SCORE / NEXT",
    36: "icon: rewind", 37: "icon: fast forward",
    38: "main menu, nothing highlighted", 39: "main menu, game highlighted",
    40: "main menu, music highlighted", 41: "main menu, photo camera highlighted",
    42: "main menu, album highlighted", 43: "main menu, dial (settings?) highlighted",
    44: "main menu, video highlighted",
    62: "digit font: blank", 63: "digit font: colon", 64: "digit font: slash",
    46: "sound (short)", 47: "sound (short)", 48: "sound (short)",
    49: "power-off jingle (played with image 69)",
    50: "power-on jingle (played with image 70)",
    51: "sound",
    65: "binary, font or glyph table; not decoded",
    66: "binary, not decoded",
    67: "binary, 1024 bytes (palette-sized); not decoded",
    68: "binary, 1024 bytes (palette-sized); not decoded",
    69: "**power-off screen** (\"SHUTDOWN\")",
    70: "**power-on screen** (\"WELCOME\")",
    45: "font: 103 glyphs from character 0x20 (table of code, offset)",
    71: "font: glyph bitmaps 32 pixels high (table of offset, width, height)",
    72: "**text table**: 17 languages x 182 strings, see settings-menu.md",
    73: "plain light-blue screen",
    74: "text `Ax3295B-V3.0` (board name)",
    75: "binary, font or glyph table; not decoded",
    76: "icon screen, purpose not traced",
    77: "video camera icon screen, purpose not traced",
    78: "battery screen (shown at boot by power_screen mode 2)",
    79: "charging screen",
}
for _i in range(1, 18):
    ROLES[_i] = "photo frame overlay (black area = photo)"
for _i in range(10):
    ROLES[52 + _i] = "digit font: %d" % _i


def sx(x, n):
    return (x & ((1 << (n - 1)) - 1)) - (x & (1 << (n - 1)))


def cstr(ram, addr):
    o = addr - BASE
    if not 0 <= o < len(ram):
        return None
    e = ram.find(b"\0", o)
    s = ram[o:e]
    if 3 <= len(s) < 80 and all(32 <= c < 127 or c in (10, 13) for c in s):
        return s.decode("latin1").replace("\n", "\\n").replace("\r", "\\r")
    return None


def listing(ram):
    words = struct.unpack("<%dI" % (CODE_LEN // 4), ram[:CODE_LEN])
    out = ["; firmware 20260914 V4.2, RAM %#010x..%#010x (flash.bin offset = address - 0x02000000 + 0x2200)"
           % (BASE, BASE + CODE_LEN),
           "; OR1K little-endian, no delay slots. Labels are ours (tools/analysis/symbols.py).",
           "; The last part of this range is constant data and strings, shown as meaningless instructions.", ""]
    regs = {}
    for i, w in enumerate(words):
        pc = BASE + i * 4
        if pc in SYMBOLS:
            out += ["", "; ======== %s ========" % SYMBOLS[pc]]
        op, d, a, k = w >> 26, (w >> 21) & 31, (w >> 16) & 31, w & 0xFFFF
        note = ""
        if op in (0, 1):
            tgt = (pc + sx(w, 26) * 4) & 0xFFFFFFFF
            if tgt in SYMBOLS:
                note = "   ; " + SYMBOLS[tgt]
        elif op == 6:
            regs[d] = k << 16
        elif op == 0x2A and a == d and d in regs:
            v = regs[d] | k
            s = cstr(ram, v)
            note = "   ; =%#x" % v + (' "%s"' % s if s else "") + ("  " + SYMBOLS[v] if v in SYMBOLS else "")
        out.append("%08x: %08x  %s%s" % (pc, w, decode(w, pc), note))
        if w == JR_R9:
            regs = {}
    return "\n".join(out) + "\n"


def describe(path, blob):
    ext = path.rsplit(".", 1)[1]
    if ext == "jpg":
        from PIL import Image
        with Image.open(path) as im:
            return "JPEG %dx%d" % im.size
    if ext == "bmp":
        w, h = struct.unpack_from("<ii", blob, 18)
        return "BMP %dx%d, %d-bit" % (w, abs(h), struct.unpack_from("<H", blob, 28)[0])
    if ext == "wav":
        ch, rate = struct.unpack_from("<HI", blob, 22)
        bits = struct.unpack_from("<H", blob, 34)[0]
        pos = 12
        while blob[pos:pos + 4] != b"data":
            pos += 8 + struct.unpack_from("<I", blob, pos + 4)[0]
        n = min(struct.unpack_from("<I", blob, pos + 4)[0], len(blob) - pos - 8)
        return "WAV %d Hz, %s, %d-bit, %.2f s" % (rate, "stereo" if ch == 2 else "mono", bits,
                                                  n / (rate * ch * bits // 8))
    return "data, starts `%s`" % blob[:8].hex()


def resources(flash):
    rows = ["# Built-in resources", "",
            "Generated by `tools/analysis/gen.py` from `flash.bin`. The directory is at flash offset "
            "`0x84000`: 80 entries of `(u32 offset, u32 length)`, offsets relative to `0x84000`. "
            "The resources are packed back to back with no gaps.", "",
            "Files are in `dump/20261210-130158-flash/resources/`. \"Role\" is what the picture or "
            "sound looks like, or what the code does with it where that was traced (69, 70, 78, 49, 50).", "",
            "| id | file | flash offset | length | format | role |", "|---:|---|---:|---:|---|---|"]
    names = {int(n[:3]): n for n in os.listdir(RES)}
    seen = {}
    for i in range(80):
        off, length = struct.unpack_from("<II", flash, RES_DIR + 8 * i)
        blob = flash[RES_DIR + off:RES_DIR + off + length]
        path = os.path.join(RES, names[i])
        with open(path, "rb") as f:
            if f.read() != blob:
                raise SystemExit("resource file %s does not match flash.bin" % names[i])
        role = ROLES.get(i, "")
        digest = hashlib.sha256(blob).digest()
        if digest in seen:
            role += " (identical to %d)" % seen[digest]
        seen.setdefault(digest, i)
        rows.append("| %d | `%s` | `%#x` | %d | %s | %s |" % (i, names[i], RES_DIR + off, length,
                                                             describe(path, blob), role))
    return "\n".join(rows) + "\n"


def glyph(c):
    """Text is stored as glyph numbers, not ASCII. Mapping worked out from the English strings."""
    if c == 0:
        return " "
    if 0x09 <= c <= 0x12:
        return chr(ord("0") + c - 0x09)
    if 0x14 <= c <= 0x2D:
        return chr(ord("A") + c - 0x14)
    if 0x2E <= c <= 0x47:
        return chr(ord("a") + c - 0x2E)
    return {1: "!", 5: ",", 6: "-", 7: ".", 8: "/"}.get(c, "<%x>" % c)


def text_table(flash, lang=0):
    off, length = struct.unpack_from("<II", flash, RES_DIR + 8 * 72)
    d = flash[RES_DIR + off:RES_DIR + off + length]
    if d[:2] != b"MX":
        raise SystemExit("resource 72 is not the text table")
    count = d[3]
    block = struct.unpack_from("<I", d, 8 + 8 * lang + 4)[0]
    n = (struct.unpack_from("<H", d, block + 8 + 6)[0] - 8) // 8
    out = []
    for i in range(n):
        _w, _h, chars, o = struct.unpack_from("<4H", d, block + 8 + 8 * i)
        out.append("".join(glyph(c) for c in struct.unpack_from("<%dH" % chars, d, block + o)))
    return count, out


def settings_menu(ram, flash):
    langs, text = text_table(flash)
    values = struct.unpack_from("<%dI" % len(text), ram, 0x0206DF28 - BASE)
    current = struct.unpack_from("<64I", ram, 0x02080C20 - BASE)

    def name(sid):
        return text[sid & 0xFFFF] if sid >> 16 == 0x8100 else "%#x" % sid

    rows = ["# Settings menu and text table", "",
            "Generated by `tools/analysis/gen.py`.", "",
            "## Settings menu", "",
            "Table at `0x0207d0b8`, 16 items of 20 bytes: setting index, icon id, title text id, "
            "option count, pointer to the options (8 bytes each: 0, text id). The chosen option's text id "
            "is stored in the settings array at `0x02080c20 + 4 * index`. `get_setting` turns it into a "
            "number through the table at `0x0206df28` (entry = text id - `0x81000001`); that number is "
            "shown in brackets. \"At snapshot\" is what the camera had selected when its RAM was read.", "",
            "| # | Setting | Title | Options (value) | At snapshot |", "|---:|---:|---|---|---|"]
    for i in range(16):
        idx, _icon, title, cnt, ptr = struct.unpack_from("<5I", ram, 0x0207D0B8 - BASE + 20 * i)
        opts = []
        if cnt and 0x0207C000 <= ptr < 0x02081000:
            for k in range(cnt):
                sid = struct.unpack_from("<I", ram, ptr - BASE + 8 * k + 4)[0]
                if sid >> 16 == 0x8100:
                    opts.append("%s (%d)" % (name(sid), values[(sid & 0xFFFF) - 1]))
        now = name(current[idx]) if opts else ""
        rows.append("| %d | %d | %s | %s | %s |" % (i + 1, idx, name(title),
                                                   ", ".join(opts) or "(action or info)", now))
    rows += ["", "## Text table (resource 72)", "",
             "Header `MX`, %d languages; then per language an id and the offset of its block. A block "
             "is 8 header bytes, then one 8-byte record per string (pixel width, height 32, character "
             "count, offset in the block), then the characters as 16-bit glyph numbers. Glyph numbers "
             "are not ASCII: 0 is space, 9..18 are the digits, 20..45 are A..Z, 46..71 are a..z; "
             "codes shown as `<xx>` are glyphs of other alphabets or symbols that were not mapped. "
             "A string's id in code is `0x81000000 +` its number below." % langs, "",
             "English (language 0), %d strings:" % len(text), "",
             "| # | Text |", "|---:|---|"]
    rows += ["| %d | %s |" % (i, t.replace("|", "\\|")) for i, t in enumerate(text)]
    return "\n".join(rows) + "\n"


def sheets():
    from PIL import Image, ImageDraw
    names = sorted(os.listdir(RES))

    def sheet(ext, cell, cols, scale, out):
        files = [n for n in names if n.endswith(ext)]
        rows = -(-len(files) // cols)
        cw, ch = cell[0] + 8, cell[1] + 22
        img = Image.new("RGB", (cols * cw + 8, rows * ch + 8), (34, 34, 34))
        draw = ImageDraw.Draw(img)
        for idx, n in enumerate(files):
            with Image.open(os.path.join(RES, n)) as im:
                im = im.convert("RGB")
                size = "%dx%d" % im.size
                if scale != 1:
                    im = im.resize((im.width * scale, im.height * scale), Image.NEAREST)
                im.thumbnail(cell)
                x, y = 8 + (idx % cols) * cw, 8 + (idx // cols) * ch
                draw.text((x, y), "%d  %s" % (int(n[:3]), size), fill=(230, 230, 230))
                img.paste(im, (x, y + 14))
        img.save(out, quality=88)

    sheet(".jpg", (200, 150), 8, 1, os.path.join(ROOT, "images", "resources-jpeg.jpg"))
    sheet(".bmp", (200, 132), 8, 4, os.path.join(ROOT, "images", "resources-bmp.png"))


def main():
    with open(RAM, "rb") as f:
        ram = f.read()
    with open(FLASH, "rb") as f:
        flash = f.read()
    if flash[0x2200:0x2200 + CODE_LEN] != ram[:CODE_LEN]:
        raise SystemExit("code in the RAM snapshot and in flash.bin differ")
    for d in ("listings", "docs", "images"):
        os.makedirs(os.path.join(ROOT, d), exist_ok=True)
    with open(os.path.join(ROOT, "listings", "code-02000000.txt"), "w") as f:
        f.write(listing(ram))
    with open(os.path.join(ROOT, "docs", "resources.md"), "w") as f:
        f.write(resources(flash))
    with open(os.path.join(ROOT, "docs", "settings-menu.md"), "w") as f:
        f.write(settings_menu(ram, flash))
    sheets()
    print("done")


if __name__ == "__main__":
    main()
