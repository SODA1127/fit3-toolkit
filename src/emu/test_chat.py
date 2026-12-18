# SPDX-License-Identifier: Apache-2.0
"""test_chat.py: the Chat app (src/watch/apps/chat.c), built as an .f3x with the Korean and English layouts and opened from the hub, on the real firmware code in the emulator.

    local/venv/bin/python -I src/emu/test_chat.py            (needs local/re/main-hubtest.bin, as test_memo.py)

The phone's files are written with src/device/chatfile.py. Checks the list and a room as drawn (labels), a reply typed on the keys going to /user/chatout.bin, the phone's ack taking it out,
a new file redrawing the open room, a room that cannot be replied to, a damaged file, a full outbox, back. The stock reply font is a stand-in, as in test_memo.py."""
import os, struct, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT_ = os.path.dirname(os.path.dirname(HERE)); sys.path[:0] = [HERE, os.path.join(ROOT_, "src", "f3x"), os.path.join(ROOT_, "src", "device")]
from rig import Rig as _Rig, ROOT, A
import f3x, mkicon, gen, chatfile as C
IMG = os.path.join(ROOT, os.environ.get("F3_FITIMAGE", "local/re/main-hubtest.bin"))


def build():
    wd = tempfile.mkdtemp(prefix="t_chat_"); src = os.path.join(ROOT, "src/watch/apps/chat.c"); ttf, ko = gen.kb_fonts(["ko", "en"])
    image, off, rel = f3x.compile_app(src, wd, [gen.generate(list(gen.APPS), False, os.path.join(wd, "gen"), kb_ttf=ttf, kb_langs=["ko", "en"], kb_ttf_ko=ko)])
    font = int([l.split()[0] for l in subprocess.run(["arm-none-eabi-nm", os.path.join(wd, "app_a.elf")], capture_output=True, text=True).stdout.splitlines() if l.endswith(" FONT_KB")][0], 16) - f3x.LINK_BASE
    return f3x.pack("Chat", image, off, rel, mkicon.encode_indexed4(*mkicon.draw("chat", 64))), (image, len(f3x.varints(rel)), font)


class Rig(_Rig):
    def __init__(self, app):
        super().__init__(IMG); e = self.e; e.max_insns = 600_000_000; self.app = app; self.fake = e.alloc(32)
        e.hook(0x2c213a90, self._font); e.write(0x200fafe0, bytes([28]))
        ef = e.alloc(64); e.write(ef + 32, struct.pack("<HH", 0x2000, 0x4770)); e.write(ef, struct.pack("<IIii", ef + 33, ef + 33, 28, 4) + bytes(16)); e.write(0x20117380, struct.pack("<I", ef))
    def _font(self, em):
        image, nrel, font_off = self.app; blk = [a for a, n in self.sizes.items() if n == (len(image) + nrel + 15) & ~15][-1]
        self.font = blk + font_off; self.e.write(self.fake, self.e.read(self.font, 32)); return self.fake
    def create(self): scr = super().create(); self.list = self.children(scr)[1]; return scr
    def root(self): k = self.children(self.scr); return k[2] if len(k) > 2 else None
    def text(self, o): return self.e.cstr(self.e.u32(o + 0x2c), 512).encode("latin1").decode("utf-8", "replace")


ROOMS = [
    {"key": 101, "title": "등산 모임", "group": True, "can_reply": True, "unread": 2, "messages": [
        {"who": "them", "sender": "민수", "text": "토요일 8시?", "minute": 9 * 60 + 5}, {"who": "them", "sender": "민수", "text": "역 앞에서", "minute": 9 * 60 + 6},
        {"who": "them", "sender": "지연", "text": "좋아", "minute": 9 * 60 + 7}]},
    {"key": 102, "title": "엄마", "can_reply": True, "messages": [{"who": "them", "sender": "엄마", "text": "밥 먹었니", "minute": 18 * 60}]},
    {"key": 103, "title": "나와의 채팅", "self": True, "messages": [{"who": "me", "text": "우유 사기", "minute": 7 * 60}]},
]


