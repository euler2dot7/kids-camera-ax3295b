#!/usr/bin/env python3
"""Make replacement pictures for the camera's flash resources (firmware 20260914 V4.2).

    python3 -I tools/mkpicture.py

Reads shotdown.png, boot.png, bg_player.png, "main page background.png" and the six tile pictures from art/ and writes
build/res-NNN.bin (to be written at the resource's flash offset with tools/axsector.py)
plus build/preview-*.png. Needs Pillow.

Recipe, the one first used for the power-off picture (docs/pictures.md): the original
file's own SOI/APPn header, one APP2 segment of zeros as padding, then tables and scan made by
Pillow (baseline, 4:2:0, standard Huffman tables). Bytes of the slot that share a flash sector
with an unrelated neighbour are left as they are and end up after our EOI.
"""
import io
import os
import struct
import sys
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "dump", "20261210-130158-flash", "resources")
FLASH = os.path.join(ROOT, "dump", "20261210-130158-flash", "flash.bin")
ART = os.path.join(ROOT, "art")
OUT = os.path.join(ROOT, "build")
RES_DIR = 0x84000


def slot(flash, n):
    off, length = struct.unpack_from("<II", flash, RES_DIR + 8 * n)
    return RES_DIR + off, length


def first_dqt(b):
    i = 2
    while b[i + 1] != 0xDB:
        if b[i] != 0xFF or b[i + 1] == 0xDA:
            raise SystemExit("unexpected JPEG structure")
        i += 2 + struct.unpack(">H", b[i + 2:i + 4])[0]
    return i


def encode(im, header, room, exact):
    """Highest quality whose tables + scan fit in `room`; padded with an APP2 segment when `exact`."""
    for q in range(96, 40, -1):
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=q, subsampling=2, progressive=False, optimize=False)
        body = buf.getvalue()
        body = body[first_dqt(body):]
        pad = room - len(body)
        if pad == 0 or pad >= 4 or (pad > 0 and not exact):
            padseg = b"" if not exact or pad == 0 else b"\xff\xe2" + struct.pack(">H", pad - 2) + b"\0" * (pad - 4)
            return header + padseg + body, q
    raise SystemExit("does not fit")


def fit_43(path):
    im = Image.open(path).convert("RGB")
    w, h = im.size
    cw = h * 4 // 3
    x0 = (w - cw) // 2
    return im.crop((x0, 0, x0 + cw, h)).resize((320, 240), Image.LANCZOS)


TILE_FILL = (152, 108, 200)          # the purple of the owner's icons, under their soft edges
# main menu selection -> resource (table at 0x0206e2d4 in the firmware) and the icon file of that tile
MENU = [(41, "camera.png"), (44, "video.png"), (40, "game.png"), (42, "pucures.png"), (39, "player_icon.png"), (43, "settings.png")]
TILE_CENTRES = [(61, 65), (160, 65), (259, 65), (61, 177), (160, 177), (259, 177)]
TILE, TILE_SELECTED = 74, 96


def tile(icon, size, selected=False):
    """The icon as a rounded square with a rim: thin and dark, or white when it is the selected one."""
    scale = 4
    n = size * scale
    big = Image.new("RGBA", (n, n), TILE_FILL + (255,))
    big.alpha_composite(icon.convert("RGBA").resize((n, n), Image.LANCZOS))
    big = big.convert("RGB")
    radius = n * 16 // 100
    mask = Image.new("L", big.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, n - 1, n - 1), radius=radius, fill=255)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, n - 1, n - 1), radius=radius,
                                          outline=(255, 255, 255) if selected else (70, 60, 90), width=scale * (3 if selected else 1))
    return big.resize((size, size), Image.LANCZOS), mask.resize((size, size), Image.LANCZOS)


def main():
    with open(FLASH, "rb") as f:
        flash = f.read()
    os.makedirs(OUT, exist_ok=True)
    made = []

    def original(n):
        off, length = slot(flash, n)
        return off, flash[off:off + length]

    def write(n, data, note):
        off, _ = slot(flash, n)
        name = "res-%03d.bin" % n
        with open(os.path.join(OUT, name), "wb") as f:
            f.write(data)
        made.append((off, name, len(data), note))

    # --- power-off (69) and power-on (70) pictures. The last bytes of each slot share a flash sector
    #     with the next resource (69: the start of 70; 70: a text table) and are left as they are. ---
    for n, source, what in ((69, "shotdown.png", "power-off"), (70, "boot.png", "power-on")):
        off, orig = original(n)
        keep = (off + len(orig)) & 0xFFF
        header = orig[:first_dqt(orig)]
        im = fit_43(os.path.join(ART, source))
        data, q = encode(im, header, len(orig) - keep - len(header), True)
        write(n, data + orig[len(orig) - keep:], "%s picture, quality %d" % (what, q))
        Image.open(io.BytesIO(data)).resize((640, 480)).save(os.path.join(OUT, "preview-res-%03d.png" % n))

    # --- player background into resource 20 (was raw data of a game, 108,000 bytes) ---
    _, shutdown = original(69)
    im = fit_43(os.path.join(ART, "bg_player.png"))
    data, q = encode(im, shutdown[:first_dqt(shutdown)], slot(flash, 20)[1], False)
    write(20, data, "player background, quality %d; the rest of the slot keeps the old game data" % q)
    Image.open(io.BytesIO(data)).resize((640, 480)).save(os.path.join(OUT, "preview-res-020.png"))

    # --- main menu, resources 38..44: the owner's background and six tiles; in 38 none is selected ---
    back = fit_43(os.path.join(ART, "main page background.png"))
    icons = [Image.open(os.path.join(ART, name)) for _, name in MENU]
    sheet = Image.new("RGB", (4 * 324, 2 * 244), (34, 34, 34))
    for k, n in enumerate(range(38, 45)):
        off, orig = original(n)
        im = back.copy()
        for i, ((res, _), (cx, cy)) in enumerate(zip(MENU, TILE_CENTRES)):
            size = TILE_SELECTED if res == n else TILE
            t, m = tile(icons[i], size, res == n)
            im.paste(t, (cx - size // 2, cy - size // 2), m)
        header = orig[:first_dqt(orig)]
        keep = (off + len(orig)) & 0xFFF if n == 44 else 0       # 44's end shares a sector with resource 45
        data, q = encode(im, header, len(orig) - keep - len(header), True)
        write(n, data + orig[len(orig) - keep:], "main menu, quality %d" % q)
        sheet.paste(Image.open(io.BytesIO(data)), (2 + (k % 4) * 324, 2 + (k // 4) * 244))
    sheet.save(os.path.join(OUT, "preview-menu.png"))

    for off, name, length, note in made:
        n = int(name[4:7])
        if length != slot(flash, n)[1] and n != 20:
            raise SystemExit("%s has the wrong length" % name)
        Image.open(io.BytesIO(open(os.path.join(OUT, name), "rb").read())).load()
        print("%#x:build/%s  %6d bytes  %s" % (off, name, length, note))


if __name__ == "__main__":
    sys.exit(main())
