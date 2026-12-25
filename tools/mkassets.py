#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the card folder POLIPO/ for the camera version of «Il polipo rosso».

    python3 -I tools/mkassets.py [path to polipo-rosso]      (default: ~/work/polipo-rosso)

Writes build/POLIPO/ (to be copied to the root of the camera's SD card), game/assets.h
(the ids the C code uses) and build/preview-polipo-*.png. Needs Pillow and ffmpeg.

POLIPO.DAT, little-endian:
    0x00  "POLI", u32 version
    0x08  u32 palette offset   (256 x u32: alpha5 << 16 | RGB565, the camera's OSD palette format)
    0x0c  u32 sprite count, u32 sprite table offset   ({u16 w, u16 h, u32 offset}; 8-bit pixels, row by row, 0xff = see-through)
    0x14  u32 note count,   u32 note table offset     ({u32 offset, u32 bytes}; 16 kHz 16-bit mono PCM)
    0x1c  u32 song count,   u32 song table offset     ({u32 offset, u32 events}; {u16 centiseconds, s8 perch, s8 named rung})
    0x24  u32 file size
The pictures follow the shapes and colours of polipo-rosso/web/src/ui/paint.js; the sounds are its own.
"""
import math
import os
import re
import struct
import subprocess
import sys
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/work/polipo-rosso")
OUT = os.path.join(ROOT, "build", "POLIPO")
FONT = os.path.join(SRC, "web", "assets", "Baloo2.ttf")
SERIF = "/usr/share/fonts/noto/NotoSerif-Bold.ttf"
DEFAULT_PALETTE = os.path.join(ROOT, "dump", "20261210-130158-flash", "resources", "067.bin")
SS = 8                                   # supersampling for the drawings
NAMED_BASE, SPRITE_BASE, SPRITE_COLOURS = 24, 40, 176
CLEAR = 0xFF

# Fixed colours of the scene, palette entries 24.. (enum COL_* in assets.h)
NAMED = [("SEA", "#49A9E0"), ("SEA_DEEP", "#2F8FD0"), ("CARD", "#FFFDF7"), ("RAIL", "#B9B9B9"), ("RAIL_DARK", "#8A8A8A"),
         ("RUNG", "#5A5A5A"), ("YELLOW", "#FFD93D"), ("PINK", "#FF8CC6"), ("BLUE", "#4DA3FF"), ("ORANGE", "#FF6A00"),
         ("GREEN", "#35C46A"), ("RED", "#F2554F"), ("INK", "#4A2C12"), ("WHITE", "#FFFFFF"), ("CREAM", "#F3E7D0"),
         ("SAND", "#F6DFA4")]

MIDIS = [60, 62, 64, 65, 66, 67, 69, 71, 72, 73, 74]          # the ladder in Do and in Re
VOICE = ["su_giu", "dove", "cerca", "polipo", "eco", "guarda", "che_nota", "canzone", "party", "avanti",
         "praise1", "praise2", "praise3", "praise4", "n0", "n1", "n2", "n3", "n4", "n5", "n6", "n0s", "n3s"]
STEPS = ["Do", "Re", "Mi", "Fa", "Sol", "La", "Si"]
ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII"]
SEMIS = [0, 2, 4, 5, 7, 9, 11, 12]
# the song (web/src/domain/song.js): part -> list of (semis, beats); only what the cut files and the follow tables need
PARTS = {
    "VERSE_1": [4, 1, 2, .5, 4, .5, 0, 1, 7, 1, 4, .5, 7, .5, 5, .5, 4, .5, 2, 2, 5, 1, 2, .5, 5, .5, 4, .5, 5, .5, 7, 1,
                5, .5, 4, .5, 2, .5, 0, .5, 2, 2],
    "VERSE_2": [9, .5, 7, .5, 5, .5, 4, .5, 2, .5, 4, .5, 5, .5, 2, .5, 4, .5, 2, .5, 0, 3,
                2, .5, 4, .5, 5, .5, 2, .5, 7, .5, 4, .5, 0, .5, 4, .5, -3, .5, 0, .5, -1, .5, 2, .5, 0, 2],
    "INTERVALS": [x for s in [0, 2, 0, 4, 0, 5, 0, 7, 0, 9, 0, 11, 0, 12] for x in (s, 1)],
    "DOWN": [11, .5, 9, .5, 7, .5, 5, .5, 4, .5, 2, .5, 0, 1],
    "ARP": [4, 1, 7, 1, 4, 1],
    "CADENCE": [0, 2, 5, 2, 0, 2, -5, 2, 0, 3],
}
NAMED_PARTS = {"INTERVALS", "DOWN", "ARP", "CADENCE"}
WHOLE = ["VERSE_1", "VERSE_2", "INTERVALS", "DOWN", "ARP", "CADENCE"]
# files S<scale><n>.MP3: the pieces the levels play, then the whole song of that scale
SONG_FILES = [("VERSE_1",), ("VERSE_2",), ("INTERVALS",), ("CADENCE",), tuple(WHOLE)]


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rung_of(semis):
    if semis == 12:
        return 7
    s = semis % 12
    return SEMIS.index(s) if s in SEMIS[:7] else -1


# ---------------------------------------------------------------- drawing (supersampled RGBA)
class Canvas:
    """Unit coordinates around (0, 0), `scale` final pixels per unit."""

    def __init__(self, w, h, scale, cx=None, cy=None):
        self.w, self.h, self.k = w, h, scale * SS
        self.img = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)
        self.cx = (w / 2 if cx is None else cx) * SS
        self.cy = (h / 2 if cy is None else cy) * SS

    def p(self, x, y):
        return (self.cx + x * self.k, self.cy + y * self.k)

    def dot(self, x, y, r, fill):
        self.ellipse(x, y, r, r, fill)

    def ellipse(self, x, y, rx, ry, fill=None, outline=None, width=0):
        a, b = self.p(x - rx, y - ry), self.p(x + rx, y + ry)
        self.d.ellipse([a, b], fill=fill, outline=outline, width=int(width * self.k))

    def line(self, pts, fill, width):
        pts = [self.p(*q) for q in pts]
        self.d.line(pts, fill=fill, width=max(1, int(width * self.k)), joint="curve")
        r = width * self.k / 2
        for x, y in (pts[0], pts[-1]):
            self.d.ellipse([x - r, y - r, x + r, y + r], fill=fill)

    def quad(self, a, c, b, fill, width, close=None):
        pts = [((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * c[0] + t * t * b[0],
                (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * c[1] + t * t * b[1]) for t in [i / 16 for i in range(17)]]
        if close:
            self.d.polygon([self.p(*q) for q in pts], fill=close)
        self.line(pts, fill, width)

    def done(self):
        return self.img.resize((self.w, self.h), Image.LANCZOS)


def octopus(c, mood):
    """paint.js OctopusPainter at t = 0 (no bob, eyes ahead)."""
    for k, bx in enumerate([-26, -16, -6, 6, 16, 26]):
        out, phase, pts = (-1 if bx < 0 else 1), k * 1.1, []
        for n in range(11):
            s = n / 10
            wave = math.sin(s * math.pi * 1.6 + phase) * 7 * s
            pts.append((bx * (1 + s * 0.6) + out * s * s * 14 + wave, 14 + s * 40))
        col = "#F2554F" if k % 2 == 0 else "#E2443F"
        c.line(pts, col, 10)
        c.dot(bx * 1.15 + out * 1.5, 30, 1.8, "#FFC9BF")
        c.dot(bx * 1.3 + out * 4, 40, 1.5, "#FFC9BF")
    c.ellipse(0, -7, 33, 31, fill="#F2554F", outline="#C7332F", width=3)
    c.ellipse(-8, -16, 20, 17, fill="#F9736C")                      # the lighter side of the head
    c.ellipse(-12, -24, 10, 5, fill="#FFB7B0")                      # shine
    for x, y, r in ((18, -24, 4.5), (25, -12, 2.8), (-24, -2, 3)):
        c.dot(x, y, r, "#F78A84")
    c.dot(-22, 6, 6, "#FFAB9C")
    c.dot(22, 6, 6, "#FFAB9C")
    for ex in (-12, 12):
        if mood == "DANCE":
            c.quad((ex - 7, -5), (ex, -14), (ex + 7, -5), "#2B1A12", 3)
        else:
            c.ellipse(ex, -7, 10, 10, fill="#FFFFFF", outline="#C7332F", width=1.5)
            c.dot(ex + 1.5, -6, 5.5, "#2B1A12")
            c.dot(ex + 3.5, -8.5, 2, "#FFFFFF")
    if mood == "SAD":
        c.quad((-7, 14), (0, 7), (7, 14), "#7A1C19", 3)
        c.dot(-17, 5, 2.5, "#7FD3F2")
    elif mood == "GLAD":
        c.quad((-9, 7), (0, 22), (9, 7), "#7A1C19", 3, close="#B8433A")
        c.line([(-9, 7), (9, 7)], "#7A1C19", 3)
        c.dot(0, 13, 3.2, "#FF8C8C")
    else:
        c.quad((-8, 8), (0, 17), (8, 8), "#7A1C19", 3)


def ink(c, font):
    for bx, by, r in ((0, 2, 27), (-21, 9, 17), (21, 10, 18), (-11, -15, 16), (14, -13, 15)):
        c.dot(bx, by, r, "#3A2D5C")
    for x, y, r in ((-15, -14, 6), (19, 7, 7), (-23, 12, 5)):
        c.dot(x, y, r, "#5B4B88")
    f = ImageFont.truetype(font, int(36 * c.k))
    f.set_variation_by_name("ExtraBold")
    c.d.text(c.p(0, 2), "?", font=f, fill="#FFFFFF", anchor="mm")


def star(c, fill, edge):
    pts = []
    for i in range(10):
        r = 1.0 if i % 2 == 0 else 0.45
        a = -math.pi / 2 + i * math.pi / 5
        pts.append(c.p(r * math.cos(a) * 46, r * math.sin(a) * 46))
    c.d.polygon(pts, fill=fill, outline=edge, width=int(5 * c.k))


def text(s, size, fill, weight="Bold", font=FONT, stroke=0, stroke_fill=None, pad=1):
    f = ImageFont.truetype(font, size * SS)
    if font == FONT:
        f.set_variation_by_name(weight)
    box = f.getbbox(s, stroke_width=stroke * SS)
    w, h = box[2] - box[0] + 2 * pad * SS, box[3] - box[1] + 2 * pad * SS
    w, h = -(-w // SS) * SS, -(-h // SS) * SS
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((pad * SS - box[0], pad * SS - box[1]), s, font=f, fill=fill,
                             stroke_width=stroke * SS, stroke_fill=stroke_fill)
    return img.resize((w // SS, h // SS), Image.LANCZOS)


def plate(w, h, fill, edge=None, radius=None, content=None, dy=0):
    """A rounded button or bubble with something centred on it."""
    c = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(c)
    r = (h // 2 if radius is None else radius) * SS
    d.rounded_rectangle([0, 0, w * SS - 1, h * SS - 1], radius=r, fill=fill, outline=edge, width=2 * SS if edge else 0)
    img = c.resize((w, h), Image.LANCZOS)
    if content is not None:
        img.alpha_composite(content, ((w - content.width) // 2, (h - content.height) // 2 + dy))
    return img


def arrow(up, colour, size=26):
    c = Canvas(size, size, size / 100)
    pts = [(0, -34), (34, 14), (12, 14), (12, 36), (-12, 36), (-12, 14), (-34, 14)]
    if not up:
        pts = [(x, -y) for x, y in pts]
    c.d.polygon([c.p(*q) for q in pts], fill=colour)
    return c.done()


def speaker():
    c = Canvas(18, 18, 0.18)
    c.d.polygon([c.p(-40, -14), c.p(-18, -14), c.p(8, -36), c.p(8, 36), c.p(-18, 14), c.p(-40, 14)], fill="#4A2C12")
    c.d.arc([c.p(-2, -26), c.p(34, 26)], -55, 55, fill="#4A2C12", width=int(9 * c.k))
    return c.done()


def note_sign():
    c = Canvas(20, 22, 0.2)
    c.d.rectangle([c.p(8, -44), c.p(16, 22)], fill="#4A2C12")
    c.d.polygon([c.p(8, -44), c.p(40, -30), c.p(40, -10), c.p(8, -24)], fill="#4A2C12")
    c.ellipse(-4, 24, 20, 15, fill="#4A2C12")
    return c.done()


def build_sprites():
    sp = []                                    # (name, RGBA image)

    def add(name, img):
        sp.append((name, img))

    for mood in ("CALM", "GLAD", "SAD", "DANCE"):
        c = Canvas(46, 44, 0.4, cy=18)         # the unit box of 110 x 100, head above
        octopus(c, mood)
        add("OCTO_" + mood, c.done())
    c = Canvas(48, 46, 0.42, cy=24)
    ink(c, FONT)
    add("INK", c.done())
    for name, fill, edge in (("STAR_ON", "#FFD93D", "#E0A800"), ("STAR_OFF", "#D8D2C4", "#B9B2A2")):
        c = Canvas(18, 18, 0.18, cy=9.6)
        star(c, fill, edge)
        add(name, c.done())
    for i, r in enumerate(ROMAN):
        col = {0: "#E0B000", 3: "#FF6FB5", 4: "#2F8BF0"}.get(i, "#4A2C12")
        add("ROMAN_%d" % (i + 1), text(r, 13, col, font=SERIF))
    names = STEPS + ["Fa#", "Do#", "?"]
    for i, n in enumerate(names):
        tag = ["N%d" % k for k in range(7)] + ["N3S", "N0S", "QUESTION"]
        add("NAME_" + tag[i], text(n, 24, "#4A2C12", "ExtraBold"))
    add("ARROW_UP", arrow(True, "#4A2C12"))
    add("ARROW_DOWN", arrow(False, "#4A2C12"))
    c = Canvas(30, 28, 0.27, cy=13)
    octopus(c, "CALM")
    add("HERE", c.done())
    add("SPEAKER", speaker())
    c = Canvas(12, 14, 0.14)                   # the marker beside a rung: a triangle pointing left
    c.d.polygon([c.p(-36, 0), c.p(36, -44), c.p(36, 44)], fill="#FF6A00")
    add("MARKER", c.done())
    # home screen
    add("TITLE", text("Il polipo rosso", 24, "#FFFFFF", "ExtraBold", stroke=2, stroke_fill="#1F7FB5", pad=3))
    c = Canvas(120, 104, 1.0, cy=42)
    octopus(c, "CALM")
    add("OCTO_BIG", c.done())
    for i in range(7):
        add("LEVEL_%d" % (i + 1), plate(28, 28, "#FFF3E6", "#E7B9A2", content=text(str(i + 1), 15, "#4A2C12", "ExtraBold"), dy=-1))
    add("LEVEL_RING", plate(34, 34, (0, 0, 0, 0), "#FF6A00"))
    c = Canvas(48, 48, 0.48)
    c.ellipse(0, 0, 48, 48, fill="#FFD93D", outline="#FFFFFF", width=4)
    c.d.polygon([c.p(-12, -22), c.p(24, 0), c.p(-12, 22)], fill="#4A2C12")
    add("PLAY", c.done())
    for n in ("Do", "Re"):
        add("CHIP_%s_ON" % n.upper(), plate(40, 24, "#4A2C12", content=text(n, 15, "#FFFFFF", "Bold"), dy=-1))
        add("CHIP_%s_OFF" % n.upper(), plate(40, 24, "#F3E7D0", content=text(n, 15, "#4A2C12", "Bold"), dy=-1))
    song = Image.new("RGBA", (110, 26), (0, 0, 0, 0))
    song.alpha_composite(note_sign(), (0, 2))
    song.alpha_composite(text("La canzone", 15, "#4A2C12", "Bold"), (22, 1))
    add("SONG", plate(124, 28, "#F3E7D0", content=song, dy=0))
    return sp


# ---------------------------------------------------------------- palette and conversion
def build_palette(sprites):
    with open(DEFAULT_PALETTE, "rb") as f:
        pal = list(struct.unpack("<256I", f.read(1024)))
    colours = [rgb(h) for _, h in NAMED]
    strip = Image.new("RGB", (sum(i.width * i.height for _, i in sprites), 1))
    px, x = strip.load(), 0
    for _, img in sprites:
        for r, g, b, a in img.get_flattened_data():
            if a >= 128:
                px[x, 0] = (r, g, b)
                x += 1
    q = strip.crop((0, 0, x, 1)).quantize(SPRITE_COLOURS, method=Image.MEDIANCUT, dither=Image.NONE)
    qp = q.getpalette()[:SPRITE_COLOURS * 3]
    colours += [tuple(qp[i:i + 3]) for i in range(0, len(qp), 3)]
    for i, (r, g, b) in enumerate(colours):
        pal[NAMED_BASE + i] = 31 << 16 | (r >> 3) << 11 | (g >> 2) << 5 | (b >> 3)
    return pal, colours


def to_indices(img, colours):
    cache, out = {}, bytearray()
    for r, g, b, a in img.get_flattened_data():
        if a < 128:
            out.append(CLEAR)
            continue
        key = (r, g, b)
        if key not in cache:
            cache[key] = NAMED_BASE + min(range(len(colours)),
                                          key=lambda i: sum((p - q) ** 2 for p, q in zip(colours[i], key)))
        out.append(cache[key])
    return bytes(out)


def from_indices(w, h, data, pal):
    img = Image.new("RGBA", (w, h))
    px = []
    for v in data:
        e = pal[v]
        c = e & 0xFFFF
        px.append((0, 0, 0, 0) if v == CLEAR else ((c >> 11) << 3, ((c >> 5) & 63) << 2, (c & 31) << 3, 255))
    img.putdata(px)
    return img


# ---------------------------------------------------------------- sound
def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", *args], check=True)


def piano(midi):
    tmp = os.path.join(OUT, "_note.pcm")
    ffmpeg("-i", os.path.join(SRC, "web", "assets", "piano", "m%d.mp3" % midi), "-ac", "1", "-ar", "16000", "-t", "0.8",
           "-af", "afade=t=in:st=0:d=0.004,afade=t=out:st=0.55:d=0.25", "-f", "s16le", tmp)
    with open(tmp, "rb") as f:
        pcm = f.read()
    os.remove(tmp)
    pcm = pcm[:len(pcm) & ~3]
    return pcm + b"\0" * (25600 - len(pcm)) if len(pcm) < 25600 else pcm[:25600]


MP3 = ["-ac", "1", "-ar", "44100", "-c:a", "libmp3lame", "-b:a", "64k", "-write_xing", "0", "-id3v2_version", "0",
       "-map_metadata", "-1"]


def recording():
    src = open(os.path.join(SRC, "web", "src", "domain", "recording.js")).read()
    notes = [(k, float(v)) for k, v in re.findall(r'\["([A-Z_:0-9]+)",\s*([0-9.]+)\]', src)]
    end = float(re.search(r"end:\s*([0-9.]+)", src).group(1))
    return notes, end


def song_events(scale, parts, notes, end):
    """As recording.js cut(): the stretch of the recording and when each note begins in it."""
    keys = [k for k, _ in notes]
    times = dict(notes)
    refs, rungs = [], []
    for p in parts:
        v = PARTS[p]
        for i in range(0, len(v), 2):
            refs.append("%s:%s:%d" % (scale, p, i // 2))
            r = rung_of(v[i])
            rungs.append((r if v[i] >= 0 else -1, r if p in NAMED_PARTS else -1))
    first = keys.index(refs[0])
    assert keys[first:first + len(refs)] == refs, "the song is not one stretch of the recording"
    start = max(0.0, times[refs[0]] - 0.12)
    stop = times[keys[first + len(refs)]] if first + len(refs) < len(keys) else end
    ev = [(int(round((times[r] - start) * 100)), perch, named) for r, (perch, named) in zip(refs, rungs)]
    return start, stop, ev


def main():
    os.makedirs(OUT, exist_ok=True)
    sprites = build_sprites()
    pal, colours = build_palette(sprites)
    ids = [n for n, _ in sprites]

    # pictures
    blob = bytearray()
    table = []
    for name, img in sprites:
        table.append((img.width, img.height, len(blob)))
        blob += to_indices(img, colours)
    # notes
    notes_pcm = [piano(m) for m in MIDIS]
    # song: cut files and follow tables
    rec, end = recording()
    songs = []
    for scale in ("DO", "RE"):
        for n, parts in enumerate(SONG_FILES):
            start, stop, ev = song_events(scale, parts, rec, end)
            ffmpeg("-ss", "%.3f" % start, "-to", "%.3f" % stop, "-i", os.path.join(SRC, "web", "assets", "canzone", "polipo.mp3"),
                   "-af", "apad=pad_dur=0.5", *MP3, os.path.join(OUT, "S%s%d.MP3" % (scale[0], n)))
            songs.append(ev)
    for i, clip in enumerate(VOICE):
        ffmpeg("-i", os.path.join(SRC, "web", "assets", "voce", clip + ".mp3"), "-af", "apad=pad_dur=0.6", *MP3,
               os.path.join(OUT, "V%02d.MP3" % i))

    head = 0x28
    pal_off = head
    spr_off = pal_off + 1024
    data_off = spr_off + 8 * len(table)
    note_off = data_off + len(blob) + (-len(blob) % 4)
    pcm_off = note_off + 8 * len(notes_pcm)
    song_off = pcm_off + sum(map(len, notes_pcm))
    ev_off = song_off + 8 * len(songs)
    out = bytearray(struct.pack("<4sI", b"POLI", 1))
    out += struct.pack("<8I", pal_off, len(table), spr_off, len(notes_pcm), note_off, len(songs), song_off, 0)
    out += struct.pack("<256I", *pal)
    for w, h, off in table:
        out += struct.pack("<HHI", w, h, data_off + off)
    out += blob + b"\0" * (-len(blob) % 4)
    at = pcm_off
    for pcm in notes_pcm:
        out += struct.pack("<II", at, len(pcm))
        at += len(pcm)
    for pcm in notes_pcm:
        out += pcm
    at = ev_off
    for ev in songs:
        out += struct.pack("<II", at, len(ev))
        at += 4 * len(ev)
    for ev in songs:
        for t, perch, named in ev:
            out += struct.pack("<Hbb", min(t, 65535), perch, named)
    struct.pack_into("<I", out, 0x24, len(out))
    with open(os.path.join(OUT, "POLIPO.DAT"), "wb") as f:
        f.write(out)

    # ids for the C code
    os.makedirs(os.path.join(ROOT, "game"), exist_ok=True)
    with open(os.path.join(ROOT, "game", "assets.h"), "w") as f:
        f.write("/* Generated by tools/mkassets.py: do not edit. */\n#ifndef ASSETS_H\n#define ASSETS_H\n\n")
        f.write("enum {\n" + "".join("    C_%s = %d,\n" % (n, NAMED_BASE + i) for i, (n, _) in enumerate(NAMED)) + "};\n\n")
        f.write("enum {\n" + "".join("    SPR_%s,\n" % n for n in ids) + "    SPR_COUNT\n};\n\n")
        f.write("enum {\n" + "".join("    CLIP_%s,\n" % c.upper() for c in VOICE) + "    CLIP_COUNT\n};\n\n")
        f.write("#define NOTE_COUNT %d\n#define NOTE_FIRST_MIDI %d\n" % (len(MIDIS), MIDIS[0]))
        f.write("/* index into the notes for a MIDI pitch 60..74 (-1: not on the ladders) */\n")
        f.write("#define NOTE_OF_MIDI { %s }\n" % ", ".join(str(MIDIS.index(m)) if m in MIDIS else "-1" for m in range(60, 75)))
        f.write("#define SONG_FILES_PER_SCALE %d   /* S<D|R><n>.MP3: verse 1, verse 2, intervals, cadence, whole */\n\n#endif\n"
                % len(SONG_FILES))

    # previews: every sprite on sea and on card, and a mock of the game screen
    back = {n: rgb(h) for n, h in NAMED}
    sheet = Image.new("RGBA", (640, 420), back["SEA"] + (255,))
    ImageDraw.Draw(sheet).rectangle([0, 210, 639, 419], fill=back["CARD"])
    x = y = 4
    row = 0
    for (name, _), (w, h, off) in zip(sprites, table):
        img = from_indices(w, h, blob[off:off + w * h], pal)
        if x + w > 636:
            x, y, row = 4, y + row + 4, 0
        sheet.alpha_composite(img, (x, y))
        sheet.alpha_composite(img, (x, y + 210))
        x, row = x + w + 6, max(row, h)
    sheet.resize((1280, 840), Image.NEAREST).save(os.path.join(ROOT, "build", "preview-polipo-sprites.png"))

    size = sum(os.path.getsize(os.path.join(OUT, n)) for n in os.listdir(OUT))
    print("POLIPO.DAT %d bytes: %d sprites (%d bytes), %d notes, %d song tables" % (len(out), len(table), len(blob), len(notes_pcm), len(songs)))
    print("folder build/POLIPO: %d files, %d bytes" % (len(os.listdir(OUT)), size))
    small = [n for n in os.listdir(OUT) if n.endswith(".MP3") and os.path.getsize(os.path.join(OUT, n)) <= 4096]
    print("MP3 files of 4096 bytes or less (would not play):", small or "none")


if __name__ == "__main__":
    main()
