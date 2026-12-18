# SPDX-License-Identifier: Apache-2.0
"""test_merge.py: the Merge puzzle (src/watch/apps/merge.c) built as an .f3x and opened from the hub, on the real firmware code in the emulator.

    python3 -I src/build_firmware.py local/firmware/stock-aza3.bin local/firmware/fit3-hubtest.bin --hub counter --no-native-transitions
    python3 -I src/firmware/fwx.py local/firmware/fit3-hubtest.bin main local/re/main-hubtest.bin
    local/venv/bin/python -I src/emu/test_merge.py

Boards are set through the save file; swipes are LV_EVENT_GESTURE on the board with the indev's direction stubbed (the rules themselves: src/watch/test_merge.c). Checks the board keeps its swipes
from the host (the gesture-bubble flag), moves, merges, score, undo, a new game, the end of a game, saving. Not shown here: how the real touch driver turns a swipe into a gesture (judge on the watch)."""
import os, struct, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "src", "f3x"))
from rig import Rig as _Rig, ROOT, A
import f3x, mkicon, gen
IMG = os.path.join(ROOT, os.environ.get("F3_FITIMAGE", "local/re/main-hubtest.bin"))
PATH, MAGIC, GESTURE = "/user/merge.sav", 0x3147524d, 12
LEFT, RIGHT, UP, DOWN = 1, 2, 4, 8


class Rig(_Rig):
    def __init__(self): super().__init__(IMG); self.e.max_insns = 300_000_000
    def create(self): scr = super().create(); self.list = self.children(scr)[1]; return scr
    def root(self): k = self.children(self.scr); return k[2] if len(k) > 2 else None


def exps(vals): return bytes((v.bit_length() - 1) if v else 0 for v in vals)
def save(vals, score=0, best=0): return struct.pack("<I16sII", MAGIC, exps(vals), score, best)


