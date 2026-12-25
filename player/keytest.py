#!/usr/bin/env python3
"""Stage 0 of the audiobook player: a key-test screen behind the Game icon.

    python3 -I player/keytest.py          # writes build/keytest-*.bin and prints the listing

It proves the whole chain without flashing: our code in the games' space, our
task behind the Game icon, a window with text labels, and the key messages.
The screen shows the id of the last key message for each event kind:

    pressed  1E        (event 0)
    held     1E        (event 1, repeats while held)
    released 1E        (event 2)

The back key (message 26) returns to the main menu.

Load it into RAM with tools/axload.py (see the end of the output). Nothing is
written to flash; switching the camera off removes it.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tools", "third_party", "charmera-sboy"))
from or1kasm import Asm, selftest  # noqa: E402
from or1k_inspect import decode  # noqa: E402

# Firmware 20260914 V4.2 (docs/internals-*.md)
CODE = 0x0201831C            # start of the games' code, free for us (10,880 bytes up to 0x0201ad9c)
CODE_LIMIT = 0x0201AD9C
TASK_HANDLERS = 0x0207F7EC   # Game menu task entry: open, close, idle
WINDOW_DESC = 0x0207F7F8     # {message table, layout, hwin, flag}
BSS = 0x020851F8             # games' variables, free for us
FW_SRC_STOP = 0x02030F6C     # first two calls of every stock task open (meaning unknown)
FW_MODE = 0x02003EB4
OSD_LAYER_INIT = 0x02003AF8
WINDOW_OPEN = 0x02013B74
WIN_CHILD = 0x02022444
WIDGET_SET_RES = 0x02026D00
TASK_SWITCH = 0x02006D58
STRCPY = 0x0206B1C8
W_FRAME, W_TEXT, W_RECT = 0x020226B8, 0x020257C0, 0x02025480
KEYS = (0x1E, 0x1F, 0x27, 0x24, 0x23, 0x2C)
NONE = 0x7FFFFFFF


def frame():
    return [W_FRAME, 0x0000FFFF, 0x01400000, 0x000800F0, 0x000000F9, NONE, 0, NONE,
            0x0000FF00, 0, 0xF9FF0000, 0x0000FFFF]


def rect(wid, x, y, w, h, colour):
    return [W_RECT, wid | x << 16, y | w << 16, h, 0xFF, NONE, 0, NONE,
            colour << 8, 0, 0xFF000000 | colour << 16, 0x0000FFFF]


def text(wid, x, y, w, h, string, font=2, colour=0xFB, bg=0xFF):
    # bg 0xFA is what the stock player's time labels carry in this byte (+0x2d)
    return [W_TEXT, wid | x << 16, y | w << 16, h, 0xFF, NONE, 0, string,
            colour << 8 | font, 0, 0xFF000000 | colour << 16 | font, bg << 8 | 0xFF]


def build():
    a = Asm(CODE)

    # ---- task open(arg): same sequence as the stock Audio Player, then our window ----
    a.label("task_open")
    a.sw(-4, 1, 9); a.sw(-8, 1, 1); a.addi(1, 1, -8)
    for i, name in enumerate(("s_pressed", "s_held", "s_released")):
        a.li(3, BSS + 16 * i); a.li(4, name); a.jal(STRCPY)
    a.addi(3, 0, 0); a.jal(FW_SRC_STOP)
    a.addi(3, 0, 7); a.jal(FW_MODE)
    a.addi(3, 0, 1); a.jal(OSD_LAYER_INIT)
    a.li(3, WINDOW_DESC); a.addi(4, 0, 0); a.jal(WINDOW_OPEN)
    a.addi(1, 1, 8); a.lwz(9, -4, 1); a.jr(9)

    # ---- empty handlers ----
    a.label("ret0")
    a.addi(11, 0, 0); a.jr(9)

    # ---- one entry per key message: remember the id, share the rest ----
    for k in KEYS:
        a.label("key_%02x" % k)
        a.addi(6, 0, k); a.j("key_common")

    # ---- key_common(hwin r3, argc r4, argv r5, id r6) ----
    a.label("key_common")
    a.sw(-4, 1, 9); a.sw(-8, 1, 2); a.sw(-12, 1, 14); a.addi(1, 1, -12)
    a.sfnei(4, 1); a.bf("key_done")              # argc must be 1
    a.lwz(14, 0, 5)                              # r14 = event (0 pressed, 1 held, 2 released)
    a.sfgtui(14, 2); a.bf("key_done")
    a.slli(2, 14, 4); a.li(7, BSS); a.add(2, 2, 7)   # r2 = text buffer of this event
    a.li(7, "hexdigits")
    a.srli(8, 6, 4); a.add(8, 8, 7); a.lbz(8, 0, 8); a.sb(9, 2, 8)
    a.andi(8, 6, 15); a.add(8, 8, 7); a.lbz(8, 0, 8); a.sb(10, 2, 8)
    a.addi(4, 14, 2); a.jal(WIN_CHILD)           # widget id = 2 + event; r3 is still hwin
    a.ori(3, 11, 0); a.ori(4, 2, 0); a.jal(WIDGET_SET_RES)
    a.label("key_done")
    a.addi(1, 1, 12); a.lwz(9, -4, 1); a.lwz(2, -8, 1); a.lwz(14, -12, 1)
    a.addi(11, 0, 0); a.jr(9)

    # ---- back key: main menu ----
    a.label("key_back")
    a.addi(3, 0, 6); a.addi(4, 0, 0); a.j(TASK_SWITCH)

    # ---- constant data ----
    a.label("hexdigits"); a.asciz("0123456789ABCDEF")
    a.label("s_title"); a.asciz("KEY TEST")
    a.label("s_hint"); a.asciz("BACK key exits")
    a.label("s_pressed"); a.asciz("pressed  --")
    a.label("s_held"); a.asciz("held     --")
    a.label("s_released"); a.asciz("released --")

    a.label("msg_table")
    a.word(0x10, "ret0", 0x11, "ret0")
    for k in KEYS:
        a.word(k, "key_%02x" % k)
    a.word(0x26, "key_back", 0x2F, 0)

    a.label("layout")
    a.word(*frame())
    a.word(*rect(0, 0, 0, 320, 240, 0xFA))                 # black background
    a.word(*text(1, 0, 8, 320, 28, "s_title"))
    a.word(*text(2, 0, 60, 320, 28, BSS, bg=0xFA))
    a.word(*text(3, 0, 100, 320, 28, BSS + 16, bg=0xFA))
    a.word(*text(4, 0, 140, 320, 28, BSS + 32, bg=0xFA))
    a.word(*text(5, 0, 200, 320, 28, "s_hint"))
    a.word(*([0] * 12))                                    # end of layout
    return a


def main():
    selftest()
    a = build()
    code = a.assemble()
    if CODE + len(code) > CODE_LIMIT:
        raise SystemExit("too big")
    L = a.labels
    handlers = struct.pack("<3I", L["task_open"], L["ret0"], L["ret0"])
    desc = struct.pack("<4I", L["msg_table"], L["layout"], 0, 0)
    out = os.path.join(ROOT, "build")
    os.makedirs(out, exist_ok=True)
    files = [(CODE, "keytest-code.bin", code), (TASK_HANDLERS, "keytest-task.bin", handlers),
             (WINDOW_DESC, "keytest-window.bin", desc)]
    for _, name, blob in files:
        with open(os.path.join(out, name), "wb") as f:
            f.write(blob)
    by_addr = {v: k for k, v in L.items()}
    for i in range(0, L["hexdigits"] - CODE, 4):
        pc = CODE + i
        if pc in by_addr:
            print("%s:" % by_addr[pc])
        w = struct.unpack_from("<I", code, i)[0]
        print("  %08x: %08x  %s" % (pc, w, decode(w, pc)))
    print("code + data: %d bytes at %#x; msg_table %#x, layout %#x" % (len(code), CODE, L["msg_table"], L["layout"]))
    print("\nTo try it (camera on, at the main menu, connected by USB, card unmounted):")
    print("  sudo python3 -I tools/axload.py /dev/sdX --data %#x \\" % WINDOW_DESC)
    print("     " + " ".join("%#010x:build/%s" % (addr, name) for addr, name, _ in files))
    print("then unplug the cable and choose Game in the main menu.")


if __name__ == "__main__":
    main()
