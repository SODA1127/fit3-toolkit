# SPDX-License-Identifier: Apache-2.0
"""build_f3x.py: C source of an app -> an installable .f3x file.

    python3 -I src/f3x/build_f3x.py src/watch/apps/counter.c local/f3x/counter.f3x [--name "Counter"] [--icon-kind counter | --icon my64x64.png]   (the icon defaults to the drawn kind named like the source file: counter.c -> counter)
    python3 -I src/f3x/build_f3x.py --check local/f3x/counter.f3x          # validate a file and show what is in it
    python3 -I src/f3x/build_f3x.py src/watch/apps/memo.c local/f3x/memo.f3x --kb-lang ko,en   # an app with the keyboard (kbcore.h): its font and layouts go into the file

The source must include "ui.h" and export the app with APP_EXPORT (docs/f3x.md). The name defaults to the one in APP_EXPORT; the icon is one of the drawn kinds (src/assets/mkicon.py) or a 64 x 64
PNG with transparency (reduced to 15 colours + transparent). An app that includes kbcore.h gets the keyboard of the replies: the layouts of --kb-lang and their font (Roboto, and a
Korean font for ko; --kb-font, --kb-font-ko or F3_KB_FONT, F3_KB_FONT_KO, else the installed fonts). Nothing is sent to a watch: src/device/f3x_install.py does that."""
import argparse, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import f3x, mkicon, gen


def png_icon(path):
    import numpy as np
    from PIL import Image
    im = Image.open(path).convert("RGBA")
    if im.size != (64, 64): raise f3x.Error("the icon must be 64 x 64 pixels, it is %d x %d" % im.size)
    a = np.asarray(im).astype(int); return mkicon.encode_indexed4(a[..., :3], a[..., 3])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); ap.add_argument("source"); ap.add_argument("out", nargs="?")
    ap.add_argument("--name"); g = ap.add_mutually_exclusive_group(); g.add_argument("--icon-kind", choices=sorted(mkicon.KINDS)); g.add_argument("--icon", help="64 x 64 PNG")
    ap.add_argument("--check", action="store_true", help="source is a .f3x file: validate it and print its content")
    ap.add_argument("--kb-lang", default="en", help="for an app with the keyboard: its layouts, comma separated, the first is the fallback (default en)")
    ap.add_argument("--kb-font", help="a Roboto TTF for the keyboard"); ap.add_argument("--kb-font-ko", help="a Korean font for the jamo of the ko layout")
    a = ap.parse_args(argv)
    try:
        if a.check:
            d = f3x.parse(open(a.source, "rb").read()); print("%s: name %r, image %d bytes, %d relocations, app struct at +%#x, icon ok" % (a.source, d["name"], len(d["image"]), len(d["relocs"]), d["app_off"])); return 0
        if not a.out: ap.error("out is required")
        name = a.name or f3x.default_name(a.source); stem = os.path.splitext(os.path.basename(a.source))[0]
        if not name: ap.error("no --name and no APP_EXPORT with a name found")
        wd = tempfile.mkdtemp(prefix="f3x_")
        kb = {}
        if '"kbcore.h"' in open(a.source, encoding="utf-8").read():
            import kblang
            langs = [x.strip() for x in a.kb_lang.split(",") if x.strip()]
            if not langs or any(x not in kblang.LANGS for x in langs): ap.error("--kb-lang: choose from " + ", ".join(kblang.LANGS))
            ttf, ko = gen.kb_fonts(langs, a.kb_font, a.kb_font_ko); kb = dict(kb_ttf=ttf, kb_langs=langs, kb_ttf_ko=ko)
        image, off, rel = f3x.compile_app(a.source, wd, [gen.generate(list(gen.APPS), False, os.path.join(wd, "gen"), **kb)])
        icon = png_icon(a.icon) if a.icon else mkicon.encode_indexed4(*mkicon.draw(a.icon_kind or (stem if stem in mkicon.KINDS else "hub"), 64))
        data = f3x.pack(name, image, off, rel, icon); os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True); open(a.out, "wb").write(data)
        print("wrote %s: %r, %d bytes (image %d, %d relocations)" % (a.out, name, len(data), len(image), len(rel))); return 0
    except f3x.Error as e:
        print("error:", e, file=sys.stderr); return 1


if __name__ == "__main__": sys.exit(main())