def main():
    if not os.path.exists(IMG): print("SKIP: need local/re/main-hubtest.bin (see the docstring)"); return 0
    res = []; ok = lambda name, cond, obs="": (res.append(bool(cond)), print("%s %s %s" % ("PASS" if cond else "FAIL", name, obs)))
    wd = tempfile.mkdtemp(prefix="t_merge_"); src = os.path.join(ROOT, "src/watch/apps/merge.c")
    image, off, rel = f3x.compile_app(src, wd, [gen.generate(list(gen.APPS), False, os.path.join(wd, "gen"))])
    app = f3x.pack("Merge", image, off, rel, mkicon.encode_indexed4(*mkicon.draw("merge", 64)))
    r = Rig(); e = r.e; r.files["/user/hub/a00.f3x"] = app; scr = r.create()

    def open_app():
        r.click([x for x in r.children(r.list) if r.alltext(x) == ["Merge"]][0]); return r.root()
    def parts(root): k = r.children(root); return dict(score=k[0], best=k[1], board=k[2], undo=k[3], new=k[4], hint=k[5])
    def tile_val(c):
        if e.u32(c + 0x24) & 1: return 0                         # hidden: an empty cell
        t = r.alltext(c)[0]; return int(t.replace("k", "")) * (1024 if "k" in t else 1)
    tiles = lambda P: [tile_val(c) for c in r.children(P["board"])[16:]]
    def timers():                                                # the app's timers: the 500 ms one, and the animation's while it plays
        st = e.u32(r.win + 16); out = []
        for off in range(0, r.sizes[st], 4):
            v = e.u32(st + off)
            if 0x20000000 <= v < 0x20800000 and v % 4 == 0:
                try:
                    if e.u32(v + 12) == st and e.u32(v + 8) & 1: out.append(v)
                except Exception: pass
        return out
    def frames(n=99):                                            # run the animation n frames (to its end by default); the number of frames run
        k = 0
        while k < n:
            ts = timers()
            if len(ts) < 2: break
            r.tick += 25; e.call(e.u32(ts[1] + 8), ts[1]); k += 1
        return k
    def xs(cs): e.call(A["update_layout"], scr); return [e.u32(c + 0x14) for c in cs]   # coords.x1 after the layout is brought up to date
    txt = lambda o: r.text(o)
    swipe = lambda P, d: (setattr(r, "gest", d), e.call(A["event_send"], P["board"], GESTURE, 0), frames())

    root = open_app(); P = parts(root); t = tiles(P)
    ok("a new game: sixteen cells, two tiles (2 or 4), score 0, Undo off", len(t) == 16 and sum(1 for v in t if v) == 2 and set(v for v in t if v) <= {2, 4} and txt(P["score"]) == "Score 0", t)
    ok("... the hint says how to play", txt(P["hint"]) == "Swipe on the board")
    flags = e.u32(P["board"] + 0x24)
    ok("the board keeps its swipes: its gesture-bubble flag is off, the cells are not clickable", not flags & (1 << 15) and all(not e.u32(c + 0x24) & 2 for c in r.children(P["board"])), hex(flags))
    ok("nothing is written while nothing has been played", PATH not in r.files)
    r.gesture(2); ok("a swipe outside the board still leaves the app (the host's back)", r.root() is None)
    # a board of our own
    r.files[PATH] = save([2, 2, 4, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 8]); root = open_app(); P = parts(root)
    ok("a saved game is read back", tiles(P) == [2, 2, 4, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 8], tiles(P))
    r.calls.clear(); setattr(r, "gest", LEFT); e.call(A["event_send"], P["board"], GESTURE, 0)
    tl = r.children(P["board"])[16:]; x0 = xs([tl[i] for i in (1, 2, 15)])
    ok("right after the swipe the tiles still show the old board (they slide from there)", tiles(P)[:3] == [2, 2, 4], tiles(P))
    frames(2); x2 = xs([tl[i] for i in (1, 2, 15)])
    ok("... two frames on, the moving tiles are on their way left (2 at cell 1, 4 at cell 2, 8 at cell 15)", all(b < a for a, b in zip(x0, x2)), (x0, x2))
    n = frames(); t = tiles(P)
    ok("... the animation ends by itself (10 frames, then its timer is gone)", n == 8 and len(timers()) == 1, n)
    ok("... and every tile is back in its own cell", xs(tl) == xs(r.children(P["board"])[:16]))
    ok("a swipe to the left: 2 2 4 -> 4 4, 8 moves to the left edge, one new tile", t[:2] == [4, 4] and t[12] == 8 and sum(1 for v in t if v) == 4, t)
    ok("... the score counts the merged tile (4), Best follows", txt(P["score"]) == "Score 4" and txt(P["best"]) == "Best 4", (txt(P["score"]), txt(P["best"])))
    ok("... the swipe is consumed and does not leave the app", ("consume",) in r.calls and not any(c[0] == "wm_open" for c in r.calls) and r.root() == root, r.calls)
    before = tiles(P); swipe(P, RIGHT); moved = tiles(P)
    r.click(P["undo"]); ok("Undo takes back the last move (the new tile too) and the score", tiles(P) == before and moved != before and txt(P["score"]) == "Score 4", (before, moved, tiles(P)))
    r.click(P["undo"]); ok("... once: a second Undo does nothing", tiles(P) == before)
    # saving
    r.tick += 4000; r.timer_cb(); sv = r.files.get(PATH)
    ok("the game is saved 3 s after the last move (28 bytes: magic, tiles, score, best)", sv is not None and len(sv) == 28 and sv[4:20] == exps(tiles(P)), sv and sv.hex())
    # New asks twice while a game is going
    r.click(P["new"]); ok("New asks first (Sure?) and keeps the board", txt(r.children(P["new"])[0]) == "Sure?" and tiles(P) == [x for x in tiles(P)])
    r.tick += 3000; r.timer_cb(); ok("the question expires", txt(r.children(P["new"])[0]) == "New")
    r.click(P["new"]); r.click(P["new"]); t = tiles(P)
    ok("New twice starts over: two tiles, score 0, Best kept", sum(1 for v in t if v) == 2 and txt(P["score"]) == "Score 0" and txt(P["best"]) != "Best 0", (t, txt(P["best"])))
    # the end of a game
    r.gesture(2); full = [2, 4, 2, 4, 4, 2, 4, 2, 2, 4, 2, 4, 4, 2, 4, 2]
    r.files[PATH] = save(full, 500, 900); root = open_app(); P = parts(root)
    ok("a board with no moves left: the hint says so, New is offered", txt(P["hint"]) == "No moves left" and txt(P["best"]) == "Best 900", txt(P["hint"]))
    swipe(P, LEFT); ok("... no swipe changes it", tiles(P) == full)
    r.click(P["new"]); ok("... and New starts over at once (no question)", sum(1 for v in tiles(P) if v) == 2 and txt(P["hint"]) == "Swipe on the board")
    # big numbers fit their cell
    r.gesture(2); r.files[PATH] = save([2, 1024, 16384, 131072] + [0] * 12, 0, 0); root = open_app(); P = parts(root)
    big = [r.alltext(c)[0] for c in r.children(P["board"])[16:20]]
    ok("large tiles fit their cell: 1024 in full, then 16k and 128k", big == ["2", "1024", "16k", "128k"], big)
    r.gesture(2); packed = [2, 4, 8, 16] + [0] * 12; r.files[PATH] = save(packed, 0, 0); root = open_app(); P = parts(root)
    swipe(P, LEFT); ok("a swipe that moves nothing adds no tile and leaves Undo off", tiles(P) == packed, tiles(P))
    # a damaged file
    r.gesture(2); r.files[PATH] = struct.pack("<I16sII", MAGIC, bytes([30] + [0] * 15), 0, 0); root = open_app(); P = parts(root)
    ok("a file with a tile out of range is ignored: a new game", sum(1 for v in tiles(P) if v) == 2, tiles(P))
    # closing saves
    swipe(P, LEFT); swipe(P, UP); nw = len(r.writes); e.call(A["obj_del"], scr)
    ok("closing the window saves the unsaved moves", len(r.writes) >= nw + 1 and r.files[PATH][:4] == struct.pack("<I", MAGIC))
    print("%d/%d passed" % (sum(res), len(res))); return 0 if all(res) else 1
sys.exit(main())
