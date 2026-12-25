#!/usr/bin/env python3
"""Compile the game «Il polipo rosso» and prepare the pieces for tools/axload.py.

    python3 -I game/build.py

Needs the or1kle-elf compiler in ../toolchain (docs/audiobook-player.md, stage 1).
Writes to ../build/:
    polipo.elf            for inspection
    polipo-code.bin       the functions marked NEAR, loaded at 0x02018e00
    polipo-far.bin        the rest of the code and the constants, loaded at 0x0201ca40
    polipo-task.bin       the three task handlers, for 0x0207ef08 (task 5, the music tile)
    polipo-window.bin     the window descriptor, for 0x0207ef14
"""
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "toolchain", "bin")
OUT = os.path.join(ROOT, "build")
CODE, CODE_SIZE = 0x02018E00, 0x1000     # flash sector 0x1b000
FAR, FAR_SIZE = 0x0201CA40, 0x23C0      # flash 0x1ec40..0x20fff
TASK_HANDLERS, WINDOW_DESC = 0x0207EF08, 0x0207EF14
CFLAGS = ["-Os", "-fno-pic", "-mhard-div", "-mhard-mul", "-msfimm", "-mshftimm", "-ffreestanding",
          "-fno-builtin", "-fno-tree-loop-distribute-patterns", "-fno-asynchronous-unwind-tables",
          "-ffunction-sections", "-fdata-sections", "-Wall", "-Wextra", "-Werror"]


def run(*cmd):
    subprocess.run(cmd, check=True)


def main():
    defines = [a for a in sys.argv[1:] if a.startswith("-D")]
    os.makedirs(OUT, exist_ok=True)
    elf = os.path.join(OUT, "polipo.elf")
    code_bin = os.path.join(OUT, "polipo-code.bin")
    obj = os.path.join(OUT, "polipo.o")
    run(os.path.join(BIN, "or1kle-elf-gcc"), *CFLAGS, *defines, "-I", HERE, "-I", os.path.join(ROOT, "player"), "-c",
        "-o", obj, os.path.join(HERE, "polipo.c"))
    # gcc looks for a linker named "ld"; ours is installed as or1kle-elf-ld, so link directly
    run(os.path.join(BIN, "or1kle-elf-ld"), "-L", os.path.join(ROOT, "fw"), "-T", os.path.join(HERE, "game.ld"), "--gc-sections",
        "-Map=" + os.path.join(OUT, "polipo.map"), "-o", elf, obj)
    run(os.path.join(BIN, "or1kle-elf-objcopy"), "-O", "binary", "-j", ".text", elf, code_bin)
    far_bin = os.path.join(OUT, "polipo-far.bin")
    run(os.path.join(BIN, "or1kle-elf-objcopy"), "-O", "binary", "-j", ".far", elf, far_bin)
    far_size = os.path.getsize(far_bin)
    if far_size > FAR_SIZE:
        raise SystemExit("far part too big: %d bytes, room for %d" % (far_size, FAR_SIZE))
    with open(code_bin, "rb") as f:
        code = f.read()
    magic, t_open, t_close, t_idle, msg_table, layout, go_menu = struct.unpack_from("<7I", code, 0)
    if magic != 0x4C4F5021:
        raise SystemExit("head not at the start of the image")
    for a in (t_open, t_close, t_idle, msg_table, layout, go_menu):
        if not (CODE <= a < CODE + len(code) or FAR <= a < FAR + far_size):
            raise SystemExit("head entry %#x is outside the image" % a)
    if len(code) > CODE_SIZE:
        raise SystemExit("too big: %d bytes, room for %d" % (len(code), CODE_SIZE))
    with open(os.path.join(OUT, "polipo-task.bin"), "wb") as f:
        f.write(struct.pack("<3I", t_open, t_close, t_idle))
    with open(os.path.join(OUT, "polipo-window.bin"), "wb") as f:
        f.write(struct.pack("<4I", msg_table, layout, 0, 0))
    size = subprocess.run([os.path.join(BIN, "or1kle-elf-size"), elf], capture_output=True, text=True).stdout
    print(size.strip())
    print("near part: %d of %d bytes; main part: %d of %d bytes" % (len(code), CODE_SIZE, far_size, FAR_SIZE))
    print("\nTo try it in RAM (camera on, connected by USB, card unmounted):")
    print("  sudo python3 -I tools/axload.py /dev/sdX --data %#x --data %#x --call %#x \\" % (TASK_HANDLERS, WINDOW_DESC, go_menu))
    print("     %#010x:build/polipo-code.bin %#010x:build/polipo-far.bin %#010x:build/polipo-task.bin %#010x:build/polipo-window.bin"
          % (CODE, FAR, TASK_HANDLERS, WINDOW_DESC))


if __name__ == "__main__":
    main()
