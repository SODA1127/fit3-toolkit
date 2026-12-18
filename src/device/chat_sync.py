# SPDX-License-Identifier: Apache-2.0
"""chat_sync.py: the phone's side of the Chat app's two files (src/device/chatfile.py, src/watch/chat.h). **The third tool that writes to the watch**: it writes /user/chatin.bin and nothing else,
and reads /user/chatout.bin.

    sync(connect, j, rooms, seq, ack) -> [(id, room key, text), ...]

One session writes the rooms (encode_in), a second one, after the pause the watch needs between sessions, reads the replies typed on the watch. The Android app calls it after a new message
notification and, for a while after one, every 15 s to fetch replies (android/.../ChatSync.kt). The caller sends the replies, then calls sync() again with ack = the highest id it handled."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
try: import f3_link as L, f3_flash as F, chatfile as C
except ImportError: sys.path.insert(0, HERE); import f3_link as L, f3_flash as F, chatfile as C

GAP = 2.2                                         # seconds between two sessions (docs/protocol.md)


def write_in(link, data, trace=None, app="chat"):
    """the only write of this tool: the rooms file of the Chat app, or of the Agent app"""
    C.decode_in(data)                                                    # refuses anything that is not a chatin.bin
    F.write_file(link, data, C.PATHS[app][0], trace=trace)


def read_out(link, app="chat"):
    data = L.read_raw(link, C.PATHS[app][1], limit=4096)
    return [] if data is None else C.decode_out(data)


def session(connect, j, name, fn):
    j.trace("chat session %s: connecting" % name); link = connect(); j.trace("chat session %s: connected" % name)
    try: return fn(link)
    finally: link.close(); j.trace("chat session %s: closed" % name)


def sync(connect, j, rooms, seq, ack, write=True, pause=F.pause, app="chat"):
    """writes the rooms (unless write is False: only the replies are wanted), then reads the replies; the ones at or below `ack` are left out (the watch drops them at its next read)"""
    if write:
        data = C.encode_in(rooms, seq, ack)
        session(connect, j, "write", lambda link: write_in(link, data, trace=j.trace, app=app))
        j.trace("wrote %s: %d rooms, %d bytes, seq %d, ack %d" % (C.PATHS[app][0], len(rooms), len(data), seq, ack)); pause(GAP)
    out = [x for x in session(connect, j, "read", lambda link: read_out(link, app)) if x[0] > ack]
    j.trace("read %s: %d new replies" % (C.PATHS[app][1], len(out)))                    # counts only: the texts are private
    return out
