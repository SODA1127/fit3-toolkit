# SPDX-License-Identifier: Apache-2.0
"""test_memo.py: the Memo app (src/watch/apps/memo.c), built as an .f3x with the Korean and English layouts and opened from the hub, on the real firmware code in the emulator.

    python3 -I src/build_firmware.py local/firmware/stock-aza3.bin local/firmware/fit3-hubtest.bin --hub counter --no-native-transitions
    python3 -I src/firmware/fwx.py local/firmware/fit3-hubtest.bin main local/re/main-hubtest.bin
    local/venv/bin/python -I src/emu/test_memo.py

Needs the keyboard's fonts like build_f3x.py (Roboto and a Korean font: F3_KB_FONT, F3_KB_FONT_KO or the installed ones). Types on the real keys, reads the labels and the files back: the list,
new and edited memos, the files written (once per edit, only on a change), deletion by a long press and a second tap, the limits, a restart. The stock reply font (app_get_font(0), on the watch
backed by the watch's glyph files) is a stand-in here. Limits as in rig.py: no look or layout check."""
import os, struct, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "src", "f3x"))
from rig import Rig as _Rig, ROOT, A
import f3x, mkicon, gen
IMG = os.path.join(ROOT, os.environ.get("F3_FITIMAGE", "local/re/main-hubtest.bin"))
PRESSED, LONG = 1, 5
MAGIC = 0x314d454d
PATH = "/user/memo%d.sav"


class Rig(_Rig):
    def __init__(self, app):
        super().__init__(IMG); e = self.e; e.max_insns = 300_000_000; self.app = app; self.fake = e.alloc(32)       # building the keys takes many instructions
        e.hook(0x2c213a90, self._font); e.write(0x200fafe0, bytes([28]))     # the stock reply font (a stand-in); the system language: Korean
    def _font(self, em):
        """the stand-in of the stock reply font: a copy of our own font, in the app's loaded image (the hub's block of image + relocations)"""
        image, nrel, font_off = self.app; blk = [a for a, n in self.sizes.items() if n == (len(image) + nrel + 15) & ~15][-1]
        self.font = blk + font_off; self.e.write(self.fake, self.e.read(self.font, 32)); return self.fake
    def create(self):
        scr = super().create(); self.list = self.children(scr)[1]; self.rows = self.children(self.list); return scr
    def root(self): k = self.children(self.scr); return k[2] if len(k) > 2 else None
    def text(self, o): return self.e.cstr(self.e.u32(o + 0x2c), 512).encode("latin1").decode("utf-8", "replace")
    def ev(self, o, code): self.e.call(A["event_send"], o, code, 0)


def build():
    wd = tempfile.mkdtemp(prefix="t_memo_"); src = os.path.join(ROOT, "src/watch/apps/memo.c"); ttf, ko = gen.kb_fonts(["ko", "en"])
    image, off, rel = f3x.compile_app(src, wd, [gen.generate(list(gen.APPS), False, os.path.join(wd, "gen"), kb_ttf=ttf, kb_langs=["ko", "en"], kb_ttf_ko=ko)])
    font = int([l.split()[0] for l in subprocess.run(["arm-none-eabi-nm", os.path.join(wd, "app_a.elf")], capture_output=True, text=True).stdout.splitlines() if l.endswith(" FONT_KB")][0], 16) - f3x.LINK_BASE
    return f3x.pack("Memo", image, off, rel, mkicon.encode_indexed4(*mkicon.draw("memo" if "memo" in mkicon.KINDS else "hub", 64))), (image, len(f3x.varints(rel)), font)


