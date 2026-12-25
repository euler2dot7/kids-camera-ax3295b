#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the camera game on the PC: plays every level once and saves its screens as PNG.

    python3 -I game/host/render.py [CARD_FOLDER] [OUTPUT_FOLDER]

CARD_FOLDER holds POLIPO/ as made by tools/mkassets.py (default: build/).
OUTPUT_FOLDER gets game-*.png at twice the camera's size (default: docs/img/).
Needs gcc with 32-bit support (gcc-multilib / lib32-glibc) and Pillow. No camera, no or1k compiler.
"""
import os
import subprocess
import sys
import tempfile
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
CFLAGS = ["-m32", "-no-pie", "-fno-pic", "-O1", "-g", "-Wall", "-Wextra", "-Wno-unused-function"]


def main():
    card = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "build")
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "docs", "img")
    os.makedirs(out, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        exe = os.path.join(tmp, "host")
        subprocess.run(["gcc", *CFLAGS, "-I", os.path.join(ROOT, "player"), "-I", os.path.join(ROOT, "game"),
                        "-o", exe, os.path.join(HERE, "host.c")], check=True)
        subprocess.run([exe, card, tmp], check=True, timeout=60)
        for name in sorted(n for n in os.listdir(tmp) if n.endswith(".ppm")):
            with Image.open(os.path.join(tmp, name)) as im:
                im.resize((640, 480), Image.NEAREST).save(os.path.join(out, "game-" + name[:-4] + ".png"), optimize=True)


if __name__ == "__main__":
    main()
