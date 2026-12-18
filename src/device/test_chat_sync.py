# SPDX-License-Identifier: Apache-2.0
"""Tests of chat_sync.py against the mock watch (mock_watch.py). No hardware. python3 -I src/device/test_chat_sync.py"""
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import f3_link as L, f3_flash as F, chat_sync as S, chatfile as C
from mock_watch import Watch
F.pause = lambda s: None; L.time.sleep = lambda s: None
res = []
def ok(name, cond, obs=""): res.append(bool(cond)); print("%s %s %s" % ("PASS" if cond else "FAIL", name, "" if cond else obs))
j = F.Journal(None, say=lambda m: None)
ROOMS = [{"key": 7, "title": "엄마", "can_reply": True, "messages": [{"who": "them", "sender": "엄마", "text": "밥 먹었니", "minute": 600}]}]
w = Watch(); out = S.sync(w.connect, j, ROOMS, 1, 0, pause=lambda s: None)
ok("a sync writes chatin.bin (only that path) and reads the outbox; no outbox yet: no replies", out == [] and w.paths == {C.IN_PATH} and C.decode_in(w.fs[C.IN_PATH])["rooms"][0]["title"] == "엄마" and w.connections == 2, (out, w.paths))
reply = lambda *e: struct.pack("<IHH", C.OUT_MAGIC, len(e), 8 + sum(10 + len(t.encode()) for _, _, t in e)) + b"".join(struct.pack("<IIH", i, k, len(t.encode())) + t.encode() for i, k, t in e)
w.fs[C.OUT_PATH] = reply((3, 7, "응"), (4, 7, "먹었어"))
ok("the replies typed on the watch come back", S.sync(w.connect, j, ROOMS, 2, 0, pause=lambda s: None) == [(3, 7, "응"), (4, 7, "먹었어")])
ok("those at or below the ack are left out", S.sync(w.connect, j, ROOMS, 3, 3, pause=lambda s: None) == [(4, 7, "먹었어")] and C.decode_in(w.fs[C.IN_PATH])["ack"] == 3)
n = w.connections; ok("write=False only reads (one session, nothing written)", S.sync(w.connect, j, ROOMS, 3, 4, write=False) == [] and w.connections == n + 1)
w.fs[C.OUT_PATH] = b"garbage"; ok("a damaged outbox reads as no replies", S.sync(w.connect, j, ROOMS, 4, 4, write=False) == [])
try: S.write_in(w.connect(), b"not a chat file"); ok("write_in refuses what is not a chatin.bin", False)
except Exception: ok("write_in refuses what is not a chatin.bin", True)
w = Watch(); w.fs[C.AGENT_OUT] = w.fs.get(C.OUT_PATH, b"")
out = S.sync(w.connect, j, ROOMS, 1, 0, pause=lambda s: None, app="agent")
ok("the Agent app: its own two files, the chat files untouched", w.paths == {C.AGENT_IN} and C.decode_in(w.fs[C.AGENT_IN])["rooms"][0]["title"] == "엄마" and C.IN_PATH not in w.fs, (w.paths, sorted(w.fs)))
w = Watch("refuse")
try: S.sync(w.connect, j, ROOMS, 1, 0, pause=lambda s: None); ok("a watch that refuses the write raises", False)
except L.Error: ok("a watch that refuses the write raises", True)
print("%d/%d passed" % (sum(res), len(res))); sys.exit(0 if all(res) else 1)
