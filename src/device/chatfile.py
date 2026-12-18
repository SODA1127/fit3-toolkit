# SPDX-License-Identifier: Apache-2.0
"""chatfile.py: the files of the Chat app on the watch (src/watch/chat.h has the layout): chatin.bin, which the phone writes, and chatout.bin, the replies typed on the watch.

encode_in(rooms, seq, ack) -> bytes   rooms: a list of dicts, newest first:
    {"key": int, "title": str, "group": bool, "can_reply": bool, "self": bool, "unread": int,
     "messages": [{"who": "them" | "me" | "failed", "sender": str, "text": str, "minute": int (0..1439) or None}, ...]}   (oldest first)
decode_out(data) -> [(id, room key, text), ...]

The file is kept under LIMIT bytes: long texts are cut (at a character), then the oldest messages and the oldest rooms go. Text is cleaned for the watch's fonts (clean())."""
import struct

IN_MAGIC, OUT_MAGIC = 0x31494843, 0x314F4843
IN_PATH, OUT_PATH = "/user/chatin.bin", "/user/chatout.bin"
AGENT_IN, AGENT_OUT = "/user/agentin.bin", "/user/agentout.bin"          # the Agent app (src/watch/apps/agent.c): the same formats
PATHS = {"chat": (IN_PATH, OUT_PATH), "agent": (AGENT_IN, AGENT_OUT)}
LIMIT = 12000                                     # well under the watch's CH_IN_MAX (16384): the app keeps the file in RAM
MAX_ROOMS, MAX_MSGS, MAX_TEXT, MAX_TITLE, MAX_SENDER = 12, 15, 300, 60, 30
WHO = {"them": 0, "me": 1, "failed": 2}
GROUP, REPLY, SELF = 1, 2, 4


def _emoji_base(c):
    o = ord(c)
    return 0x1F000 <= o <= 0x1FAF7 or 0x2600 <= o <= 0x27D0


def clean(text):
    """the text as the watch can draw it: the firmware's emoji font has single emoji (U+1F000..1FAF7, U+2600..27D0) and no sequences, so the variation selectors (FE0E/FE0F), the skin tones
    (1F3FB..1F3FF) and the joiners (200D) go, keeping the first emoji of a sequence; line breaks stay, other control characters become spaces"""
    out = []; skip = False
    for c in text:
        o = ord(c)
        if o in (0xFE0E, 0xFE0F) or 0x1F3FB <= o <= 0x1F3FF: continue
        if o == 0x200D: skip = True; continue
        if skip: skip = False; continue                # the emoji after a joiner: the sequence keeps its first one
        if 0xE0020 <= o <= 0xE007F: continue           # tag characters (flags of regions)
        if o < 0x20 and c != "\n": c = " "
        out.append(c)
    return "".join(out)


def _cut(s, n):
    """s as UTF-8, at most n bytes, cut at a character (with "…" when cut)"""
    b = s.encode("utf-8")
    if len(b) <= n: return b
    b = b[:n - 3]
    while b and (b[-1] & 0xC0) == 0x80: b = b[:-1]
    if b and b[-1] >= 0xC0: b = b[:-1]
    return b + "…".encode("utf-8")


def _room_bytes(r, msgs):
    flags = (GROUP if r.get("group") else 0) | (REPLY if r.get("can_reply") else 0) | (SELF if r.get("self") else 0)
    title = _cut(clean(r.get("title") or ""), MAX_TITLE)
    out = struct.pack("<IBBBB", r["key"] & 0xFFFFFFFF, flags, min(int(r.get("unread") or 0), 255), len(msgs), len(title)) + title
    for m in msgs:
        sender = _cut(clean(m.get("sender") or ""), MAX_SENDER); text = _cut(clean(m.get("text") or ""), MAX_TEXT)
        minute = m.get("minute"); minute = 0xFFFF if minute is None else int(minute) % 1440
        out += struct.pack("<BBHH", WHO[m.get("who", "them")], len(sender), len(text), minute) + sender + text
    return out


def encode_in(rooms, seq, ack, limit=LIMIT):
    rooms = [dict(r, messages=list(r.get("messages") or [])[-MAX_MSGS:]) for r in rooms[:MAX_ROOMS]]
    while True:
        body = b"".join(_room_bytes(r, r["messages"]) for r in rooms)
        if 20 + len(body) <= limit or not rooms: break
        big = max(rooms, key=lambda r: len(r["messages"]))      # the room with the most messages gives up its oldest; once all have one, the oldest room goes
        if len(big["messages"]) > 1: big["messages"].pop(0)
        else: rooms.pop()
    n = 20 + len(body)
    return struct.pack("<IIIHHB3x", IN_MAGIC, seq & 0xFFFFFFFF, ack & 0xFFFFFFFF, n, sum(body) & 0xFFFF, len(rooms)) + body


def decode_in(data):
    """the rooms of a chatin.bin (for tests and the phone's own check)"""
    magic, seq, ack, n, s, count = struct.unpack_from("<IIIHHB", data)
    if magic != IN_MAGIC or n != len(data) or sum(data[20:]) & 0xFFFF != s: raise ValueError("not a chatin.bin")
    p = 20; rooms = []
    for _ in range(count):
        key, flags, unread, nmsg, tl = struct.unpack_from("<IBBBB", data, p); p += 8
        r = {"key": key, "group": bool(flags & GROUP), "can_reply": bool(flags & REPLY), "self": bool(flags & SELF), "unread": unread,
             "title": data[p:p + tl].decode("utf-8"), "messages": []}; p += tl
        for _ in range(nmsg):
            who, sl, tl2, minute = struct.unpack_from("<BBHH", data, p); p += 6
            r["messages"].append({"who": {v: k for k, v in WHO.items()}[who], "sender": data[p:p + sl].decode("utf-8"), "text": data[p + sl:p + sl + tl2].decode("utf-8"),
                                  "minute": None if minute == 0xFFFF else minute}); p += sl + tl2
        rooms.append(r)
    if p != n: raise ValueError("trailing bytes")
    return {"seq": seq, "ack": ack, "rooms": rooms}


def decode_out(data):
    """the replies in a chatout.bin; [] for a missing or damaged file"""
    if len(data) < 8: return []
    magic, count, n = struct.unpack_from("<IHH", data)
    if magic != OUT_MAGIC or n != len(data): return []
    out = []; p = 8
    for _ in range(count):
        if p + 10 > n: return []
        rid, key, tl = struct.unpack_from("<IIH", data, p); p += 10
        if p + tl > n: return []
        out.append((rid, key, data[p:p + tl].decode("utf-8", "replace"))); p += tl
    return out if p == n else []


def room_key(tag):
    """a room's 32-bit key from the notification's tag (KakaoTalk: the chat id): FNV-1a of the text"""
    h = 0x811C9DC5
    for b in str(tag).encode("utf-8"): h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return h or 1