def main():
    if not os.path.exists(IMG): print("SKIP: need local/re/main-hubtest.bin (see test_memo.py)"); return 0
    res = []; ok = lambda name, cond, obs="": (res.append(bool(cond)), print("%s %s %s" % ("PASS" if cond else "FAIL", name, obs if not cond else "")))
    chat, app = build(); ok("chat.c builds as an .f3x with the keyboard, under the 32 kB image limit", len(app[0]) <= 32768, len(app[0]))
    r = Rig(app); e = r.e; r.files["/user/hub/a00.f3x"] = chat; scr = r.create()
    def open_app(): r.click([x for x in r.children(r.list) if r.alltext(x) == ["Chat"]][0]); return r.root()
    def poll(): r.tick += 2100; r.timer_cb(); lay()
    def lay(): e.call(A["update_layout"], scr)                  # the "..." labels are cut to their width once the layout is computed (as on the watch, each frame)
    root = open_app(); page = lambda: r.children(root)[1]; title = lambda: r.text(r.children(root)[0])
    ed = lambda: r.children(root)[2] if len(r.children(root)) > 2 else None
    keys = lambda: {r.alltext(k)[0]: k for k in r.children(r.children(ed())[-1]) if r.alltext(k)}
    def press(*labels):
        for j in labels: r.tick += 100; ks = keys(); r.click(ks[j])
    btn = lambda t: [c for c in r.children(ed()) if r.alltext(c) == [t]][0]
    pill = lambda t: [c for c in r.children(page()) if r.alltext(c) == [t]]

    ok("no file from the phone: the list says how to start", r.alltext(page()) == ["No chats yet", "Turn on Chat sync in the phone app"], r.alltext(page()))
    ok("nothing is written when it opens", not r.writes, r.writes)
    r.files[C.IN_PATH] = C.encode_in(ROOMS, seq=1, ack=0); poll()
    cards = [c for c in r.children(page())]
    ok("the phone's file is read at the next poll: three cards, newest first", [r.alltext(c)[0] for c in cards] == ["등산 모임", "엄마", "나와의 채팅"], [r.alltext(c) for c in cards])
    ok("a card: name, time of the last message, unread count, last message with its sender", r.alltext(cards[0]) == ["등산 모임", "09:07", "2", "지연: 좋아"], r.alltext(cards[0]))
    ok("... ours start with Me:", r.alltext(cards[2])[-1] == "Me: 우유 사기", r.alltext(cards[2]))
    ok("the same file again is not redrawn", (poll(), r.children(page()) == cards)[1])
    r.click(cards[0]); lay()
    ok("a tap opens the room: its name on top, senders once per run, the bubbles, Chat", title() == "등산 모임" and r.alltext(page()) == ["민수", "토요일 8시?", "역 앞에서", "지연", "좋아", "Chat"], (title(), r.alltext(page())))
    typed = lambda: [t for t in r.alltext(ed()) if t.endswith("_")][0][:-1]
    bubbles = [c for c in r.children(page()) if r.alltext(c) in (["토요일 8시?"], ["좋아"])]
    r.click(bubbles[1]); ok("a tap on their bubble in a group opens the keyboard with @sender", ed() is not None and typed() == "@지연 ", ed() and typed())
    r.gesture(2); ok("... back closes it, nothing is sent", ed() is None and C.OUT_PATH not in r.files)
    lay()
    r.click(pill("Chat")[0]); ok("Chat opens the keyboard with Send", ed() is not None and "Send" in r.alltext(ed()), ed() and r.alltext(ed()))
    press(*"ㅇㅋ"); nw = len(r.writes); r.click(btn("Send"))
    out = C.decode_out(r.files.get(C.OUT_PATH, b""))
    ok("Send closes the keyboard and writes the reply to chatout.bin: id 1, the room, the text", ed() is None and out == [(1, 101, "ㅇㅋ")] and len(r.writes) == nw + 1, out)
    ok("... the room shows it as waiting", r.alltext(page())[-3:] == ["ㅇㅋ", "Sending...", "Chat"], r.alltext(page()))
    rooms = [dict(ROOMS[0], messages=ROOMS[0]["messages"] + [{"who": "me", "text": "ㅇㅋ", "minute": 9 * 60 + 8}, {"who": "them", "sender": "민수", "text": "굿", "minute": 9 * 60 + 9}])] + ROOMS[1:]
    r.files[C.IN_PATH] = C.encode_in(rooms, seq=2, ack=1); poll()
    ok("the phone handled it (ack 1): the outbox is emptied on the watch", C.decode_out(r.files[C.OUT_PATH]) == [] and len(r.files[C.OUT_PATH]) == 8, r.files[C.OUT_PATH])
    ok("... and the open room is redrawn from the new file: ours sent, the answer after it", r.alltext(page())[-4:] == ["ㅇㅋ", "민수", "굿", "Chat"] and "Sending..." not in r.alltext(page()), r.alltext(page()))
    bad = bytearray(C.encode_in(ROOMS[:1], seq=3, ack=1)); bad[40] ^= 0xff; r.files[C.IN_PATH] = bytes(bad); before = r.alltext(page()); poll()
    ok("a damaged file (half written) is ignored: the room stays", r.alltext(page()) == before)
    r.gesture(2); lay(); ok("back goes from the room to the list", r.root() == root and r.text(r.children(root)[0]) == "Chats", r.alltext(root)[:2])
    r.click([c for c in r.children(page()) if r.alltext(c)[0] == "나와의 채팅"][0])
    ok("a room the phone cannot answer: Can't send, and why", r.alltext(page())[-2:] == ["Can't send", "Wait for a new message"], r.alltext(page()))
    r.calls.clear(); r.click(pill("Can't send")[0]); ok("... a tap only buzzes", ed() is None and ("motor", 4, 1) in r.calls, r.calls)
    r.gesture(2); lay(); r.click(r.children(page())[1]); lay()
    r.click([c for c in r.children(page()) if r.alltext(c) == ["밥 먹었니"]][0]); ok("in a room of two the tap opens the keyboard empty", ed() is not None and typed() == "", ed() and typed())
    r.gesture(2); r.gesture(2); lay(); r.click([c for c in r.children(page()) if r.alltext(c)[0] == "나와의 채팅"][0]); lay()
    r.gesture(2); lay(); r.click(r.children(page())[1])
    for t in ("가", "나", "다", "라"):
        r.click(pill("Chat")[0]); press({"가": "ㄱ", "나": "ㄴ", "다": "ㄷ", "라": "ㄹ"}[t], "ㅏ"); r.click(btn("Send"))
    ok("four replies wait in the outbox (ids 2..5, above the ack)", [x[0] for x in C.decode_out(r.files[C.OUT_PATH])] == [2, 3, 4, 5], C.decode_out(r.files[C.OUT_PATH]))
    r.click(pill("Chat")[0]); press("ㅁ", "ㅏ"); r.calls.clear(); r.click(btn("Send"))
    ok("a fifth is refused while the phone has not been by: a buzz, the keyboard stays", ed() is not None and ("motor", 4, 1) in r.calls and len(C.decode_out(r.files[C.OUT_PATH])) == 4)
    r.gesture(2); ok("back closes the keyboard without sending", ed() is None and len(C.decode_out(r.files[C.OUT_PATH])) == 4)
    r.gesture(2); r.gesture(2); ok("back from the list leaves the app", r.root() is None)
    r.files[C.IN_PATH] = C.encode_in(rooms, seq=4, ack=1); root = open_app(); lay()
    ok("opened again: the phone's file is read at once", [r.alltext(c)[0] for c in r.children(page())] == ["등산 모임", "엄마", "나와의 채팅"], [r.alltext(c) for c in r.children(page())])
    r.click(r.children(page())[1]); lay()
    ok("... and the outbox: the four replies still wait in their room", r.alltext(page()).count("Sending...") == 4, r.alltext(page()))
    print("%d/%d passed" % (sum(res), len(res))); return 0 if all(res) else 1


if __name__ == "__main__": sys.exit(main())
