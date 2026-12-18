# SPDX-License-Identifier: Apache-2.0
"""mkhop.py: Hop's three stages (src/watch/hop.h), drawn here as text and written as src/watch/hop_levels.h.

    python3 -I src/assets/mkhop.py            (writes src/watch/hop_levels.h; --show prints the stages)

A stage is built from pieces: ground(from, to, height) in columns and tiles above the bottom, blocks(col, height, n), coins(col, height, n), walker(col),
pit widths come from the gaps. The checks below keep every gap and step within one held jump (5 tiles up, about 4 across): a pit of 3 only going down or level,
of 2 going up at most 2, a step up of 3 at most. test_hop.c plays every stage through."""
import os, sys
ROWS = 18
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, "..", "watch", "hop_levels.h")


class Stage:
    def __init__(self, name, width):
        self.name, self.w = name, width; self.t = [[0] * ROWS for _ in range(width)]; self.coins = []; self.walkers = []; self.goal = width - 4
    def ground(self, a, b, h):
        for c in range(a, b):
            for r in range(ROWS - h, ROWS): self.t[c][r] = 1
        return self
    def blocks(self, c, h, n=1):
        for k in range(n): self.t[c + k][ROWS - h] = 2
        return self
    def coin(self, c, h, n=1):
        for k in range(n): self.coins.append((c + k, ROWS - h))
        return self
    def walker(self, c):
        r = 0
        while r < ROWS and not self.t[c][r]: r += 1
        self.walkers.append((c, r - 1)); return self
    def height(self, c):
        r = 0
        while r < ROWS and self.t[c][r] != 1: r += 1
        return ROWS - r
    def check(self):
        h = [self.height(c) for c in range(self.w)]; gap = 0; last = h[0]
        for c, v in enumerate(h):
            if v == 0: gap += 1; continue
            if gap: assert gap <= (3 if v <= last else 2) and v - last <= 2, "%s: a pit of %d, up %d, at %d" % (self.name, gap, v - last, c)      # wider only going down
            else: assert v - last <= 3, "%s: a step of %d at %d" % (self.name, v - last, c)
            gap = 0; last = v
        assert h[2] and h[self.goal], "%s: no ground at the start or at the door" % self.name
        assert len(self.coins) <= 64 and len(self.walkers) <= 16
    def show(self):
        m = {0: ".", 1: "#", 2: "B"}
        g = [[m[self.t[c][r]] for c in range(self.w)] for r in range(ROWS)]
        for c, r in self.coins: g[r][c] = "o"
        for c, r in self.walkers: g[r][c] = "e"
        g[ROWS - self.height(self.goal) - 1][self.goal] = "D"
        return "\n".join("".join(row) for row in g[6:])
    def packed(self):
        b = bytearray((self.w * ROWS * 2 + 7) // 8)
        for c in range(self.w):
            for r in range(ROWS):
                i = c * ROWS + r; b[i >> 2] |= self.t[c][r] << ((i & 3) * 2)
        return bytes(b)


def meadow():
    s = Stage("Meadow", 150)
    s.ground(0, 30, 3).ground(32, 52, 3).ground(54, 70, 4).ground(73, 95, 3).ground(97, 120, 5).ground(122, 150, 3)
    s.coin(10, 6, 3).coin(31, 6, 1).coin(44, 8, 3).coin(71, 8, 2).coin(98, 9, 3).coin(135, 6, 4)
    s.blocks(40, 7, 4).coin(40, 9, 4).blocks(84, 7, 3).blocks(110, 9, 4).coin(110, 11, 4)
    for c in (22, 47, 62, 88, 105, 130): s.walker(c)
    return s


def caves():
    s = Stage("Caves", 160)
    s.ground(0, 25, 3).ground(27, 40, 5).ground(43, 60, 3).ground(62, 75, 5).ground(78, 100, 4).ground(103, 115, 3).ground(117, 135, 5).ground(138, 160, 3)
    for c in range(46, 58, 4): s.blocks(c, 7, 2)
    s.blocks(86, 8, 5).coin(86, 10, 5).blocks(124, 10, 3).coin(124, 12, 3)
    s.coin(26, 8, 2).coin(41, 9, 2).coin(61, 10, 2).coin(76, 10, 2).coin(101, 8, 2).coin(116, 9, 2).coin(136, 10, 2).coin(145, 6, 4)
    for c in (15, 37, 50, 55, 70, 92, 108, 128, 150): s.walker(c)
    return s


def sky():
    s = Stage("Sky", 170)
    s.ground(0, 20, 3)
    c = 20; hs = [5, 7, 5, 7, 6, 8, 6, 4, 6, 5, 7, 6, 4]; last = 3
    for h in hs:                                                  # islands: a pit of 3 before one as high or lower, of 2 before a higher one
        c += 3 if h <= last else 2
        if h == hs[-1]: s.ground(c, 170, h); break
        s.ground(c, c + 7, h); s.coin(c + 2, h + 3, 3); c += 7; last = h
    s.blocks(60, 12, 4).coin(60, 14, 4).blocks(118, 13, 3)
    s.walker(14)                                                  # none on the small islands: no room there to get past one
    s.walker(c + 30).walker(c + 44)                                # on the last ground, far enough from where Pip lands
    s.goal = 166
    return s


def main():
    stages = [meadow(), caves(), sky()]
    for st in stages: st.check()
    if "--show" in sys.argv:
        for st in stages: print(st.name); print(st.show()); print()
        return 0
    out = ["/* hop_levels.h: written by src/assets/mkhop.py; edit the stages there. */"]
    for k, st in enumerate(stages):
        b = st.packed()
        out.append("static const u8 hop_t%d[%d] = {%s};" % (k, len(b), ",".join(str(x) for x in b)))
        out.append("static const u8 hop_c%d[] = {%s};" % (k, ",".join("%d,%d" % p for p in st.coins)))
        out.append("static const u8 hop_e%d[] = {%s};" % (k, ",".join("%d,%d" % p for p in st.walkers)))
    out.append("#define HOP_NLEVELS %d" % len(stages))
    names = ", ".join('"%s"' % st.name for st in stages)
    out.append("static const char *const hop_names[HOP_NLEVELS] = {%s};" % names)
    out.append("static void hop_level(int k, HopLevel *L) {")
    for k, st in enumerate(stages):
        out.append("    if (k == %d) { L->tiles = hop_t%d; L->w = %d; L->goal = %d; L->nc = %d; L->ne = %d; L->coins = hop_c%d; L->enemies = hop_e%d; }" % (k, k, st.w, st.goal, len(st.coins), len(st.walkers), k, k))
    out.append("    L->name = hop_names[k];\n}")
    open(OUT, "w").write("\n".join(out) + "\n"); print("wrote %s: %s" % (os.path.relpath(OUT), ", ".join("%s %d cols" % (s.name, s.w) for s in stages)))


if __name__ == "__main__": sys.exit(main())
