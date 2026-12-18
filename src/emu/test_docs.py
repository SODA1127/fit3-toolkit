# SPDX-License-Identifier: Apache-2.0
"""test_docs.py: the Docs app (src/watch/apps/docs.c), built as an .f3x and opened from the hub, on the real firmware code in the emulator.

    local/venv/bin/python -I src/emu/test_docs.py            (needs local/re/main-hubtest.bin, as test_memo.py)

The phone's files are written with src/device/docsfile.py. Checks the empty list, a new index drawing the list, a document opened at its start, a page as much as fits, the taps on its halves,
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
    half = lambda k: r.children(page())[-2 + k]                                 # the last two, over the rest: the left half (back), the right half (on)
    turn = lambda k: (r.click(half(k)), lay())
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
    ok("a tap opens the document at its start, its title on top", title() == "긴 문서" and body().startswith("1번째 줄"), (title(), body()[:20]))
    first = body(); n1 = len(first.encode()); ok("a page is what fits the screen: less than the document, cut at a line break or a space", 0 < n1 < len(t) and first[-1:] in ("\n", " "), n1)
    ok("the turning halves are the topmost objects, over the text (a tap on a label goes to its parent)", [r.children(page()).index(half(0)), r.children(page()).index(half(1))] == [len(r.children(page())) - 2, len(r.children(page())) - 1] and not r.alltext(half(1)))
    r.calls.clear(); turn(0); ok("on the first page a tap on the left half only buzzes", body() == first and ("motor", 4, 1) in r.calls, r.calls)
    turn(1); second = body()
    ok("a tap on the right half shows the next page, from where the first ended", t.decode().startswith(first + second) and second != first, second[:20])
    turn(1); turn(0); ok("the left half goes back a page", body() == second, body()[:20])
    pos = r.files.get("/user/docs.pos", b""); ok("the place is kept in /user/docs.pos", len(pos) == 64 and struct.unpack_from("<II", pos, 0) == (len(t), n1), pos[:8])
    r.gesture(2); lay(); ok("back: the list, with how far it was read", r.alltext(r.children(page())[1])[1].endswith("%"), r.alltext(r.children(page())[1]))
    r.click(r.children(page())[1]); lay(); ok("opened again at that page", body() == second, body()[:20])
    turn(0); ok("... and back from there finds the page before", body() == first, body()[:20])
    seen = first; n = 0
    while n < 60:
        b0 = body(); r.calls.clear(); turn(1)
        if body() == b0: break
        seen += body(); n += 1
    ok("page by page to the end: every byte once, the last at 100%, a tap past it buzzes", seen == t.decode() and "100%" in r.alltext(page()) and ("motor", 4, 1) in r.calls, (len(seen.encode()), len(t), n))
    r.gesture(2); lay(); r.click(r.children(page())[0]); lay(); ok("the Markdown one, as text", body() == md.decode(), body())
    # a document with an image: the page that marks it has an Image button; the image opens over the page, a tap or back closes it
    w, h = 40, 20; im = D.img_encode(w, h, bytes((x * 255 // (w - 1)) for y in range(h) for x in range(w)))
    tx = D.fit("앞 글입니다.\n[image 1: 그림]\n뒤 글입니다.\n")
    r.files["/user/doc2.txt"] = tx; r.files["/user/di2_1.bin"] = im
    r.files["/user/doc3.txt"] = tx                                              # names an image that never arrived
    r.gesture(2); lay()
    r.files[D.INDEX] = D.encode_index([{"slot": 2, "kind": "md", "size": len(tx), "title": "그림 문서", "images": ["x"]}, {"slot": 3, "kind": "md", "size": len(tx), "title": "빠진 그림", "nimg": 1},
                                       {"slot": 1, "kind": "md", "size": len(md), "title": "회의록"}], 2); poll()
    ok("the list says which have images", [r.alltext(c)[1] for c in r.children(page())][:2] == ["Markdown+img  1 kB"] * 2, [r.alltext(c) for c in r.children(page())])
    r.click(r.children(page())[0]); lay()
    pill = [c for c in r.children(page()) if r.alltext(c) == ["Image 1"]]
    ok("a page that marks an image has its button, below the turning halves", len(pill) == 1 and e.u32(pill[0] + 0x18) >= e.u32(half(1) + 0x20), r.alltext(page()))
    n0 = len(r.children(root)); r.click(pill[0]); lay(); kids = r.children(root)
    iv = kids[-1] if len(kids) == n0 + 1 else None
    ok("a tap opens the image over the page: the picture and its number", iv and len(r.children(iv)) == 2 and r.alltext(iv) == ["Image 1 of 1"], kids and r.alltext(kids[-1]))
    if iv:
        img = r.children(iv)[0]; ok("... centred on the screen", (e.u32(img + 0x14), e.u32(img + 0x18)) == ((256 - w) // 2, (402 - h) // 2), (e.u32(img + 0x14), e.u32(img + 0x18)))
    r.click(iv) if iv else None; lay(); ok("a tap on the image closes it", len(r.children(root)) == n0)
    r.click(pill[0]); lay(); r.gesture(2); lay(); ok("back closes the image first, the page stays", len(r.children(root)) == n0 and body().startswith("앞 글"), body()[:10])
    r.gesture(2); lay(); r.click(r.children(page())[1]); lay(); pill = [c for c in r.children(page()) if r.alltext(c) == ["Image 1"]]
    r.calls.clear(); r.click(pill[0]); lay(); ok("an image that never arrived says so and buzzes", r.alltext(r.children(root)[-1]) == ["No image"] and ("motor", 4, 1) in r.calls, r.alltext(r.children(root)[-1]))
    r.gesture(2); lay()
    r.gesture(2); lay(); r.gesture(2); ok("back on the list leaves the app", r.root() is None or r.root() != root)
    print("%d/%d passed" % (sum(res), len(res))); return 0 if all(res) else 1


if __name__ == "__main__": sys.exit(main())
