# SPDX-License-Identifier: Apache-2.0
"""screenshot_chat.py: render the Chat app (src/watch/apps/chat.c), installed in the hub as an .f3x with the Korean and English layouts, with the firmware's own LVGL, to PNG files.

    local/venv/bin/python -I src/emu/screenshot_chat.py <outdir> --fonts <fonts folder> --ko <font.bin>

Same set-up as screenshot_memo.py. The chats are made up (src/device/chatfile.py writes them). Screens: the list, a group room with a reply waiting and one not sent, the reply keyboard.
The emulator does not make the firmware's emoji font, so emoji do not show here."""
import os, struct, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE)); sys.path[:0] = [HERE, os.path.join(ROOT, "src", "f3x"), os.path.join(ROOT, "src", "device")]
from probe_lvgl import A
from screenshot import Screen, children, FONT_DIR
from screenshot_kbd import label_text
import f3x, mkicon, gen, chatfile

ROOMS = [
    {"key": 101, "title": "주말 등산 모임", "group": True, "can_reply": True, "unread": 3, "messages": [
        {"who": "them", "sender": "민수", "text": "토요일 8시 괜찮아?", "minute": 9 * 60 + 12},
        {"who": "them", "sender": "지연", "text": "난 좋아! 김밥 사갈게", "minute": 9 * 60 + 14},
        {"who": "me", "text": "나도 가능", "minute": 9 * 60 + 20},
        {"who": "them", "sender": "민수", "text": "그럼 역 2번 출구에서 보자. 늦으면 연락 줘", "minute": 9 * 60 + 31},
        {"who": "failed", "text": "오케이", "minute": 9 * 60 + 33}]},
    {"key": 102, "title": "엄마", "can_reply": True, "unread": 1, "messages": [{"who": "them", "sender": "엄마", "text": "저녁 먹고 들어와?", "minute": 18 * 60 + 2}]},
    {"key": 103, "title": "나와의 채팅", "self": True, "messages": [{"who": "me", "text": "우유 사기", "minute": 7 * 60 + 45}]},
    {"key": 104, "title": "Project team", "group": True, "can_reply": True, "messages": [{"who": "them", "sender": "Alex", "text": "The build is green, merging now", "minute": 23 * 60 + 58}]},
]


def main(argv):
    out = argv[0] if argv and not argv[0].startswith("--") else "build/shots"; fonts = argv[argv.index("--fonts") + 1] if "--fonts" in argv else FONT_DIR
    ko = argv[argv.index("--ko") + 1]; os.makedirs(out, exist_ok=True)
    wd = tempfile.mkdtemp(prefix="chat_"); ttf, kof = gen.kb_fonts(["ko", "en"])
    image, off, rel = f3x.compile_app(os.path.join(ROOT, "src/watch/apps/chat.c"), wd, [gen.generate(list(gen.APPS), False, os.path.join(wd, "gen"), kb_ttf=ttf, kb_langs=["ko", "en"], kb_ttf_ko=kof)])
    files = {"/user/hub/a00.f3x": f3x.pack("Chat", image, off, rel, mkicon.encode_indexed4(*mkicon.draw("chat", 64))), chatfile.IN_PATH: chatfile.encode_in(ROOMS, 5, 0)}
    files[chatfile.OUT_PATH] = struct.pack("<IHH", chatfile.OUT_MAGIC, 1, 8 + 10 + len("8시 OK".encode())) + struct.pack("<IIH", 1, 101, len("8시 OK".encode())) + "8시 OK".encode()
    s = Screen(os.path.join(ROOT, os.environ.get("F3_FITIMAGE", "local/re/main-hubtest.bin")), fonts); e = s.e; s.seed_txt(); s.load_fonts()
    fd = {}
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
    e.hook(0x2c213a90, lambda em: font); e.write(0x200fafe0, bytes([28]))
    scr = e.call(int(os.environ.get("F3_CREATE", "0x2c1ecc64"), 0), 0, 0); s.show(scr)
    ev = lambda o, code: e.call(A["event_send"], o, code, 0, max_insns=900_000_000); click = lambda o: ev(o, 7)
    def shot(name):
        e.call(0x2c2782a8, scr); s.tick += 30; e.call(0x2c28a46c, max_insns=4_000_000_000); s.png(os.path.join(out, name + ".png")); print("wrote", name)
    rows = children(e, children(e, scr)[1]); click([r for r in rows if label_text(e, r) == "Chat"][0]); root = children(e, scr)[2]; s.settle(3)
    page = lambda: children(e, root)[1]
    shot("chat-list")
    click(children(e, page())[0]); s.settle(2); shot("chat-room")
    pills = [c for c in children(e, page()) if label_text(e, c) == "Reply"]; click(pills[0]); s.settle(2); shot("chat-reply")
    return 0


if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
