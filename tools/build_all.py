#!/usr/bin/env python3
"""Rebuild everything that goes into the camera or onto its card, then check it against the camera's flash image.

    python3 -I tools/build_all.py [--assets]

Steps:
    tools/mkpicture.py                         pictures for the flash: build/res-*.bin
    player/build.py -DFEATURE_BOOKMARK_FILE    the audiobook player: build/player-*.bin
    game/build.py                              the game: build/polipo-*.bin
    tools/mkassets.py   (only with --assets)   the game's card folder: build/POLIPO/  (needs ffmpeg and ~/work/polipo-rosso)
    tools/axstate.py verify                    are these the bytes in the newest flash image?

Nothing here talks to the camera. Needs Pillow and the compiler in toolchain/ (docs/howto.md).
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(*args):
    print("\n== " + " ".join(args), flush=True)
    subprocess.run([sys.executable, "-I", *args], cwd=ROOT, check=True)


def main():
    run("tools/mkpicture.py")
    run("player/build.py", "-DFEATURE_BOOKMARK_FILE")
    run("game/build.py")
    if "--assets" in sys.argv:
        run("tools/mkassets.py")
    run("tools/axstate.py", "verify")


if __name__ == "__main__":
    main()
