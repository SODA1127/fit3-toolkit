# SPDX-License-Identifier: Apache-2.0
"""docsfile.py: the Docs app's files (src/watch/docs.h): the index /user/docs.bin and the documents /user/doc0.txt .. doc7.txt, and Markdown as plain text for the watch.

    encode_index(docs, seq) -> bytes         docs: [{"slot", "kind", "size", "title"}]
    decode_index(data) -> {"seq", "docs"}
    md_text(markdown) -> str                 headings, lists, quotes, code, links, emphasis as plain text
    fit(text) -> bytes                       UTF-8, cut to MAX_DOC at a character
    img_encode(w, h, gray) -> bytes          an image for the watch: 16 greys, dithered (gray: w * h bytes, 0 black .. 255 white)
    img_pack(w, h, palette, idx) -> bytes    an image for the watch from 16 colours (48 bytes R, G, B) and a colour number a pixel (w * h bytes, 0..15): the phone chooses them

A document's images are /user/di<slot>_<n>.bin (n from 1), each "DIM1", u16 w, u16 h, then LV_IMG_CF_INDEXED_4BIT: 16 palette entries (B, G, R, A), 4 bits a pixel,
the left one in the high nibble, rows padded to a byte. The text marks where each is with a line "[image n]" or "[image n: alt]"; the index keeps their count.
/user/dz<slot>_<n>.bin, when there is one, is the same image at twice the size (at most 472 x 600), for the watch's zoom: it reads only the part it shows."""
import re, struct

MAGIC = b"DOX1"
INDEX = "/user/docs.bin"
MAX_DOCS, MAX_TITLE, MAX_DOC = 8, 60, 64 * 1024
MAX_IMAGES, IMG_W, IMG_H = 8, 236, 300                  # 236 x 300 at 4 bits: 35 kB, the most the watch is asked to hold at once
ZOOM_W, ZOOM_H = 2 * IMG_W, 2 * IMG_H
KINDS = {"text": 0, "md": 1, "pdf": 2, "mdx": 3}                # mdx: md_blocks
CUT_NOTE = "\n\n[... the rest did not fit on the watch]"


def doc_path(slot):
    if not 0 <= int(slot) < MAX_DOCS: raise ValueError("slot %r" % slot)
    return "/user/doc%d.txt" % int(slot)


def img_path(slot, n):
    doc_path(slot)
    if not 1 <= int(n) <= MAX_IMAGES: raise ValueError("image %r" % n)
    return "/user/di%d_%d.bin" % (int(slot), int(n))


def zoom_path(slot, n):
    return img_path(slot, n).replace("/di", "/dz")


