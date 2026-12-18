# SPDX-License-Identifier: Apache-2.0
"""pdfimages.py: the images of a PDF, page by page, for the Docs app (the phone makes them watch images, android/.../Docs.kt).

    extract(path, outdir, max_images=8) -> [{"page", "kind", "w", "h", "cs", "bpc", "invert", "palette", "file", "alpha"}, ...]

Only the pictures placed in the PDF, not the pages: each page's image XObjects (also inside its forms), in page order, each once (a logo on every page is taken
on its first page), none smaller than MIN_SIDE pixels a side. No Pillow on the phone: pypdf undoes the PDF filters, and the phone draws the pixels.
    kind "jpeg": file holds a JPEG (DCTDecode), as it is in the PDF
    kind "raw":  file holds the samples, rows padded to a byte: cs "rgb", "gray", "cmyk" or "indexed" (palette: hex RGB triples), bpc 1, 2, 4, 8 or 16,
                 invert (a gray /Decode [1 0]); alpha, when there is one: a file of w * h bytes (an 8-bit soft mask of the same size)
Images it cannot give (JPEG 2000, JBIG2, CCITT fax, stencil masks, unusual colour spaces) are left out. to_rgb(entry) gives the RGB pixels of an entry (the same as the phone)."""
import json, os
from pypdf import PdfReader

MIN_SIDE, MAX_PIXELS = 48, 6_000_000
_SKIP = {"/JPXDecode", "/JBIG2Decode", "/CCITTFaxDecode"}


def _obj(o):
    return o.get_object() if hasattr(o, "get_object") else o


def _bytes(o):
    o = _obj(o)
    if hasattr(o, "get_data"): return o.get_data()
    if hasattr(o, "original_bytes"): return o.original_bytes
    return bytes(o)


def _cs(cs):
    """(kind, components, palette RGB bytes) of an image colour space, or None"""
    cs = _obj(cs)
    simple = {"/DeviceRGB": ("rgb", 3), "/CalRGB": ("rgb", 3), "/DeviceGray": ("gray", 1), "/CalGray": ("gray", 1), "/G": ("gray", 1), "/RGB": ("rgb", 3), "/DeviceCMYK": ("cmyk", 4), "/CMYK": ("cmyk", 4)}
    if isinstance(cs, str): return (simple[cs] + (None,)) if cs in simple else None
    if not isinstance(cs, list) or not cs: return None
    k = cs[0]
    if k in ("/CalRGB", "/CalGray"): return simple[k] + (None,)
    if k == "/ICCBased":
        n = int(_obj(cs[1]).get("/N", 3)); return {1: ("gray", 1, None), 3: ("rgb", 3, None), 4: ("cmyk", 4, None)}.get(n)
    if k in ("/Indexed", "/I"):
        base = _cs(cs[1]); hival = int(cs[2]); look = _bytes(cs[3])
        if not base or base[0] == "indexed": return None
        n = base[1]; pal = bytearray()
        for i in range(hival + 1):
            c = look[i * n:(i + 1) * n]
            if len(c) < n: c = bytes(n)
            pal += bytes(_rgb(base[0], c))
        return ("indexed", 1, bytes(pal))
    return None


