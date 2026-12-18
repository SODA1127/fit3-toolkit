# SPDX-License-Identifier: Apache-2.0
"""test_pdfimages.py: pdfimages.extract on PDFs made here: JPEG and indexed images (by Pillow), and a hand-made PDF with a Flate image with PNG predictors and a soft mask,
a 1-bit inverted gray image, an image inside a form, one image on two pages, a stencil mask, a small logo and a text-only page.

    local/venv/bin/python -I src/device/test_pdfimages.py           (needs pypdf and Pillow)"""
import io, os, sys, tempfile, zlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pdfimages as P

res = []
def ok(name, cond, obs=""): res.append(bool(cond)); print("%s %s %s" % ("PASS" if cond else "FAIL", name, "" if cond else obs))


def pdf(objs):
    """a PDF from object bodies (bytes), object 1 the catalog"""
    out = bytearray(b"%PDF-1.5\n"); offs = []
    for i, b in enumerate(objs, 1): offs.append(len(out)); out += b"%d 0 obj\n" % i + b + b"\nendobj\n"
    x = len(out); out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x); return bytes(out)


def stream(d, body): return b"<< " + d + b" /Length %d >>\nstream\n" % len(body) + body + b"\nendstream"


def main():
    from PIL import Image
    wd = tempfile.mkdtemp(prefix="t_pdfimg_")
    # 1. Pillow: a photo (JPEG), a paletted picture (indexed), a 20 x 20 icon
    photo = Image.new("RGB", (300, 200)); photo.putdata([(x % 256, y, 128) for y in range(200) for x in range(300)])
    pal = Image.new("P", (200, 150)); pal.putpalette([0, 0, 0, 255, 0, 0, 0, 255, 0, 0, 0, 255] + [0] * 756); pal.putdata([(x // 50) % 4 for y in range(150) for x in range(200)])
    icon = Image.new("RGB", (20, 20), (9, 9, 9))
    p1 = os.path.join(wd, "a.pdf"); photo.save(p1, save_all=True, append_images=[pal, icon])
    od = os.path.join(wd, "o1"); os.mkdir(od); e = P.extract(p1, od)
    ok("Pillow's PDF: the photo and the paletted picture, the icon left out", [(x["page"], x["kind"], x["w"], x["h"]) for x in e] == [(1, "jpeg", 300, 200), (2, "raw", 200, 150)], e)
    ok("... the photo is the JPEG itself", open(e[0]["file"], "rb").read()[:2] == b"\xff\xd8")
    if len(e) > 1:
        rgb = P.to_rgb(e[1]); ok("... the paletted one: indexed, its colours", e[1]["cs"] == "indexed" and rgb[:3] == b"\0\0\0" and rgb[3 * 60:3 * 61] == b"\xff\0\0" and rgb[3 * 199:3 * 200] == b"\0\0\xff", (e[1]["cs"], rgb[:12].hex()))
    # 2. by hand
    w, h = 64, 50; px = [bytes(((x * 4) % 256, (y * 5) % 256, (x + y) % 256)) for y in range(h) for x in range(w)]
    raw = b"".join(px); rows = []
    for y in range(h):
        r = raw[y * w * 3:(y + 1) * w * 3]; prev = raw[(y - 1) * w * 3:y * w * 3] if y else bytes(w * 3)
        if y % 2: rows.append(b"\x02" + bytes((r[i] - prev[i]) & 255 for i in range(len(r))))          # Up
        else: rows.append(b"\x01" + bytes((r[i] - (r[i - 3] if i >= 3 else 0)) & 255 for i in range(len(r))))      # Sub
    alpha = bytes((255 if x < 32 else 0) for y in range(h) for x in range(w))
    bw, bh = 100, 60; bits = bytes((0b10101010 if (y // 10) % 2 else 0xff) for y in range(bh) for _ in range((bw + 7) // 8))
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R 4 0 R 5 0 R] /Count 3 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Resources << /XObject << /A 6 0 R /M 8 0 R /S 9 0 R >> >> /Contents 12 0 R >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Resources << /XObject << /F 10 0 R /A 6 0 R >> >> /Contents 12 0 R >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Resources << /Font << >> >> /Contents 12 0 R >>",
            stream(b"/Type /XObject /Subtype /Image /Width 64 /Height 50 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode /DecodeParms << /Predictor 15 /Colors 3 /Columns 64 >> /SMask 7 0 R", zlib.compress(b"".join(rows))),
            stream(b"/Type /XObject /Subtype /Image /Width 64 /Height 50 /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode", zlib.compress(alpha)),
            stream(b"/Type /XObject /Subtype /Image /Width 80 /Height 80 /ImageMask true /BitsPerComponent 1", bytes(800)),
            stream(b"/Type /XObject /Subtype /Image /Width 30 /Height 30 /ColorSpace /DeviceGray /BitsPerComponent 8", bytes(900)),
            stream(b"/Type /XObject /Subtype /Form /BBox [0 0 100 100] /Resources << /XObject << /B 11 0 R >> >>", b""),
            stream(b"/Type /XObject /Subtype /Image /Width 100 /Height 60 /ColorSpace /DeviceGray /BitsPerComponent 1 /Decode [1 0]", bits),
            stream(b"", b"q Q")]
    p2 = os.path.join(wd, "b.pdf"); open(p2, "wb").write(pdf(objs))
    od = os.path.join(wd, "o2"); os.mkdir(od); e = P.extract(p2, od)
    ok("by hand: the Flate image on page 1, the form's image on page 2; no mask, no small one, page 1's image not again on page 2", [(x["page"], x["kind"], x["w"], x["h"]) for x in e] == [(1, "raw", 64, 50), (2, "raw", 100, 60)], e)
    if len(e) == 2:
        rgb = P.to_rgb(e[0]); want = bytearray()
        for y in range(h):
            for x in range(w):
                c = px[y * w + x]; want += c if x < 32 else b"\xff\xff\xff"
        ok("... the predictors undone, the soft mask on white", rgb == bytes(want), (rgb[:9].hex(), bytes(want[:9]).hex()))
        g = P.to_rgb(e[1])
        ok("... the 1-bit image, inverted by its /Decode: a white row is black", e[1]["invert"] and g[:3] == b"\0\0\0" and g[3 * bw * 10:3 * bw * 10 + 6] == b"\0\0\0\xff\xff\xff", g[3 * bw * 10:3 * bw * 10 + 6].hex())
    od = os.path.join(wd, "o3"); os.mkdir(od); e = P.extract(p2, od, max_images=1)
    ok("at most max_images", len(e) == 1)
    print("%d/%d passed" % (sum(res), len(res))); return 0 if all(res) else 1


if __name__ == "__main__": sys.exit(main())