def main():
    if not os.path.exists(IMG): print("SKIP: need local/re/main-hubtest.bin (see the docstring)"); return 0
    res = []; ok = lambda name, cond, obs="": (res.append(bool(cond)), print("%s %s %s" % ("PASS" if cond else "FAIL", name, obs)))
    memo, app = build(); image = app[0]; ok("memo.c builds as an .f3x with the Korean and English layouts, under the 32 kB image limit", len(image) <= 32768, len(image))
    r = Rig(app); e = r.e; r.files["/user/hub/a00.f3x"] = memo; scr = r.create()
    EMOJI = 0x20117380; ef = e.alloc(64); e.write(ef + 32, struct.pack("<HH", 0x2000, 0x4770))      # the firmware's emoji font (not made in the emulator): a stand-in that has no glyphs
    e.write(ef, struct.pack("<IIii", ef + 33, ef + 33, 28, 4) + bytes(16)); e.write(EMOJI, struct.pack("<I", ef))           # get_glyph_dsc / get_glyph_bitmap: movs r0, #0; bx lr

    def open_app():
        r.rows = r.children(r.list); r.click([x for x in r.rows if r.alltext(x) == ["Memo"]][0]); return r.root()
    root = open_app(); lst = lambda: r.children(root)[1]
    title = lambda: r.alltext(root)[0]
    st = e.u32(r.win + 16); words = [e.u32(st + o) for o in range(0, r.sizes[st] - 3, 4)]
    kf = [st + 4 * i - 24 for i, v in enumerate(words) if v == ef]
    tf = [st + 4 * i - 24 for i, v in enumerate(words) if kf and v == kf[0]]
    ok("the text font falls back to a copy of ours, and that one to the firmware's emoji font", len(kf) == 1 and e.read(kf[0], 24) == e.read(r.font, 24) and len(tf) >= 1, (kf, tf))
    cards = lambda: [c for c in r.children(lst())[1:] if r.children(c)]          # after the New pill; the "No memos yet" label has no children
    card_text = lambda c: r.alltext(c)[0]
    ed = lambda: r.children(root)[2] if len(r.children(root)) > 2 else None
    keys = lambda: {r.alltext(k)[0]: k for k in r.children(r.children(ed())[-1]) if r.alltext(k)}
    typed = lambda: [t for t in r.alltext(ed()) if t.endswith("_")][0][:-1]
    def press(*labels):
        for j in labels:
            r.tick += 1000 if j == "|" else 100
            if j != "|": ks = keys(); r.click(ks[j] if j in ks else ks[j.upper()])     # a capital at a sentence start changes the caption
    btn = lambda t: [c for c in r.children(ed()) if r.alltext(c) == [t]][0]
    new = lambda: r.click(r.children(lst())[0])
    saved = lambda i: r.files.get(PATH % i)
    body = lambda i: saved(i)[8:8 + struct.unpack_from("<H", saved(i), 4)[0]].decode()

    ok("the app opens from the hub: title, + New memo, no memos yet", root is not None and r.alltext(root) == ["Memo", "+ New memo", "No memos yet"], root and r.alltext(root))
    ok("nothing is written when it opens", not r.writes, r.writes)
    new(); ok("+ New memo opens the editor: the layout switch, the language (KO from the system language), Done, an empty text", ed() is not None and {"QWE", "KO", "Done"} <= set(r.alltext(ed())) and typed() == "", ed() and r.alltext(ed()))
    press(*"ㅁㅔㅁㅗ"); ok("Dubeolsik on the editor's keys: 메모", typed() == "메모", typed())
    nw = len(r.writes); r.click(btn("Done"))
    ok("Done closes the editor; the list has one card with the text", ed() is None and [card_text(c) for c in cards()] == ["메모"], [card_text(c) for c in cards()])
    ok("... and the memo is written once, to its own file: magic, length, UTF-8 (8 + 6 bytes)", len(r.writes) == nw + 1 and saved(0) == struct.pack("<IHH", MAGIC, 6, 0) + "메모".encode(), saved(0))
    r.click(cards()[0]); ok("a tap on the card opens it with its text", ed() is not None and typed() == "메모", ed() and typed())
    press(*" ㅌㅔㅅㅡㅌㅡ"); nw = len(r.writes); r.gesture(2)
    ok("the back gesture closes the editor and keeps the text (the hub is not left)", ed() is None and r.root() == root and body(0) == "메모 테스트" and len(r.writes) == nw + 1, saved(0))
    r.click(cards()[0]); nw = len(r.writes); r.click(btn("Done")); ok("Done without a change writes nothing", len(r.writes) == nw)
    new(); r.click(btn("KO")); press(*"hi there", "123", ".", "abc", " ", *"ok"); ok("the language button gives English; capitals at the start and after a full stop", typed() == "Hi there. Ok", typed())
    r.click(btn("Done")); ok("a second memo: two cards, in slot order", [card_text(c) for c in cards()] == ["메모 테스트", "Hi there. Ok"] and body(1) == "Hi there. Ok", [card_text(c) for c in cards()])
    ok("the layout choice is kept in the app's own file (/user/memo.kb), not the reply keyboard's", r.files.get("/user/memo.kb", b"")[1:2] != b"\0" and "/user/kbd.sav" not in r.files, r.files.get("/user/memo.kb"))
    new(); nw = len(r.writes); r.click(btn("Done")); ok("a new memo left empty is not kept: no card, no write", len(cards()) == 2 and len(r.writes) == nw)
    # a long text: the card shows its start
    new(); r.click(btn("EN")); ks = keys(); ok("switching from English (a capital waiting at the start) to Korean gives the plain jamo: ㄱ, not ㄲ", "ㄱ" in ks and "ㄲ" not in ks, sorted(ks)[:8]); press(*"ㄱㅏㄴㅏㄷㅏㄹㅏㅁㅏㅂㅏㅅㅏㅇㅏㅈㅏㅊㅏㅋㅏㅌㅏㅍㅏㅎㅏㄱㅏㄴㅏㄷㅏㄹㅏㅁㅏㅂㅏㅅㅏㅇㅏ"); r.click(btn("Done"))
    long_t = card_text(cards()[2]); ok("a long memo: the card shows the first 60 bytes (20 syllables) and ...", long_t == "가나다라마바사아자차카타파하가나다라마바..." and body(2).endswith("사아"), long_t)
    # deleting: a long press arms the card, a second tap deletes it
    c = cards()[1]; r.ev(c, PRESSED); r.calls.clear(); r.ev(c, LONG)
    ok("a long press arms the card: the title says so, a strong buzz", title() == "Tap again to delete" and ("motor", 4, 1) in r.calls, title())
    r.click(c); ok("the release after the long press does not delete it", len(cards()) == 3 and saved(1) and body(1) == "Hi there. Ok")
    nw = len(r.writes); r.ev(c, PRESSED); r.click(c)
    ok("a second tap deletes it: the card goes, its file is emptied (8 bytes, length 0)", [card_text(x) for x in cards()] == ["메모 테스트", long_t] and saved(1) == struct.pack("<IHH", MAGIC, 0, 0) and len(r.writes) == nw + 1, saved(1))
    c = cards()[0]; r.ev(c, PRESSED); r.ev(c, LONG); r.click(c); r.tick += 3000; r.timer_cb()
    ok("an armed card is disarmed after 2.5 s", title() == "Memo" and len(cards()) == 2, title())
    r.ev(c, PRESSED); r.ev(c, LONG); r.click(c); r.ev(cards()[1], PRESSED); r.click(cards()[1])
    ok("a tap on another card cancels the deletion and opens nothing", title() == "Memo" and len(cards()) == 2 and ed() is None, title())
    r.ev(c, PRESSED); r.ev(c, LONG); r.click(c); r.gesture(2); ok("the back gesture cancels it too (the hub is not left)", title() == "Memo" and r.root() == root)
    # the limit of a memo: 240 bytes, 80 syllables
    new(); ok("the editor opens with the layout chosen last (KO)", "KO" in r.alltext(ed()))
    for _ in range(80): press("ㄱ", "ㅏ")
    n = len(typed().encode()); r.calls.clear(); press("ㄴ", "ㅏ")
    ok("80 syllables are 240 bytes; ㄴ joins the last as its final (간); ㅏ would pass the limit: refused with a buzz", n == 240 and typed() == "가" * 79 + "간" and ("motor", 4, 1) in r.calls, (n, typed()[-3:]))
    r.click(btn("Done")); ok("... and it is saved whole: 8 + 240 bytes", len(saved(1)) == 248, len(saved(1)))
    # leaving the app and coming back: the memos are read from their files
    r.gesture(2); ok("the back gesture on the list leaves the app", r.root() is None)
    root = open_app(); ok("opened again, the memos are read back from their files", [card_text(c) for c in cards()] == ["메모 테스트", "가"*20 + "...", long_t], [card_text(c) for c in cards()])
    # a damaged file is an empty slot
    r.gesture(2); r.files[PATH % 0] = struct.pack("<IHH", MAGIC, 200, 0) + b"short"; r.files[PATH % 2] = struct.pack("<IHH", 0x12345678, 3, 0) + b"abc"; root = open_app()
    ok("a file cut short or with another magic is ignored", [card_text(c) for c in cards()] == ["가"*20 + "..."], [card_text(c) for c in cards()])
    # the window is deleted with the editor open: the text is kept
    r.click(cards()[0]); press("<", "<", "<"); e.call(A["obj_del"], scr)
    ok("deleting the window with the editor open keeps the edited text (three deletes: 77 syllables)", body(1) == "가" * 77, len(saved(1)))
    # full
    r = Rig(app); e = r.e; r.files["/user/hub/a00.f3x"] = memo
    for i in range(8): r.files[PATH % i] = struct.pack("<IHH", MAGIC, 1, 0) + bytes([0x41 + i])
    scr = r.create(); root = open_app(); ok("eight memos: the list is full, + New memo says so", r.alltext(root)[1] == "8 memos: full" and len(cards()) == 8, r.alltext(root)[:2])
    r.calls.clear(); new(); ok("... and opens nothing: a strong buzz", ed() is None and ("motor", 4, 1) in r.calls)
    e.call(A["obj_del"], scr)
    print("%d/%d passed" % (sum(res), len(res))); return 0 if all(res) else 1
sys.exit(main())
