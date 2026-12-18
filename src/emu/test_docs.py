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
    turn = lambda k: (e.call(A["event_send"], half(k), 1, 0), r.click(half(k)), lay())      # pressed, then clicked, as a tap
    body = lambda: e.cstr(e.u32(r.children(page())[0] + 0x2c), 2048).encode("latin1").decode("utf-8", "replace")      # rig.text reads 512 bytes at most

    ok("no file from the phone: the list says how to start", r.alltext(page()) == ["No documents", "On the phone: Share a file, then Fit3 Toolkit"], r.alltext(page()))
    t = D.fit(TEXT); md = D.fit(D.md_text("# 회의록\n\n- 첫째\n- 둘째\n"))
    r.files["/user/doc0.txt"] = t; r.files["/user/doc1.txt"] = md
    idx = D.encode_index([{"slot": 1, "kind": "md", "size": len(md), "title": "회의록"}, {"slot": 0, "kind": "pdf", "size": len(t), "title": "긴 문서"}], 1)
    r.files[D.INDEX] = idx[:20]; poll(); ok("a half-written index is not shown", r.alltext(page())[0] == "No documents", r.alltext(page()))
    r.files[D.INDEX] = idx; poll()
    cards = r.children(page())
    ok("the list: a card per document with its kind and size", [r.alltext(c) for c in cards] == [["회의록", "Markdown  1 kB"], ["긴 문서", "PDF  %d kB" % ((len(t) + 1023) // 1024)]], [r.alltext(c) for c in cards])
    box = lambda o: (e.u32(o + 0x14), e.u32(o + 0x18), e.u32(o + 0x1c), e.u32(o + 0x20))
    fits = lambda c: (lambda t, m, cb: t[3] < m[1] and m[3] <= cb[3])(box(r.children(c)[0]), box(r.children(c)[1]), box(c))
    ok("in a card the kind and size are under the title, and inside the card", all(fits(c) for c in cards), [(box(r.children(c)[0]), box(r.children(c)[1]), box(c)) for c in cards])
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
    hold = lambda k: (e.call(A["event_send"], half(k), 1, 0), e.call(A["event_send"], half(k), 5, 0), r.click(half(k)), lay())    # pressed, long pressed, clicked on release
    hold(1); last = body(); ok("a long press on the right half goes to the last page (the click after it does not turn)", "100%" in r.alltext(page()) and t.decode().endswith(last), r.alltext(page())[1:])
    hold(0); ok("a long press on the left half goes to the first page", body() == first, body()[:20])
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
    r.files[D.INDEX] = D.encode_index([{"slot": 2, "kind": "md", "size": len(tx), "title": "그림 문서", "images": ["x"]}, {"slot": 3, "kind": "md", "size": len(tx), "title": "빠진 그림이 있는 아주 긴 제목의 문서입니다 두 줄을 넘어서 세 줄까지 가는 제목", "nimg": 1},
                                       {"slot": 1, "kind": "md", "size": len(md), "title": "회의록"}], 2); poll()
    long = r.children(page())[1]
    ok("a long title: two lines at most, the info under it, the card around both", fits(long) and box(r.children(long)[0])[3] - box(r.children(long)[0])[1] < 2 * 40 + 2, (box(r.children(long)[0]), box(r.children(long)[1]), box(long)))
    ok("the cards do not overlap", all(box(a_)[3] < box(b_)[1] for a_, b_ in zip(r.children(page()), r.children(page())[1:])))
    ok("the list says which have images", [r.alltext(c)[1] for c in r.children(page())][:2] == ["Markdown+img  1 kB"] * 2, [r.alltext(c) for c in r.children(page())])
    r.click(r.children(page())[0]); lay()
    pill = [c for c in r.children(page()) if r.alltext(c) == ["Image 1"]]
    ok("a page that marks an image has its button, below the turning halves", len(pill) == 1 and e.u32(pill[0] + 0x18) >= e.u32(half(1) + 0x20), r.alltext(page()))
    n0 = len(r.children(root)); r.click(pill[0]); lay(); kids = r.children(root)
    iv = kids[-1] if len(kids) == n0 + 1 else None
    at = lambda o: (e.u32(o + 0x14), e.u32(o + 0x18))
    ok("a tap opens the image over the page: the picture, its number, a hint, nine zones on top", iv and len(r.children(iv)) == 12 and r.alltext(iv) == ["Image 1 of 1", "Tap to close"], iv and r.alltext(iv))
    ok("... centred on the screen", iv and at(r.children(iv)[0]) == ((256 - w) // 2, (402 - h) // 2), iv and at(r.children(iv)[0]))
    zone = lambda k: r.children(r.children(root)[-1])[-9 + k]                  # the nine zones are the last children
    r.click(zone(4)); lay(); ok("without a zoom image a tap closes it", len(r.children(root)) == n0)
    r.click(pill[0]); lay(); r.gesture(2); lay(); ok("back closes the image first, the page stays", len(r.children(root)) == n0 and body().startswith("앞 글"), body()[:10])
    # the zoom: twice the size, only the part shown is read
    zw, zh = 472, 100; zpal = bytes(range(48)); zidx = bytes(((x // 8) % 16) for y in range(zh) for x in range(zw))
    r.files["/user/dz2_1.bin"] = D.img_pack(zw, zh, zpal, zidx, zoom=True)
    r.click(pill[0]); lay(); ok("with a zoom image the hint says to tap a part", r.alltext(r.children(root)[-1]) == ["Image 1 of 1", "Tap a part to zoom"], r.alltext(r.children(root)[-1]))
    r.calls.clear(); r.click(zone(3)); lay(); iv = r.children(root)[-1]
    ok("a tap on the left zone zooms in: 2x, the window the image's size, centred", r.alltext(iv) == ["2x  (middle: back)"] and at(r.children(iv)[0]) == ((256 - 236) // 2, (402 - zh) // 2), (r.alltext(iv), at(r.children(iv)[0])))
    zfile = r.files["/user/dz2_1.bin"]; n_ = 64 + zh * 118
    def held():                                                                  # the newest image buffer the app holds (the rig's heap keeps every block)
        a_ = max(x for x, n in r.sizes.items() if n == (n_ + 15) & ~15 and x not in r.freed); return e.read(a_, n_)
    want = lambda zx: zfile[8:72] + b"".join(zfile[72 + y * 236 + zx // 2:72 + y * 236 + zx // 2 + 118] for y in range(zh))
    ok("... and it holds just that part of the zoom image: its palette and the left 236 pixels of each row", held() == want(0))
    r.calls.clear(); r.click(zone(3)); ok("at the left edge a tap further left only buzzes", ("motor", 4, 1) in r.calls)
    r.calls.clear(); r.click(zone(5)); lay(); ok("a tap on the right zone moves right (no buzz)", ("motor", 4, 1) not in r.calls and r.alltext(r.children(root)[-1]) == ["2x  (middle: back)"])
    ok("... by half a screen: the pixels from 118 on", held() == want(118))
    r.click(zone(5)); lay(); r.calls.clear(); r.click(zone(5)); ok("... up to the right edge", ("motor", 4, 1) in r.calls)
    r.click(zone(4)); lay(); ok("the middle zone zooms out", r.alltext(r.children(root)[-1]) == ["Image 1 of 1", "Tap a part to zoom"])
    r.click(zone(0)); lay(); r.gesture(2); lay(); ok("back zooms out first", len(r.children(root)) == n0 + 1 and r.alltext(r.children(root)[-1])[0] == "Image 1 of 1")
    r.gesture(2); lay(); ok("... then closes", len(r.children(root)) == n0)
    r.gesture(2); lay(); r.click(r.children(page())[1]); lay(); pill = [c for c in r.children(page()) if r.alltext(c) == ["Image 1"]]
    r.calls.clear(); r.click(pill[0]); lay(); ok("an image that never arrived says so and buzzes", r.alltext(r.children(root)[-1]) == ["No image"] and ("motor", 4, 1) in r.calls, r.alltext(r.children(root)[-1]))
    r.gesture(2); lay()
    # a styled Markdown document (kind 3): a block per line, with its marks; paging through shows every text once
    smd = ("# 회의 메모\n\n오늘 정한 것들입니다.\n\n- 첫째 일\n  - 세부 사항\n1. 번호 항목\n- [x] 끝난 일\n- [ ] 남은 일\n\n> 인용한 말\n\n```\ncode line\n```\n\n---\n\n"
           "| 이름 | 값 |\n|---|---|\n| 가 | 1 |\n\n## 긴 글\n\n" + "\n\n".join("%d번 문단: " % i + "워치에서 읽는 꾸민 글입니다. " * 8 for i in range(12)))
    sx = D.fit(D.md_blocks(smd)); r.files["/user/doc4.txt"] = sx
    r.gesture(2); lay()
    r.files[D.INDEX] = D.encode_index([{"slot": 4, "kind": "mdx", "size": len(sx), "title": "꾸민 문서"}], 3); poll()
    ok("a styled one is listed as Markdown", r.alltext(r.children(page())[0]) == ["꾸민 문서", "Markdown  %d kB" % ((len(sx) + 1023) // 1024)], r.alltext(r.children(page())[0]))
    r.click(r.children(page())[0]); lay()
    blocks = lambda: [c for c in r.children(page())[1:] if r.children(c) and r.alltext(c)[:1] != ["Image 1"]]
    seen = []; pages = 0
    while pages < 40:
        seen += [(r.alltext(b), len(r.children(b)), [e.u32(c_ + 0x14) for c_ in r.children(b)]) for b in blocks()]
        b0 = [x[0] for x in seen]; r.calls.clear(); turn(1); pages += 1
        if ("motor", 4, 1) in r.calls: break
    find = lambda t: next((x for x in seen if t in x[0]), None)
    hd = find("회의 메모"); ok("a heading: its text and a rule under it", hd and hd[1] == 2, hd and hd[:2])
    b1, b2 = find("첫째 일"), find("세부 사항")
    ok("list items with a bullet, the nested one further in", b1 and b2 and b1[1] == 2 and b2[1] == 2 and b2[2][1] > b1[2][1], (b1 and b1[:2], b2 and b2[:2]))
    nb = find("번호 항목"); ok("a numbered item shows its number", nb and nb[0] == ["번호 항목", "1."], nb and nb[:2])
    cb, co = find("끝난 일"), find("남은 일"); ok("ticked and open boxes: two boxes each", cb and co and cb[1] == 3 and co[1] == 3)
    q = find("인용한 말"); c = find("code line"); ok("a quote with its bar, code on its own background", q and c and q[1] == 2 and c[1] == 2)
    tb = find("이름"); tr = find("가"); ok("a table: the cells of each row", tb and tr and tb[0] == ["이름", "값"] and tr[0] == ["가", "1"], (tb and tb[0], tr and tr[0]))
    ok("a rule: a line, no text", any(x[0] == [] and x[1] == 1 for x in seen))
    import re as _re
    want = []
    for ln in sx.decode().split("\n"):
        if not ln: continue
        c0 = ln[0]
        if c0 == "\x01": want.append(ln[2:])
        elif c0 == "\x02":
            m = ln[3:]
            if ln[2] == "#": num, m = m.split(".", 1); want += [m, num + "."]
            else: want.append(m)
        elif c0 in "\x03\x04": want.append(ln[1:])
        elif c0 in "\x06\x07": want += ln[1:].split("\x1f")
        elif c0 == "\x05": pass
        else: want.append(ln)
    flat = lambda xs: _re.sub(r"\s", "", "".join(xs))
    got = flat(t for x in seen for t in x[0])
    ok("paging to the end shows every text once, in order (a paragraph cut at a page's end goes on at the next one's top)", got == flat(want) and pages > 2, (pages, len(got), len(flat(want))))
    ok("... the last at 100%", "100%" in r.alltext(page()))
    hold(0); ok("a long press back to the first page", find("회의 메모") and r.alltext(blocks()[0]) == ["회의 메모"], r.alltext(blocks()[0]))
    hold(1); ok("a long press to the last page: blocks shown, 100%", blocks() and "100%" in r.alltext(page()), r.alltext(page())[-3:])
    turn(0); ok("... and back from there, a page that starts inside a line shows no mark", blocks() != [], [r.alltext(b) for b in blocks()][:2])
    r.gesture(2); lay(); r.gesture(2); ok("back on the list leaves the app", r.root() is None or r.root() != root)
    print("%d/%d passed" % (sum(res), len(res))); return 0 if all(res) else 1


if __name__ == "__main__": sys.exit(main())
