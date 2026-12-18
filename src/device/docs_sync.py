# SPDX-License-Identifier: Apache-2.0
"""docs_sync.py: the phone's side of the Docs app (src/device/docsfile.py, src/watch/docs.h). It writes /user/doc0.txt .. doc7.txt and /user/docs.bin, and nothing else.

    sync(connect, j, docs, seq, write_slots, shown=()) -> the last seq written
        docs: [{"slot", "kind", "size", "title", "path", "images"}]: the documents the watch should list (`path`: the text on the phone, UTF-8; `images`: the paths of
        its images on the phone, already DIM1 files);
        write_slots: the slots whose text the watch does not have yet. Their files are written first, one session each, then the index.
        shown: the slots the watch's index names now. A slot to write that it names (another document, taken off) is taken off the watch's list first.

The phone writes a new document into a slot the watch's index does not name (Docs.kt), so the document the reader has open is never changed under it."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
try: import f3_flash as F, docsfile as D
except ImportError: sys.path.insert(0, HERE); import f3_flash as F, docsfile as D

GAP = 2.2                                         # seconds between two sessions (docs/protocol.md)


def session(connect, j, name, fn):
    j.trace("docs session %s: connecting" % name); link = connect()
    try: return fn(link)
    finally: link.close(); j.trace("docs session %s: closed" % name)


def sync(connect, j, docs, seq, write_slots, shown=(), pause=F.pause):
    index = D.encode_index(docs, seq); D.decode_index(index)                            # refuses what is not a docs.bin
    by_slot = {d["slot"]: d for d in docs}
    if set(write_slots) & set(shown):                                                   # never rewrite a document the watch lists
        keep = [d for d in docs if d["slot"] not in write_slots]
        session(connect, j, "index", lambda link: F.write_file(link, D.encode_index(keep, seq), D.INDEX, trace=j.trace)); pause(GAP)
        seq += 1; index = D.encode_index(docs, seq)
    for slot in sorted(set(write_slots)):
        d = by_slot.get(slot)
        if d is None: continue
        with open(d["path"], "rb") as f: data = f.read()
        if len(data) != d["size"] or len(data) > D.MAX_DOC: raise ValueError("document %d: %d bytes, not %d" % (slot, len(data), d["size"]))
        session(connect, j, "doc%d" % slot, lambda link: F.write_file(link, data, D.doc_path(slot), trace=j.trace)); pause(GAP)
        for n, ip in enumerate((d.get("images") or [])[:D.MAX_IMAGES], 1):
            with open(ip, "rb") as f: img = f.read()
            if img[:4] != D.MAGIC_IMG: raise ValueError("document %d, image %d: not a DIM1 file" % (slot, n))
            session(connect, j, "image", lambda link: F.write_file(link, img, D.img_path(slot, n), trace=j.trace)); pause(GAP)
            zp = (d.get("zooms") or [])[n - 1] if n <= len(d.get("zooms") or []) else ""
            if zp:                                                              # the same image at twice the size, for the zoom
                with open(zp, "rb") as f: z = f.read()
                if z[:4] != D.MAGIC_IMG: raise ValueError("document %d, image %d: not a DIM1 file" % (slot, n))
                session(connect, j, "zoom", lambda link: F.write_file(link, z, D.zoom_path(slot, n), trace=j.trace)); pause(GAP)
    session(connect, j, "index", lambda link: F.write_file(link, index, D.INDEX, trace=j.trace))
    j.trace("wrote %s: %d documents, seq %d" % (D.INDEX, len(docs), seq))                # titles and texts stay out of the log
    return seq
