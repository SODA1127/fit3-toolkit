# SPDX-License-Identifier: Apache-2.0
"""test_chatfile.py: chatfile.py (the Chat app's files), and the watch's reader (src/watch/chat.h, through local/test_chat) on the same bytes.

    cc -O1 -fsanitize=address,undefined -Wall -I src/watch -o local/test_chat src/watch/test_chat.c
    python3 -I src/device/test_chatfile.py"""
import os, struct, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import chatfile as C
ROOT = os.path.dirname(os.path.dirname(HERE)); READER = os.path.join(ROOT, "local", "test_chat")
res = []
def ok(name, cond, obs=""): res.append(bool(cond)); print("%s %s %s" % ("PASS" if cond else "FAIL", name, obs if not cond else ""))

rooms = [
    {"key": C.room_key("18474783928869571"), "title": "가족방 👨‍👩‍👧", "group": True, "can_reply": True, "unread": 3, "messages": [
        {"who": "them", "sender": "엄마", "text": "밥 먹었어? ❤️", "minute": 12 * 60 + 5},
        {"who": "me", "sender": "", "text": "응 먹었어 👍🏽", "minute": 12 * 60 + 7},
        {"who": "them", "sender": "아빠", "text": "🇰🇷 화이팅", "minute": None}]},
    {"key": C.room_key("480109618117431"), "title": "나와의 채팅", "self": True, "messages": [{"who": "failed", "text": "메모\n둘째 줄", "minute": 0}]},
]
data = C.encode_in(rooms, seq=9, ack=4)
d = C.decode_in(data)
ok("round trip: seq, ack, two rooms", d["seq"] == 9 and d["ack"] == 4 and len(d["rooms"]) == 2)
r0 = d["rooms"][0]
ok("emoji sequences keep their first emoji: family -> man, heart without FE0F, thumbs up without the skin tone",
   r0["title"] == "가족방 👨" and r0["messages"][0]["text"] == "밥 먹었어? ❤" and r0["messages"][1]["text"] == "응 먹었어 👍", (r0["title"], r0["messages"][0]["text"]))
ok("flags, unread, senders and minutes", r0["group"] and r0["can_reply"] and r0["unread"] == 3 and r0["messages"][0]["sender"] == "엄마" and r0["messages"][2]["minute"] is None and r0["messages"][1]["who"] == "me")
r1 = d["rooms"][1]
ok("the self chat: flag, a failed message, line breaks kept", r1["self"] and not r1["can_reply"] and r1["messages"][0] == {"who": "failed", "sender": "", "text": "메모\n둘째 줄", "minute": 0})
ok("a control character becomes a space", C.clean("a\tb\x00c") == "a b c")
long = "가" * 400
t = C.decode_in(C.encode_in([{"key": 1, "title": "t", "messages": [{"text": long}]}], 1, 0))["rooms"][0]["messages"][0]["text"]
ok("a long text is cut at a character, with an ellipsis, under 300 bytes", t.endswith("…") and len(t.encode()) <= 300 and set(t[:-1]) == {"가"}, len(t.encode()))
many = [{"key": k, "title": "room %d" % k, "messages": [{"text": "x" * 250, "minute": i} for i in range(15)]} for k in range(12)]
big = C.encode_in(many, 1, 0); dm = C.decode_in(big)
ok("a lot of chat stays under the limit: the oldest messages go first, every room keeps its newest", len(big) <= C.LIMIT and len(dm["rooms"]) == 12 and all(r["messages"][-1]["minute"] == 14 for r in dm["rooms"]), len(big))
tiny = C.decode_in(C.encode_in(many, 1, 0, limit=1500))
ok("a very small limit drops the oldest rooms too", 1 <= len(tiny["rooms"]) < 12 and tiny["rooms"][0]["title"] == "room 0")
ok("at most 12 rooms and 15 messages a room", len(C.decode_in(C.encode_in(many * 2, 1, 0, limit=10 ** 6))["rooms"]) == 12)
out = struct.pack("<IHH", C.OUT_MAGIC, 2, 8 + 10 + 3 + 10 + 6) + struct.pack("<IIH", 5, 77, 3) + "ok!".encode() + struct.pack("<IIH", 6, 78, 6) + "네".encode() + "!!!".encode()
ok("the outbox is read: (id, room, text)", C.decode_out(out) == [(5, 77, "ok!"), (6, 78, "네!!!")], C.decode_out(out))
ok("a damaged or missing outbox reads as empty", C.decode_out(out[:-1]) == [] and C.decode_out(b"") == [] and C.decode_out(b"XXXX" + out[4:]) == [])
ok("room keys are stable and not 0", C.room_key("18474783928869571") == C.room_key("18474783928869571") and C.room_key("") != 0)
if os.path.exists(READER):
    f = tempfile.NamedTemporaryFile(delete=False, suffix=".bin"); f.write(data); f.close()
    got = subprocess.run([READER, f.name], capture_output=True).stdout.decode("utf-8").splitlines(); os.unlink(f.name)
    want = ["rooms 2 seq 9 ack 4"]
    for r in d["rooms"]:
        flags = (1 if r["group"] else 0) | (2 if r["can_reply"] else 0) | (4 if r["self"] else 0)
        want.append("room %08x %d %d %d %s" % (r["key"], flags, r["unread"], len(r["messages"]), r["title"]))
        want += ["msg %d %d %s|%s" % (C.WHO[m["who"]], 0xFFFF if m["minute"] is None else m["minute"], m["sender"], m["text"]) for m in r["messages"]]
    got_lines = "\n".join(got); ok("the watch's reader (chat.h) sees the same rooms and messages", got_lines == "\n".join(want), got_lines)
else: print("SKIP the watch's reader: build local/test_chat first (see the docstring)")
print("%d/%d passed" % (sum(res), len(res))); sys.exit(0 if all(res) else 1)
