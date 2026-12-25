#!/usr/bin/env python3
"""Compile the audiobook player and prepare the pieces for tools/axload.py.

    python3 -I player/build.py [-DFEATURE_BOOKMARK_FILE]

Needs the or1kle-elf compiler in ../toolchain (docs/audiobook-player.md, stage 1).
Writes to ../build/:
    player.elf            for inspection
    player-code.bin       code and constants, loaded at 0x0201ae20
    player-task.bin       the three task handlers, for 0x0207f7ec
    player-window.bin     the window descriptor, for 0x0207f7f8
"""
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "toolchain", "bin")
OUT = os.path.join(ROOT, "build")
CODE, CODE_SIZE = 0x0201AE20, 19824
TASK_HANDLERS, WINDOW_DESC = 0x0207F7EC, 0x0207F7F8
CFLAGS = ["-Os", "-fno-pic", "-mhard-div", "-mhard-mul", "-msfimm", "-mshftimm", "-ffreestanding",
          "-fno-builtin", "-fno-tree-loop-distribute-patterns", "-fno-asynchronous-unwind-tables",
          "-ffunction-sections", "-fdata-sections", "-Wall", "-Wextra", "-Werror"]


def run(*cmd):
    subprocess.run(cmd, check=True)


def main():
    defines = [a for a in sys.argv[1:] if a.startswith("-D")]
    os.makedirs(OUT, exist_ok=True)
    elf = os.path.join(OUT, "player.elf")
    code_bin = os.path.join(OUT, "player-code.bin")
    obj = os.path.join(OUT, "player.o")
    run(os.path.join(BIN, "or1kle-elf-gcc"), *CFLAGS, *defines, "-I", HERE, "-c",
        "-o", obj, os.path.join(HERE, "player.c"))
    # gcc looks for a linker named "ld"; ours is installed as or1kle-elf-ld, so link directly
    run(os.path.join(BIN, "or1kle-elf-ld"), "-L", os.path.join(ROOT, "fw"), "-T", os.path.join(HERE, "fw.ld"), "--gc-sections",
        "-Map=" + os.path.join(OUT, "player.map"), "-o", elf, obj)
    run(os.path.join(BIN, "or1kle-elf-objcopy"), "-O", "binary", "-j", ".text", elf, code_bin)
    with open(code_bin, "rb") as f:
        code = f.read()
    magic, t_open, t_close, t_idle, msg_table, layout, go_menu = struct.unpack_from("<7I", code, 0)
    if magic != 0x4B424121:
        raise SystemExit("head not at the start of the image")
    for a in (t_open, t_close, t_idle, msg_table, layout, go_menu):
        if not CODE <= a < CODE + len(code):
            raise SystemExit("head entry %#x is outside the image" % a)
    if len(code) > CODE_SIZE:
        raise SystemExit("too big: %d bytes, room for %d" % (len(code), CODE_SIZE))
    with open(os.path.join(OUT, "player-task.bin"), "wb") as f:
        f.write(struct.pack("<3I", t_open, t_close, t_idle))
    with open(os.path.join(OUT, "player-window.bin"), "wb") as f:
        f.write(struct.pack("<4I", msg_table, layout, 0, 0))
    size = subprocess.run([os.path.join(BIN, "or1kle-elf-size"), elf], capture_output=True, text=True).stdout
    print(size.strip())
    print("code + constants: %d of %d bytes; options: %s" % (len(code), CODE_SIZE, " ".join(defines) or "none"))
    print("\nTo try it in RAM (camera on, connected by USB, card unmounted):")
    print("  sudo python3 -I tools/axload.py /dev/sdX --data %#x --call %#x \\" % (WINDOW_DESC, go_menu))
    print("     %#010x:build/player-code.bin %#010x:build/player-task.bin %#010x:build/player-window.bin"
          % (CODE, TASK_HANDLERS, WINDOW_DESC))
    f = lambda ram: ram - 0x02000000 + 0x2200           # flash offset of a RAM address in the program image
    print("\nTo make it permanent (writes three flash sectors; read tools/axsector.py first):")
    print("  sudo python3 -I tools/axsector.py /dev/sdX patch \\")
    print("     %#x:build/player-code.bin %#x:build/player-task.bin %#x:build/player-window.bin"
          % (f(CODE), f(TASK_HANDLERS), f(WINDOW_DESC)))


if __name__ == "__main__":
    main()
