# SPDX-License-Identifier: Apache-2.0
"""test_docs_sync.py: docsfile.py and docs_sync.py against a stand-in watch (mock_watch.py)."""
import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import f3_flash as F, docsfile as D, docs_sync as S
from mock_watch import Watch
res = []
def ok(name, cond, obs=""): res.append(bool(cond)); print("%s %s %s" % ("PASS" if cond else "FAIL", name, "" if cond else obs))
j = F.Journal(None, say=lambda m: None); wd = tempfile.mkdtemp()
def doc(slot, text, title, kind="md"):
    b = D.fit(text); p = os.path.join(wd, "d%d" % slot); open(p, "wb").write(b); return {"slot": slot, "kind": kind, "size": len(b), "title": title, "path": p}
a, b = doc(0, "# 회의\n", "회의록"), doc(3, "x" * 100, "긴 글", "pdf")
w = Watch(); S.sync(w.connect, j, [a, b], 1, [0, 3], pause=lambda s: None)
ok("the documents first, then the index: only those paths", w.paths == {"/user/doc0.txt", "/user/doc3.txt", D.INDEX} and w.fs["/user/doc3.txt"] == b"x" * 100, w.paths)
ok("the index names them", [d["title"] for d in D.decode_index(w.fs[D.INDEX])["docs"]] == ["회의록", "긴 글"])
n = w.connections; S.sync(w.connect, j, [b], 2, [], pause=lambda s: None)
ok("a document taken off: one session, the index only", w.connections == n + 1 and len(D.decode_index(w.fs[D.INDEX])["docs"]) == 1)
ok("a long text is cut with a note, at a character", len(D.fit("가" * 30000)) <= D.MAX_DOC and D.fit("가" * 30000).decode().endswith(D.CUT_NOTE))
try: D.encode_index([a, dict(b, slot=0)], 1); ok("two documents in one slot are refused", False)
except ValueError: ok("two documents in one slot are refused", True)
try: D.doc_path(8); ok("a slot past 7 has no path", False)
except ValueError: ok("a slot past 7 has no path", True)
md = D.md_text("# 제목\n본문 **굵게** [링크](http://x)\n- [x] 끝\n```\ncode\n```\n")
ok("Markdown as text: the marks out, the structure kept", md == "# 제목\n본문 굵게 링크\n- [x] 끝\n  code\n", repr(md))
w = Watch(); c = doc(0, "새 글", "새 문서")
S.sync(w.connect, j, [c, b], 7, [0], shown=[0, 3], pause=lambda s: None)
ok("rewriting a slot the watch lists: off its list first, then written, then listed (seq + 1)", w.paths == {"/user/doc0.txt", D.INDEX} and D.decode_index(w.fs[D.INDEX])["seq"] == 8, w.paths)
g = [(x * 255) // 9 for y in range(4) for x in range(10)]; im = D.img_encode(10, 4, g)
ok("an image: DIM1, the size, 16 greys, 5 bytes a row", im[:8] == b"DIM1" + bytes((10, 0, 4, 0)) and len(im) == 8 + 64 + 5 * 4 and im[8 + 15 * 4:8 + 16 * 4] == bytes((255, 255, 255, 255)))
ok("... black stays black and white white, the left pixel in the high nibble", im[72] >> 4 == 0 and im[72 + 4] & 15 == 15)
ip = os.path.join(wd, "i1"); open(ip, "wb").write(im); c = dict(doc(5, "[image 1]\n", "그림"), images=[ip])
w = Watch(); S.sync(w.connect, j, [c], 9, [5], pause=lambda s: None)
ok("a document's images are written after its text, and the index counts them", w.fs.get("/user/di5_1.bin") == im and D.decode_index(w.fs[D.INDEX])["docs"][0]["nimg"] == 1 and D.decode_index(w.fs[D.INDEX])["docs"][0]["kind"] == 1, sorted(w.paths))
md = "# 제목\n\n앞 ![고양이](https://x/a.png) 뒤\n\n![](https://x/b.jpg \"t\")\n\n![없음](rel/c.png)\n\n```\n![코드](https://x/d.png)\n```\n"
ok("md_images: the images in order, none from code", D.md_images(md) == ["https://x/a.png", "https://x/b.jpg", "rel/c.png"], D.md_images(md))
tx = D.md_text(md, ["https://x/a.png", "https://x/b.jpg"])
ok("md_text: an image the watch gets is a line of its own, numbered; one it does not get is its alt text", tx == "# 제목\n\n앞\n[image 1: 고양이]\n뒤\n\n[image 2]\n\n[없음]\n\n  ![코드](https://x/d.png)\n", repr(tx))
ok("md_text without images is as before", D.md_text(md) == "# 제목\n\n앞 [고양이] 뒤\n\n[image]\n\n[없음]\n\n  ![코드](https://x/d.png)\n", repr(D.md_text(md)))
pal = bytes(range(48)); pk = D.img_pack(3, 2, pal, bytes([1, 2, 3, 15, 0, 7]))
ok("img_pack: 16 colours as B, G, R, A, two pixels a byte, an odd row padded", pk[:8] == b"DIM1" + bytes((3, 0, 2, 0)) and pk[8:12] == bytes((2, 1, 0, 255)) and pk[72:] == bytes((0x12, 0x30, 0xf0, 0x70)), pk[72:].hex())
zp = os.path.join(wd, "z1"); open(zp, "wb").write(D.img_pack(4, 4, pal, bytes(16), zoom=True))
w = Watch(); S.sync(w.connect, j, [dict(c, zooms=[zp])], 12, [5], pause=lambda s: None)
ok("a zoom image goes to dz<slot>_<n>.bin after its image", w.fs.get("/user/dz5_1.bin", b"")[:4] == b"DIM1" and w.fs.get("/user/di5_1.bin") == im, sorted(w.paths))
md = "# 제목 **굵게**\n\n첫 줄\n이어지는 줄 `코드`\n\n- 하나\n  - 둘\n1. 셋\n- [x] 끝남\n- [ ] 남음\n\n> 인용 *기울임*\n\n```\nx = 1\n\n  y\n```\n---\n| 이름 | 값 |\n|---|---|\n| a | 1 |\n\n앞 ![그림](https://x/a.png) 뒤\n"
b = D.md_blocks(md, ["https://x/a.png"]).split("\n")
want = ["\x011제목 굵게", "", "첫 줄 이어지는 줄 코드", "", "\x020-하나", "\x021-둘", "\x020#1.셋", "\x020x끝남", "\x020o남음", "", "\x03인용 기울임", "",
        "\x04x = 1", "\x04", "\x04  y", "", "\x05", "\x06이름\x1f값", "\x07a\x1f1", "", "앞", "[image 1: 그림]", "뒤", ""]
ok("md_blocks: a line per block with its kind, inline marks out, an image on its own line", b == want, [x for x in b])
long = D.md_blocks("- " + "가나다 " * 300).split("\n")[:-1]
ok("md_blocks: no line over LINE_MAX bytes; a long item goes on without a mark", all(len(x.encode()) <= D.LINE_MAX for x in long) and long[0].startswith("\x020-") and all(x.startswith("\x020 ") for x in long[1:]) and len(long) > 1,
   [len(x.encode()) for x in long])
ok("the kind mdx is 3 in the index", D.decode_index(D.encode_index([{"slot": 0, "kind": "mdx", "size": 1, "title": "t"}], 1))["docs"][0]["kind"] == 3)
print("%d/%d passed" % (sum(res), len(res))); sys.exit(0 if all(res) else 1)
