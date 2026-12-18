# SPDX-License-Identifier: Apache-2.0
"""screenshot_memo.py: render the Memo app (src/watch/apps/memo.c), installed in the hub as an .f3x with the Korean and English layouts, with the firmware's own LVGL, to PNG files.

    python3 -I src/build_firmware.py local/firmware/stock-aza3.bin local/firmware/fit3-hubtest.bin --hub counter --no-native-transitions
    python3 -I src/firmware/fwx.py local/firmware/fit3-hubtest.bin main local/re/main-hubtest.bin
    local/venv/bin/python -I src/emu/screenshot_memo.py <outdir> --fonts <fonts folder> --ko <font.bin>

<font.bin> stands for the font of the stock reply rows, as in screenshot_kbd.py (--ko). The system language is Korean. Screens: the list with three memos, a card armed for deletion, a memo
in the editor (Dubeolsik), a new memo typed on Cheonjiin. Same limits as screenshot.py."""
import os, struct, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE)); sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(ROOT, "src", "f3x"))
from probe_lvgl import A
from screenshot import Screen, children, FONT_DIR
from screenshot_kbd import label_text
import f3x, mkicon, gen

MEMOS = ["장보기: 우유, 계란, 두부", "3시 회의 자료 챙기기", "Call mom at 7"]


def main(argv):
    out = argv[0] if argv and not argv[0].startswith("--") else "build/shots"; fonts = argv[argv.index("--fonts") + 1] if "--fonts" in argv else FONT_DIR
    ko = argv[argv.index("--ko") + 1]; os.makedirs(out, exist_ok=True)
    wd = tempfile.mkdtemp(prefix="memo_"); ttf, kof = gen.kb_fonts(["ko", "en"])
    image, off, rel = f3x.compile_app(os.path.join(ROOT, "src/watch/apps/memo.c"), wd, [gen.generate(list(gen.APPS), False, os.path.join(wd, "gen"), kb_ttf=ttf, kb_langs=["ko", "en"], kb_ttf_ko=kof)])
    files = {"/user/hub/a00.f3x": f3x.pack("Memo", image, off, rel, mkicon.encode_indexed4(*mkicon.draw("memo", 64)))}
    for i, t in enumerate(MEMOS): b = t.encode(); files["/user/memo%d.sav" % i] = struct.pack("<IHH", 0x314d454d, len(b), 0) + b
    s = Screen(os.path.join(ROOT, os.environ.get("F3_FITIMAGE", "local/re/main-hubtest.bin")), fonts); e = s.e; s.seed_txt(); s.load_fonts()
    fd = {}                                                                           # the app's files (the hub reads the .f3x, the app its memos) through f_open / f_read / f_write / f_close
    def f_open(em):
        p, m = em.cstr(em.arg(0)), em.cstr(em.arg(1))
        if m == "r" and p not in files: return 0xfffffffe
        n = len(fd) + 3; fd[n] = [p, m, 0, b""]; return n
    def f_read(em):
        h = fd[em.arg(0)]; b = files[h[0]][h[2]:h[2] + em.arg(2)]; em.write(em.arg(1), b); h[2] += len(b); return len(b)
    def f_write(em): h = fd[em.arg(0)]; h[3] += em.read(em.arg(1), em.arg(2)); return em.arg(2)
    def f_close(em):
        h = fd.pop(em.arg(0))
        if h[1] == "w": files[h[0]] = h[3]
        return 0
    e.hook(0x2c0c575c, f_open); e.hook(0x2c142dcc, f_read); e.hook(0x2c142ee0, f_write); e.hook(0x2c142c24, f_close); e.hook(0x2c1435e0, lambda em: 0)
    s.fonts = os.path.dirname(os.path.abspath(ko)); font = e.call(0x2c288010, e.put_cstr("P:/nand/system/font/" + os.path.basename(ko)), max_insns=2_000_000_000); s.fonts = fonts
    assert font, "lv_font_load failed for " + ko
    e.hook(0x2c213a90, lambda em: font); e.write(0x200fafe0, bytes([28]))            # the stock reply font (the stand-in); the system language: Korean
    scr = e.call(int(os.environ.get("F3_CREATE", "0x2c1ecc64"), 0), 0, 0); s.show(scr)
    ev = lambda o, code: e.call(A["event_send"], o, code, 0, max_insns=900_000_000); click = lambda o: ev(o, 7)
    def shot(name):
        e.call(0x2c2782a8, scr); s.tick += 30; e.call(0x2c28a46c, max_insns=4_000_000_000); s.png(os.path.join(out, name + ".png")); print("wrote", name)
    rows = children(e, children(e, scr)[1]); click([r for r in rows if label_text(e, r) == "Memo"][0]); root = children(e, scr)[2]; s.settle(3)
    lst = children(e, root)[1]; cards = lambda: [c for c in children(e, lst)[1:] if children(e, c)]
    shot("memo-list")
    c = cards()[1]; ev(c, 1); ev(c, 5); click(c); shot("memo-armed"); s.tick += 3000; s.settle(2)
    ed = lambda: children(e, root)[2]
    keys = lambda: {label_text(e, k): k for k in children(e, children(e, ed())[-1])}
    click(cards()[0]); s.settle(2)
    for j in " ㅅㅏㄱㅗㅏ": click(keys()[j])                                             # 사과 (ㅗ + ㅏ = ㅘ)
    shot("memo-edit")
    click([c for c in children(e, ed()) if label_text(e, c) == "Done"][0]); s.settle(2)
    click(children(e, lst)[0]); click([c for c in children(e, ed()) if label_text(e, c) == "QWE"][0])
    for j in ["ㅅㅎ", "ㅅㅎ", "ㅣ", "ㆍ", "ㄴㄹ", "ㄱㅋ", "ㅡ", "ㄴㄹ", "ㄴㄹ"]: s.tick += 100; click(keys()[j])
    shot("memo-cheonjiin")
    return 0


if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
