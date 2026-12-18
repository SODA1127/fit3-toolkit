# SPDX-License-Identifier: Apache-2.0
"""test_hop_app.py: the Hop app (src/watch/apps/hop.c) opened from the hub on the real firmware code in the emulator: the stage list, a stage drawn and run, back.

    local/venv/bin/python -I src/emu/test_hop_app.py         (needs local/re/main-hubtest.bin, as test_memo.py; the rules themselves: src/watch/test_hop.c)"""
import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT_ = os.path.dirname(os.path.dirname(HERE)); sys.path[:0] = [HERE, os.path.join(ROOT_, "src", "f3x"), os.path.join(ROOT_, "src", "device")]
from rig import Rig, ROOT, A
import f3x, mkicon, gen
IMG = os.path.join(ROOT, os.environ.get("F3_FITIMAGE", "local/re/main-hubtest.bin"))


def main():
    if not os.path.exists(IMG): print("SKIP: need local/re/main-hubtest.bin (see test_memo.py)"); return 0
    res = []; ok = lambda name, cond, obs="": (res.append(bool(cond)), print("%s %s %s" % ("PASS" if cond else "FAIL", name, obs if not cond else "")))
    wd = tempfile.mkdtemp(prefix="t_hop_")
    image, off, rel = f3x.compile_app(os.path.join(ROOT, "src/watch/apps/hop.c"), wd, [gen.generate(list(gen.APPS), False, os.path.join(wd, "gen"))])
    ok("hop.c builds as an .f3x under the 32 kB image limit", len(image) <= 32768, len(image))
    r = Rig(IMG); e = r.e; e.max_insns = 600_000_000
    r.files["/user/hub/a00.f3x"] = f3x.pack("Hop", image, off, rel, mkicon.encode_indexed4(*mkicon.draw("hop", 64))); scr = r.create(); hub = r.children(scr)[1]
    r.click([x for x in r.children(hub) if r.alltext(x) == ["Hop"]][0]); root = r.children(scr)[2]
    kids = lambda: r.children(root); page = lambda: kids()[2]; view = lambda: kids()[3]
    cards = r.children(page())
    ok("the list: three stages, the first open, the others closed", [r.alltext(c) for c in cards] == [["1. Meadow", "New"], ["2. Caves", "Locked"], ["3. Sky", "Locked"]], [r.alltext(c) for c in cards])
    r.click(cards[1]); ok("a closed stage does not open", r.text(kids()[0]) == "Hop")
    r.click(cards[0]); world = r.children(view())[0]
    ok("the first stage: its name on top, Tap to start", r.text(kids()[0]) == "Meadow" and ["Tap to start", "Tap: jump", "Hold: higher"] in [r.alltext(c) for c in r.children(view())], [r.alltext(c) for c in r.children(view())])
    n = len(r.children(world)); ok("the world is drawn as boxes: ground, coins, walkers, Pip, the door (%d objects)" % n, 40 < n < 200, n)
    def boxes(o): return [c for c in r.children(o)] + [g for c in r.children(o) for g in boxes(c)]
    ok("no box of the world takes taps: a tap on the ground or on Pip reaches the view", not any(e.u32(o + 0x24) & 2 for o in boxes(world)) and not (e.u32(world + 0x24) & 2))
    pip = r.children(world)[-1]
    def at(o):                                                                    # the screen position of an object (lv_obj coords, after a layout)
        e.call(A["update_layout"], scr); x, y = e.u32(o + 0x14), e.u32(o + 0x18); return (x - (1 << 32) if x >> 31 else x, y - (1 << 32) if y >> 31 else y)
    touch = lambda code: e.call(A["event_send"], view(), code, 0)               # 1 pressed, 8 released
    x0 = at(pip); touch(1); touch(8); ok("the first tap starts the run and takes the note away", len(r.children(view())) == 1)
    for _ in range(50): r.tick += 20; r.timer_cb()
    x1 = at(pip); ok("it runs: in 1 s Pip moves 90 px along the stage (the view follows)", 80 <= (x1[0] - x0[0]) + (-at(world)[0]) <= 100 and x1[1] == x0[1], (x0, x1, at(world)))
    touch(1)
    for _ in range(10): r.tick += 20; r.timer_cb()
    up = at(pip); touch(8); ok("a held touch jumps: Pip is higher", up[1] < x1[1] - 20, (x1, up))
    for _ in range(40): r.tick += 20; r.timer_cb()
    ok("... and lands again", at(pip)[1] == x1[1], at(pip))
    r.gesture(2); ok("back: the stage list again", [r.alltext(c)[0] for c in r.children(page())] == ["1. Meadow", "2. Caves", "3. Sky"])
    r.gesture(2); ok("back from the list leaves the app", len(r.children(scr)) < 3 or r.children(scr)[2] != root)
    print("%d/%d passed" % (sum(res), len(res))); return 0 if all(res) else 1


if __name__ == "__main__": sys.exit(main())
