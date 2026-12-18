# SPDX-License-Identifier: Apache-2.0
"""make_variants.py: builds what the Android app carries instead of a firmware package: our loader in a few variants, the app-list icon and the example apps (.f3x). Only our own code ends up here;
the stock package (Samsung's) is never in the APK, the phone patches the user's copy at run time with these loaders (build_package.build).

    python3 -I android/tools/make_variants.py OUT_DIR            # needs arm-none-eabi-gcc, numpy, Pillow, a Roboto TTF (--kb-font) and a Korean font (--kb-font-ko), like src/build_firmware.py

OUT_DIR gets loader-<id>.bin, icon.bin, apps/*.f3x and manifest.json (symbols, sizes, labels)."""
import argparse, json, os, subprocess, sys, tempfile
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
SRC = os.path.join(ROOT, "src")
for d in ("", "watch", "assets", "firmware", "f3x"): sys.path.insert(0, os.path.join(SRC, d))
import build_firmware, build_package, mkicon, mkfont, kblang, build_f3x

WINDOW = 0x2b                                           # World Clock: the default entry, and the one verified on a watch
# the window ids of the entries of the app list that can be replaced (docs/details.md section 2, build_package.slot_table); the loader is compiled for one window id (WINDOW_ID), so it is built once
# per entry: the same loader build_firmware.py --slot makes, which lets the tests compare the two byte for byte. Settings (0x36) is not here: replacing it would lock you out of the watch's settings.
WINDOWS = [0x08, 0x1c, 0x22, 0x4a, 0x4e, 0x1d, 0x90, 0x4d, 0x2b, 0x47, 0x8c]
# the loader has two forms: without the reply keyboard, and with every layout. The phone chooses the layouts in use by rewriting KB_ORDER (src/watch/kblang.py) in the package it builds, so any
# subset, in any order, costs nothing extra; the first layout of the order is the fallback. The unused layouts stay in the flash (about 32 kB more than English alone, 47 of 62 kB in all).
VARIANTS = [("plain", "No reply keyboard", None), ("keyboard", "Reply keyboard", list(kblang.LANGS))]
# What the user picks: one entry per language, alphabetically. Several languages share a layout (the layout covers the system languages listed in kblang.LANGS), so a pick is mapped to its layout
# and the layouts go into KB_ORDER (in the order of the first pick of each).
DISPLAY = {"sq": "Albanian", "az": "Azerbaijani", "eu": "Basque", "bs": "Bosnian", "ca": "Catalan", "hr": "Croatian", "cs": "Czech", "da": "Danish", "nl": "Dutch", "en": "English", "et": "Estonian",
           "tl": "Filipino", "fi": "Finnish", "fr": "French", "gl": "Galician", "de": "German", "hu": "Hungarian", "is": "Icelandic", "in": "Indonesian", "ga": "Irish", "it": "Italian", "lv": "Latvian",
           "ko": "Korean", "lt": "Lithuanian", "ms": "Malay", "nb": "Norwegian", "pl": "Polish", "pt": "Portuguese", "ro": "Romanian", "sk": "Slovak", "sl": "Slovenian", "es": "Spanish", "sv": "Swedish", "tr": "Turkish"}


def display_languages():
    """[{id, name, layout}] sorted by name; the layout is the one of kblang.LANGS whose system languages include the language"""
    out = []
    for code, name in DISPLAY.items():
        layout = next(n for n, (_, prefixes, _, _) in kblang.LANGS.items() if code in prefixes)
        out.append({"id": code, "name": name, "layout": layout})
    assert {x["layout"] for x in out} == set(kblang.LANGS), "a layout of kblang.py has no language to pick it by"
    return sorted(out, key=lambda x: x["name"])


APPS = [("tennis", "tennis.c"), ("counter", "counter.c"), ("dice", "dice.c"), ("mars", "mars.c")]


def build(out, kb_font=None, kb_font_ko=None):
    os.makedirs(os.path.join(out, "apps"), exist_ok=True); work = tempfile.mkdtemp(prefix="fit3_variants_")
    ttf = kb_font or os.environ.get("F3_KB_FONT") or subprocess.run(["fc-match", "-f", "%{file}", "Roboto:medium"], capture_output=True, text=True).stdout
    if not ttf or not os.path.isfile(ttf): sys.exit("a Roboto TTF with the Polish letters is needed for the keyboard variants: install Roboto or pass --kb-font")
    ttf_ko = kb_font_ko or os.environ.get("F3_KB_FONT_KO") or mkfont.find_korean_font()
    if not ttf_ko or not os.path.isfile(ttf_ko): sys.exit("a Korean font is needed for the jamo of the Korean layout: install Noto Sans CJK KR (fonts-noto-cjk) or pass --kb-font-ko")
    icon = mkicon.encode(*mkicon.draw("hub")); open(os.path.join(out, "icon.bin"), "wb").write(icon)
    free = build_package.FREE_END - build_package.FREE_START; variants = []
    for vid, label, langs in VARIANTS:
        per = {}
        for win in WINDOWS:
            w = os.path.join(work, "%s-%02x" % (vid, win)); os.makedirs(w)
            loader, syms = build_firmware.make_loader(w, win, [], True, True, True, ttf if langs else None, langs or ["en"], ttf_ko if langs else None)
            name = "loader-%s-%02x.bin" % (vid, win); open(os.path.join(out, name), "wb").write(loader)
            per[win] = {"file": name, "size": len(loader), "free_used": len(loader) + 16 + len(icon) + 15,
                        "kb_order": (syms["KB_ORDER"] - build_package.FREE_START) if langs else None,
                        "world_create": syms["world_create"] | 1, "world_event": syms["world_event"] | 1,
                        "reply_page": (syms["reply_page"] | 1) if langs else None, "reply_refresh": (syms["reply_refresh"] | 1) if langs else None}
        d = per[WINDOW]      # the fields of the variant itself are those of the default entry; "windows" holds one set per entry
        variants.append({"id": vid, "label": label, "file": d["file"], "size": d["size"], "free_used": d["free_used"], "free": free, "keyboard": langs,
                         "kb_order": d["kb_order"], "layouts": langs, "languages": display_languages() if langs else None,
                         "world_create": d["world_create"], "world_event": d["world_event"], "reply_page": d["reply_page"], "reply_refresh": d["reply_refresh"],
                         "windows": {str(k): v for k, v in per.items()}})
    apps = []
    for kind, src in APPS:
        f = "apps/%s.f3x" % kind
        if build_f3x.main([os.path.join(SRC, "watch", "apps", src), os.path.join(out, f), "--icon-kind", kind]): sys.exit("building %s failed" % src)
        apps.append({"id": kind, "file": f, "size": os.path.getsize(os.path.join(out, f))})
    json.dump({"window": WINDOW, "windows": WINDOWS, "label": "Application Hub", "icon": "icon.bin", "icon_size": len(icon), "variants": variants, "apps": apps}, open(os.path.join(out, "manifest.json"), "w"), indent=1)
    print("variants:", ", ".join("%s %d B" % (v["id"], v["size"]) for v in variants), "| apps:", ", ".join(a["id"] for a in apps))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); ap.add_argument("out"); ap.add_argument("--kb-font"); ap.add_argument("--kb-font-ko"); a = ap.parse_args(); build(a.out, a.kb_font, a.kb_font_ko)
