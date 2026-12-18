# SPDX-License-Identifier: Apache-2.0
"""docsfile.py: the Docs app's files (src/watch/docs.h): the index /user/docs.bin and the documents /user/doc0.txt .. doc7.txt, and Markdown as plain text for the watch.

    encode_index(docs, seq) -> bytes         docs: [{"slot", "kind", "size", "title"}]
    decode_index(data) -> {"seq", "docs"}
    md_text(markdown) -> str                 headings, lists, quotes, code, links, emphasis as plain text
    fit(text) -> bytes                       UTF-8, cut to MAX_DOC at a character"""
import re, struct

MAGIC = b"DOX1"
INDEX = "/user/docs.bin"
MAX_DOCS, MAX_TITLE, MAX_DOC = 8, 60, 64 * 1024
KINDS = {"text": 0, "md": 1, "pdf": 2}
CUT_NOTE = "\n\n[... the rest did not fit on the watch]"


def doc_path(slot):
    if not 0 <= int(slot) < MAX_DOCS: raise ValueError("slot %r" % slot)
    return "/user/doc%d.txt" % int(slot)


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
        body += struct.pack("<BBIB", d["slot"], KINDS.get(d.get("kind"), 0) if isinstance(d.get("kind"), str) else int(d.get("kind") or 0), int(d["size"]), len(t)) + t
    n = 16 + len(body)
    return MAGIC + struct.pack("<IHHHH", seq & 0xFFFFFFFF, len(docs), n, sum(body) & 0xFFFF, 0) + body


def decode_index(data):
    if len(data) < 16 or data[:4] != MAGIC: raise ValueError("not a docs.bin")
    seq, k, n, s, _ = struct.unpack_from("<IHHHH", data, 4)
    if n != len(data) or sum(data[16:]) & 0xFFFF != s or k > MAX_DOCS: raise ValueError("damaged docs.bin")
    p = 16; docs = []
    for _ in range(k):
        slot, kind, size, tl = struct.unpack_from("<BBIB", data, p); p += 7
        docs.append({"slot": slot, "kind": kind, "size": size, "title": data[p:p + tl].decode("utf-8")}); p += tl
    if p != n: raise ValueError("damaged docs.bin")
    return {"seq": seq, "docs": docs}


def md_text(md):
    """Markdown as text a small screen reads well: the structure kept with line breaks, "#" headings, "- " items and indents; the rest of the markup taken out. ASCII marks only"""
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
    text = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def _inline(s):
    s = re.sub(r"!\[([^\]]*)\]\([^)]*\)", lambda m: "[%s]" % (m.group(1) or "image"), s)    # an image: its alt text
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)                                         # a link: its text
    s = re.sub(r"<(https?://[^>]+)>", r"\1", s)
    s = re.sub(r"`([^`]*)`", r"\1", s)
    s = re.sub(r"(\*\*|__)(.+?)\1", r"\2", s); s = re.sub(r"(?<![\w*])([*_])(?!\s)(.+?)(?<!\s)\1(?![\w*])", r"\2", s)
    s = re.sub(r"~~(.+?)~~", r"\1", s)
    s = re.sub(r"<[^>]+>", "", s)                                                          # inline HTML
    return s
