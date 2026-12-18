# SPDX-License-Identifier: Apache-2.0
"""test_docs.py: the Docs app (src/watch/apps/docs.c), built as an .f3x and opened from the hub, on the real firmware code in the emulator.

    local/venv/bin/python -I src/emu/test_docs.py            (needs local/re/main-hubtest.bin, as test_memo.py)

The phone's files are written with src/device/docsfile.py. Checks the empty list, a new index drawing the list, a document opened at its start, the pages after and before,
the place kept in /user/docs.pos and found again, a half-written index ignored, back. The stock reply font is a stand-in, as in test_chat.py."""
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT_ = os.path.dirname(os.path.dirname(HERE)); sys.path[:0] = [HERE, os.path.join(ROOT_, "src", "f3x"), os.path.join(ROOT_, "src", "device")]
import test_chat as TC
from rig import A
import docsfile as D

TEXT = "".join("%d번째 줄: 워치에서 읽는 문서입니다.\n" % i for i in range(1, 121))       # about 6 kB: five or six pages


def main():
    if not os.path.exists(TC.IMG): print("SKIP: need local/re/main-hubtest.bin (see test_memo.py)"); return 0
    res = []; ok = lambda name, cond, obs="": (res.append(bool(cond)), print("%s %s %s" % ("PASS" if cond else "FAIL", name, obs if not cond else "")))
    import tempfile, subprocess, f3x, mkicon, gen
    wd = tempfile.mkdtemp(prefix="t_docs_"); src = os.path.join(TC.ROOT, "src/watch/apps/docs.c"); ttf, ko = gen.kb_fonts(["ko", "en"])
    image, off, rel = f3x.compile_app(src, wd, [gen.generate(list(gen.APPS), False, os.path.join(wd, "gen"), kb_ttf=ttf, kb_langs=["ko", "en"], kb_ttf_ko=ko)])
    font = int([l.split()[0] for l in subprocess.run(["arm-none-eabi-nm", os.path.join(wd, "app_a.elf")], capture_output=True, text=True).stdout.splitlines() if l.endswith(" FONT_KB")][0], 16) - f3x.LINK_BASE
    app = (image, len(f3x.varints(rel)), font); docs = f3x.pack("Docs", image, off, rel, mkicon.encode_indexed4(*mkicon.draw("docs", 64)))
    ok("docs.c builds as an .f3x, under the 32 kB image limit", len(image) <= 32768, len(image))
    r = TC.Rig(app); e = r.e; r.files["/user/hub/a00.f3x"] = docs; scr = r.create()
    lay = lambda: e.call(A["update_layout"], scr)
    def poll(): r.tick += 3100; r.timer_cb(); lay()
    r.click([x for x in r.children(r.list) if r.alltext(x) == ["Docs"]][0]); root = r.root()
    page = lambda: r.children(root)[1]; title = lambda: r.text(r.children(root)[0])
    pill = lambda t: [c for c in r.children(page()) if r.alltext(c) == [t]]
    body = lambda: e.cstr(e.u32(r.children(page())[0] + 0x2c), 2048).encode("latin1").decode("utf-8", "replace")      # rig.text reads 512 bytes at most

    ok("no file from the phone: the list says how to start", r.alltext(page()) == ["No documents", "On the phone: Share a file, then Fit3 Toolkit"], r.alltext(page()))
    t = D.fit(TEXT); md = D.fit(D.md_text("# 회의록\n\n- 첫째\n- 둘째\n"))
    r.files["/user/doc0.txt"] = t; r.files["/user/doc1.txt"] = md
    idx = D.encode_index([{"slot": 1, "kind": "md", "size": len(md), "title": "회의록"}, {"slot": 0, "kind": "pdf", "size": len(t), "title": "긴 문서"}], 1)
    r.files[D.INDEX] = idx[:20]; poll(); ok("a half-written index is not shown", r.alltext(page())[0] == "No documents", r.alltext(page()))
    r.files[D.INDEX] = idx; poll()
    cards = r.children(page())
    ok("the list: a card per document with its kind and size", [r.alltext(c) for c in cards] == [["회의록", "Markdown  1 kB"], ["긴 문서", "PDF  %d kB" % ((len(t) + 1023) // 1024)]], [r.alltext(c) for c in cards])
    r.click(cards[1]); lay()
    ok("a tap opens the document at its start, its title on top", title() == "긴 문서" and body().startswith("1번째 줄") and not pill("<") and pill(">"), (title(), body()[:20]))
    first = body(); n1 = len(first.encode()); ok("a page is at most 1.2 kB, cut at a line break", n1 <= 1200 and first.endswith("\n"), n1)
    r.click(pill(">")[0]); lay(); second = body()
    ok("> shows the next page, from where the first ended", t.decode().startswith(first + second) and pill("<"), second[:20])
    r.click(pill(">")[0]); lay(); r.click(pill("<")[0]); lay(); ok("< goes back a page", body() == second, body()[:20])
    pos = r.files.get("/user/docs.pos", b""); ok("the place is kept in /user/docs.pos", len(pos) == 64 and struct.unpack_from("<II", pos, 0) == (len(t), n1), pos[:8])
    r.gesture(2); lay(); ok("back: the list, with how far it was read", r.alltext(r.children(page())[1])[1].endswith("%") and r.alltext(r.children(page())[1])[1] != "PDF  %d kB" % ((len(t) + 1023) // 1024), r.alltext(r.children(page())[1]))
    r.click(r.children(page())[1]); lay(); ok("opened again at that page, and < still goes back", body() == second and pill("<"), body()[:20])
    r.click(pill("<")[0]); lay(); ok("... to the first", body() == first and not pill("<"))
    while pill(">"): r.click(pill(">")[0]); lay()
    ok("the last page ends the document at 100%", t.decode().endswith(body()) and "100%" in r.alltext(page()), r.alltext(page())[-1:])
    r.gesture(2); lay(); r.click(r.children(page())[0]); lay(); ok("the Markdown one, as text", body() == md.decode(), body())
    r.gesture(2); lay(); r.gesture(2); ok("back on the list leaves the app", r.root() is None or r.root() != root)
    print("%d/%d passed" % (sum(res), len(res))); return 0 if all(res) else 1


if __name__ == "__main__": sys.exit(main())