def img_pack(w, h, palette, idx, zoom=False):
    mw, mh = (ZOOM_W, ZOOM_H) if zoom else (IMG_W, IMG_H)
    if not (0 < w <= mw and 0 < h <= mh) or len(idx) != w * h or len(palette) != 48: raise ValueError("image %d x %d" % (w, h))
    stride = (w + 1) // 2; px = bytearray(stride * h)
    for y in range(h):
        row = idx[y * w:(y + 1) * w]; o = y * stride
        for x in range(0, w - 1, 2): px[o + x // 2] = (row[x] & 15) << 4 | (row[x + 1] & 15)
        if w & 1: px[o + w // 2] = (row[w - 1] & 15) << 4
    pal = b"".join(bytes((palette[3 * i + 2], palette[3 * i + 1], palette[3 * i], 255)) for i in range(16))      # B, G, R, A
    return MAGIC_IMG + struct.pack("<HH", w, h) + pal + bytes(px)


def img_encode(w, h, gray):
    """w x h greys (bytes or a list, 0..255) as a DIM1 file: 16 levels with Floyd-Steinberg dithering, so a photo keeps its shading"""
    if not (0 < w <= IMG_W and 0 < h <= IMG_H) or len(gray) != w * h: raise ValueError("image %d x %d" % (w, h))
    err = [float(v) for v in gray]; stride = (w + 1) // 2; px = bytearray(stride * h)
    for y in range(h):
        row = y * w
        for x in range(w):
            v = err[row + x]; q = 0 if v <= 0 else 15 if v >= 255 else int(v * 15 / 255 + 0.5); e = v - q * 17
            if x + 1 < w: err[row + x + 1] += e * 7 / 16
            if y + 1 < h:
                if x: err[row + w + x - 1] += e * 3 / 16
                err[row + w + x] += e * 5 / 16
                if x + 1 < w: err[row + w + x + 1] += e / 16
            px[y * stride + x // 2] |= q << (4 if x % 2 == 0 else 0)
    pal = b"".join(bytes((g * 17, g * 17, g * 17, 255)) for g in range(16))
    return MAGIC_IMG + struct.pack("<HH", w, h) + pal + bytes(px)


MAGIC_IMG = b"DIM1"


def _cut(b, n):
    if len(b) <= n: return b
    while n and (b[n] & 0xC0) == 0x80: n -= 1
    return b[:n]


def fit(text):
    b = text.encode("utf-8")
    if len(b) <= MAX_DOC: return b
    note = CUT_NOTE.encode("utf-8"); return _cut(b, MAX_DOC - len(note)) + note


def encode_index(docs, seq):
    if len(docs) > MAX_DOCS: raise ValueError("at most %d documents" % MAX_DOCS)
    if len({d["slot"] for d in docs}) != len(docs): raise ValueError("two documents in one slot")
    body = b""
    for d in docs:
        doc_path(d["slot"]); t = _cut((d.get("title") or "").encode("utf-8"), MAX_TITLE)
        kind = KINDS.get(d.get("kind"), 0) if isinstance(d.get("kind"), str) else int(d.get("kind") or 0) & 15
        n = min(len(d.get("images") or []) if "images" in d else int(d.get("nimg") or 0), MAX_IMAGES)          # the count in the high nibble of the kind
        body += struct.pack("<BBIB", d["slot"], kind | n << 4, int(d["size"]), len(t)) + t
    n = 16 + len(body)
    return MAGIC + struct.pack("<IHHHH", seq & 0xFFFFFFFF, len(docs), n, sum(body) & 0xFFFF, 0) + body


def decode_index(data):
    if len(data) < 16 or data[:4] != MAGIC: raise ValueError("not a docs.bin")
    seq, k, n, s, _ = struct.unpack_from("<IHHHH", data, 4)
    if n != len(data) or sum(data[16:]) & 0xFFFF != s or k > MAX_DOCS: raise ValueError("damaged docs.bin")
    p = 16; docs = []
    for _ in range(k):
        slot, kind, size, tl = struct.unpack_from("<BBIB", data, p); p += 7
        docs.append({"slot": slot, "kind": kind & 15, "nimg": kind >> 4, "size": size, "title": data[p:p + tl].decode("utf-8")}); p += tl
    if p != n: raise ValueError("damaged docs.bin")
    return {"seq": seq, "docs": docs}


_IMG = re.compile(r"!\[([^\]]*)\]\(\s*<?([^)\s>]*)>?(?:\s+[\"'][^)]*)?\)")


# md_blocks: Markdown as lines the watch draws with their style (kind "mdx" in the index, 3). A line's first bytes say what it is; the rest is its text, the inline marks
# taken out (the watch has one font):
#   "\x01" level ("1".."6") text   a heading               "\x02" depth ("0".."9") mark text   a list item: mark "-" a bullet, "x" / "o" a box ticked or not,
#   "\x03" text   a quote line                                  "#" number "." a numbered item, " " the item's text going on (no mark)
#   "\x04" text   a line of code (as it is)                  "\x05"   a rule
#   "\x06" cells  a table's first row, "\x07" cells another row: the cells parted by "\x1f", at most 6 of 120 bytes
#   text           a paragraph, one line (its source lines joined); an empty line between blocks; "[image n...]" an image's line (the watch's Image button)
# No line is over LINE_MAX bytes: a longer one goes on in more lines of the same kind, so the watch finds where a line starts in a short read back.
LINE_MAX = 600
_CTL = re.compile(r"[\x00-\x1f]")


def md_blocks(md, images=()):
    num = {u: i + 1 for i, u in enumerate(list(images)[:MAX_IMAGES])}
    inl = lambda t: _inl(t, num).replace("\t", " ")
    out = []; para = []; fence = False

    def emit(head, text, cont=None, raw=False):
        """head + text as lines: an image's own line plain, the rest cut at LINE_MAX, every line after the first with `cont`"""
        cont = head if cont is None else cont; first = True
        for seg in (text.split("\n") if not raw else [text]):
            seg = seg.replace("\x00", "")
            if not raw: seg = seg.strip()
            if not seg and not raw: continue
            if not raw and re.match(r"^\[image \d+", seg): out.append(_CTL.sub("", seg)); continue
            seg = _CTL.sub("", seg) if not raw else _CTL.sub(" ", seg)
            b = seg.encode()
            while True:
                h = (head if first else cont).encode(); room = LINE_MAX - len(h)
                if len(b) <= room: out.append((h + b).decode()); first = False; break
                k = b.rfind(b" ", room // 2, room)
                if k < 0: k = room; 
                while k and (b[k] & 0xc0) == 0x80: k -= 1
                out.append((h + b[:k]).decode()); b = b[k:].lstrip(b" ") if not raw else b[k:]; first = False

    def flush():
        if para: emit("", " ".join(para)); para.clear()

    def blank():
        flush()
        if out and out[-1] != "": out.append("")

    lines = md.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for line in lines:
        if re.match(r"^\s*(```|~~~)", line): blank(); fence = not fence; (blank() if not fence else None); continue
        if fence: emit("\x04", line.expandtabs(4).rstrip(), raw=True); continue
        if not line.strip(): blank(); continue
        if re.match(r"^\s*([-*_])(\s*\1){2,}\s*$", line): flush(); out.append("\x05"); continue
        if re.match(r"^\s*\|?\s*:?-{2,}", line) and "|" in line: continue
        m = re.match(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if m: blank(); emit("\x01%d" % len(m.group(1)), inl(m.group(2))); continue
        m = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(\[[ xX]\]\s+)?(.*)$", line)
        if m:
            flush(); d = min(9, len(m.group(1).expandtabs(4)) // 2)
            mark = ("x" if m.group(3).strip().lower() == "[x]" else "o") if m.group(3) else ("#%s." % m.group(2)[:-1][:4] if m.group(2)[0].isdigit() else "-")
            emit("\x02%d%s" % (d, mark), inl(m.group(4)) or " ", "\x02%d " % d); continue
        m = re.match(r"^\s*>\s?(.*)$", line)
        if m:
            flush(); t = inl(re.sub(r"^(>\s?)+", "", m.group(1)))
            if t.strip(): emit("\x03", t)
            else: out.append("\x03")
            continue
        if "|" in line and line.strip().startswith("|"):
            flush(); cells = [_CTL.sub("", inl(c.strip()).replace("\x00", " ").replace("\n", " ")).strip().encode()[:120].decode("utf-8", "ignore") for c in line.strip().strip("|").split("|")][:6]
            head = "\x07" if out and out[-1][:1] in ("\x06", "\x07") else "\x06"
            out.append(head + "\x1f".join(cells)); continue
        para.append(inl(line.strip()))
    flush()
    while out and out[-1] == "": out.pop()
    while out and out[0] == "": out.pop(0)
    return "\n".join(out) + "\n"


def md_images(md):
    """the addresses of the images in a Markdown text, in order, each once (none inside code fences)"""
    seen = []; fence = False
    for line in md.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if re.match(r"^\s*(```|~~~)", line): fence = not fence; continue
        if not fence:
            for m in _IMG.finditer(line):
                if m.group(2) and m.group(2) not in seen: seen.append(m.group(2))
    return seen


def md_text(md, images=()):
    """Markdown as text a small screen reads well: the structure kept with line breaks, "#" headings, "- " items and indents; the rest of the markup taken out. ASCII marks only.
    images: the addresses whose images the watch gets, image 1 first: each becomes a line "[image n: alt]" (the watch's Image button); any other image is its alt text"""
    num = {u: i + 1 for i, u in enumerate(list(images)[:MAX_IMAGES])}
    _inline = lambda s: _inl(s, num)
    out = []; fence = False
    for line in md.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if re.match(r"^\s*(```|~~~)", line): fence = not fence; continue
        if fence: out.append("  " + line); continue
        if re.match(r"^\s*([-*_])(\s*\1){2,}\s*$", line): out.append("----"); continue            # a rule
        if re.match(r"^\s*\|?\s*:?-{2,}", line) and "|" in line: continue                        # a table's separator row
        m = re.match(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if m:
            if out and out[-1] != "": out.append("")
            out.append(m.group(1) + " " + _inline(m.group(2))); continue                            # the #s stay: the watch's fonts have no symbols to spare
        m = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(\[[ xX]\]\s+)?(.*)$", line)
        if m:
            box = ("[x] " if m.group(3).strip().lower() == "[x]" else "[ ] ") if m.group(3) else ""
            mark = m.group(2) if m.group(2)[0].isdigit() else "-"
            out.append("  " * (len(m.group(1).expandtabs(4)) // 2) + mark + " " + box + _inline(m.group(4))); continue
        m = re.match(r"^\s*>\s?(.*)$", line)
        if m: out.append("> " + _inline(m.group(1))); continue
        if "|" in line and line.strip().startswith("|"):
            out.append(" | ".join(_inline(c.strip()) for c in line.strip().strip("|").split("|"))); continue
        out.append(_inline(line.strip()))
    text = re.sub(r"\n\x00 *", "\n", re.sub(r" *\x00\n", "\n", "\n".join(out))).replace("\x00", "")     # the spaces around an image's own line go
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def _inl(s, num):
    def img(m):
        n = num.get(m.group(2)); alt = m.group(1).strip()
        if not n: return "[%s]" % (alt or "image")
        return "\x00\n[image %d%s]\n\x00" % (n, (": " + alt) if alt else "")                                # a line of its own: the watch looks for it at a line's start
    s = _IMG.sub(img, s)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)                                         # a link: its text
    s = re.sub(r"<(https?://[^>]+)>", r"\1", s)
    s = re.sub(r"`([^`]*)`", r"\1", s)
    s = re.sub(r"(\*\*|__)(.+?)\1", r"\2", s); s = re.sub(r"(?<![\w*])([*_])(?!\s)(.+?)(?<!\s)\1(?![\w*])", r"\2", s)
    s = re.sub(r"~~(.+?)~~", r"\1", s)
    s = re.sub(r"<[^>]+>", "", s)                                                          # inline HTML
    return s