def _rgb(kind, c):
    if kind == "rgb": return c[0], c[1], c[2]
    if kind == "gray": return c[0], c[0], c[0]
    k = c[3]; return tuple((255 - v) * (255 - k) // 255 for v in c[:3])          # cmyk, plainly


def _images(res, depth=0):
    """(key, image) of a resource dictionary's XObjects, forms opened up to 3 deep"""
    res = _obj(res)
    if not res or "/XObject" not in res: return
    for name, ref in _obj(res["/XObject"]).items():
        o = _obj(ref); key = getattr(ref, "idnum", None) or id(o)
        st = o.get("/Subtype")
        if st == "/Image": yield key, o
        elif st == "/Form" and depth < 3: yield from _images(o.get("/Resources"), depth + 1)


def extract(path, outdir, max_images=8):
    r = PdfReader(path, strict=False); seen = set(); out = []
    for pi, page in enumerate(r.pages):
        try: found = list(_images(page.get("/Resources")))
        except Exception: continue
        for key, o in found:
            if len(out) >= max_images: return out
            if key in seen: continue
            seen.add(key)
            try: e = _one(o, len(out) + 1, outdir)
            except Exception: e = None
            if e: e["page"] = pi + 1; out.append(e)
    return out


def _one(o, n, outdir):
    if o.get("/ImageMask"): return None
    w, h = int(o["/Width"]), int(o["/Height"])
    if min(w, h) < MIN_SIDE or w * h > MAX_PIXELS: return None
    f = _obj(o.get("/Filter")); f = [f] if isinstance(f, str) else list(f or [])
    if any(x in _SKIP for x in f): return None
    e = {"w": w, "h": h, "file": os.path.join(outdir, "pdfimg_%d.bin" % n), "alpha": ""}
    if f and f[-1] in ("/DCTDecode", "/DCT"):
        data = o.get_data(); e.update(kind="jpeg", cs="", bpc=8, invert=False, palette="")
    else:
        cs = _cs(o.get("/ColorSpace", "/DeviceGray")); bpc = int(o.get("/BitsPerComponent", 8))
        if not cs or bpc not in (1, 2, 4, 8, 16): return None
        data = o.get_data(); need = ((w * cs[1] * bpc + 7) // 8) * h
        if len(data) < need: return None
        dec = o.get("/Decode"); inv = cs[0] == "gray" and dec is not None and len(dec) >= 2 and float(dec[0]) > float(dec[1])
        e.update(kind="raw", cs=cs[0], bpc=bpc, invert=inv, palette=(cs[2] or b"").hex()); data = data[:need]
        sm = _obj(o.get("/SMask"))
        if sm is not None and hasattr(sm, "get_data") and int(sm.get("/Width", 0)) == w and int(sm.get("/Height", 0)) == h and int(sm.get("/BitsPerComponent", 8)) == 8:
            a = sm.get_data()
            if len(a) >= w * h: e["alpha"] = e["file"][:-4] + "_a.bin"; open(e["alpha"], "wb").write(a[:w * h])
    with open(e["file"], "wb") as fh: fh.write(data)
    return e


def extract_json(path, outdir, max_images=8):
    return json.dumps(extract(path, outdir, max_images))


def to_rgb(e):
    """the RGB bytes (w * h * 3) of a "raw" entry, on white where it has an alpha: what the phone does"""
    w, h, bpc = e["w"], e["h"], e["bpc"]; n = {"rgb": 3, "gray": 1, "cmyk": 4, "indexed": 1}[e["cs"]]
    data = open(e["file"], "rb").read(); alpha = open(e["alpha"], "rb").read() if e["alpha"] else None
    pal = bytes.fromhex(e["palette"]); row = (w * n * bpc + 7) // 8; mx = (1 << bpc) - 1 if bpc < 16 else 65535
    out = bytearray()
    for y in range(h):
        r = data[y * row:(y + 1) * row]
        def s(i):                                                                 # sample i of the row, raw
            if bpc == 8: return r[i]
            if bpc == 16: return r[2 * i] << 8 | r[2 * i + 1]
            b = i * bpc; return (r[b >> 3] >> (8 - bpc - (b & 7))) & mx
        for x in range(w):
            if e["cs"] == "indexed":
                k = s(x); c = tuple(pal[3 * k:3 * k + 3]) if 3 * k + 3 <= len(pal) else (0, 0, 0)
            else:
                v = [s(x * n + j) * 255 // mx for j in range(n)]
                if e["cs"] == "gray" and e["invert"]: v[0] = 255 - v[0]
                c = _rgb(e["cs"], v)
            if alpha:
                a = alpha[y * w + x]; c = tuple((v * a + 255 * (255 - a)) // 255 for v in c)
            out += bytes(c)
    return bytes(out)
