"""Tiny OR1K assembler for this camera's CPU: little-endian, no delay slots.

Only the instructions needed for small hand-written test programs. Programs are
written as Python calls on an Asm object; labels are strings and may be used
before they are defined. Real programs should be compiled with the or1kle-elf
C compiler instead (tools/third_party/hx3302b/toolchain).
"""
import struct


class Asm:
    def __init__(self, base):
        self.base = base
        self.words = []        # ints, or (kind, args) fixups
        self.labels = {}

    @property
    def pc(self):
        return self.base + 4 * len(self.words)

    def label(self, name):
        if name in self.labels:
            raise ValueError("duplicate label " + name)
        self.labels[name] = self.pc

    def _val(self, v):
        return self.labels[v] if isinstance(v, str) else v

    # --- data ---
    def word(self, *vals):
        for v in vals:
            self.words.append(("word", v) if isinstance(v, str) else v & 0xFFFFFFFF)

    def asciz(self, text):
        raw = text.encode("ascii") + b"\0"
        raw += b"\0" * (-len(raw) % 4)
        self.words += list(struct.unpack("<%dI" % (len(raw) // 4), raw))

    # --- instructions ---
    def _rri(self, op, d, a, imm):
        if not -0x8000 <= imm <= 0xFFFF:
            raise ValueError("immediate out of range")
        self.words.append(op << 26 | d << 21 | a << 16 | (imm & 0xFFFF))

    def addi(self, d, a, imm): self._rri(0x27, d, a, imm)
    def andi(self, d, a, imm): self._rri(0x29, d, a, imm)
    def ori(self, d, a, imm): self._rri(0x2A, d, a, imm)
    def lwz(self, d, off, a): self._rri(0x21, d, a, off)
    def lbz(self, d, off, a): self._rri(0x23, d, a, off)
    def movhi(self, d, imm): self.words.append(0x06 << 26 | d << 21 | (imm & 0xFFFF))
    def sfeqi(self, a, imm): self._rri(0x2F, 0, a, imm)
    def sfnei(self, a, imm): self._rri(0x2F, 1, a, imm)
    def sfgtui(self, a, imm): self._rri(0x2F, 2, a, imm)
    def slli(self, d, a, n): self.words.append(0x2E << 26 | d << 21 | a << 16 | n)
    def srli(self, d, a, n): self.words.append(0x2E << 26 | d << 21 | a << 16 | 1 << 6 | n)
    def add(self, d, a, b): self.words.append(0x38 << 26 | d << 21 | a << 16 | b << 11)
    def jr(self, b): self.words.append(0x11 << 26 | b << 11)

    def _store(self, op, off, a, b):
        off &= 0xFFFF
        self.words.append(op << 26 | (off >> 11) << 21 | a << 16 | b << 11 | (off & 0x7FF))

    def sw(self, off, a, b): self._store(0x35, off, a, b)
    def sb(self, off, a, b): self._store(0x36, off, a, b)

    def _branch(self, op, target):
        self.words.append(("rel", op, target, self.pc))

    def j(self, target): self._branch(0x00, target)
    def jal(self, target): self._branch(0x01, target)
    def bnf(self, target): self._branch(0x03, target)
    def bf(self, target): self._branch(0x04, target)

    def li(self, d, value):
        """Load a 32-bit constant or label address: movhi + ori."""
        self.words.append(("hi", d, value))
        self.words.append(("lo", d, value))

    # --- output ---
    def assemble(self):
        out = []
        for w in self.words:
            if isinstance(w, tuple):
                if w[0] == "word":
                    w = self._val(w[1])
                elif w[0] == "rel":
                    _, op, target, pc = w
                    delta = self._val(target) - pc
                    if delta % 4 or not -(1 << 27) <= delta < (1 << 27):
                        raise ValueError("branch out of range")
                    w = op << 26 | ((delta >> 2) & 0x3FFFFFF)
                elif w[0] == "hi":
                    w = 0x06 << 26 | w[1] << 21 | (self._val(w[2]) >> 16 & 0xFFFF)
                elif w[0] == "lo":
                    w = 0x2A << 26 | w[1] << 21 | w[1] << 16 | (self._val(w[2]) & 0xFFFF)
            out.append(w & 0xFFFFFFFF)
        return struct.pack("<%dI" % len(out), *out)


def selftest():
    """Encodings checked against words taken from the firmware listing."""
    a = Asm(0x0201C3D0)
    a.sw(-4, 1, 9); a.sw(-8, 1, 1); a.addi(1, 1, -0x18); a.jal(0x02006CF8); a.sfnei(11, 6)
    a.bf(0x0201C418); a.movhi(4, 0x206); a.addi(5, 0, 0x10); a.ori(4, 4, 0xE544); a.ori(3, 1, 0)
    got = struct.unpack("<10I", a.assemble())
    want = (0xD7E14FFC, 0xD7E10FF8, 0x9C21FFE8, 0x07FFAA47, 0xBC2B0006,
            0x1000000D, 0x18800206, 0x9CA00010, 0xA884E544, 0xA8610000)
    assert got == want, [hex(x) for x in got]
    b = Asm(0)
    b.lwz(9, -4, 1); b.jr(9); b.lbz(4, 3, 2); b.add(11, 11, 11); b.srli(6, 6, 31); b.andi(3, 3, 0xFF)
    b.sb(3, 5, 4); b.slli(2, 11, 2); b.sfeqi(14, 1); b.sfgtui(3, 7); b.li(3, 0x0207F7F8)
    got = struct.unpack("<12I", b.assemble())
    want = (0x8521FFFC, 0x44004800, 0x8C820003, 0xE16B5800, 0xB8C6005F, 0xA46300FF,
            0xD8052003, 0xB84B0002, 0xBC0E0001, 0xBC430007, 0x18600207, 0xA863F7F8)
    assert got == want, [hex(x) for x in got]


if __name__ == "__main__":
    selftest()
    print("or1kasm selftest ok")
