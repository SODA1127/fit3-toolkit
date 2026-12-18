# SPDX-License-Identifier: Apache-2.0
"""PC test of f3_android.py with a fake Kotlin socket (a socketpair to the mock watch): proves the adapter speaks the protocol. python3 -I android/tests/test_f3_android.py"""
import os, sys, socket, threading, tempfile, random, hashlib
HERE = os.path.dirname(os.path.abspath(__file__)); SRC = os.path.join(HERE, "..", "..", "src"); PY = os.path.join(HERE, "..", "app", "src", "main", "python")
for d in ("device", "f3x", "firmware", "assets"): sys.path.insert(0, os.path.join(SRC, d))
sys.path.insert(0, PY)
import f3_android as A, f3_link as L, f3_flash as F, f3x_install as I
from mock_watch import Watch
F.pause = lambda s: None; L.time.sleep = lambda s: None
class FakeBt:                      # what BtSocket (Kotlin) offers: write / read(max, ms) -> None on timeout, empty on EOF
    def __init__(self, w): self.w = w; self.s = None
    def connect(self, addr, ch):
        assert (addr, ch) == ("00:11:22:33:44:55", 29); a, b = socket.socketpair(); threading.Thread(target=self.w.serve, args=(b,), daemon=True).start(); self.s = a
    def write(self, d): self.s.sendall(d)
    def read(self, n, ms):
        self.s.settimeout(ms / 1000)
        try: return self.s.recv(n)
        except socket.timeout: return None
    def close(self): self.s.close()
class Adapter:
    def __init__(self, w): self.w = w
    def newSocket(self): return FakeBt(self.w)
class Sink:
    def __init__(self): self.lines = []; self.prog = []
    def line(self, m): self.lines.append(m)
    def progress(self, l, d, t): self.prog.append((l, d, t))
n = 0
def check(c, what):
    global n
    if not c: sys.exit("FAIL: " + what)
    n += 1; print("  ok  ", what)
w = Watch(); ad = Adapter(w); sink = Sink(); logs = tempfile.mkdtemp(); addr = "00:11:22:33:44:55"
check(A.list_slots(addr, ad, sink, logs) == [""] * 16, "list_slots through the adapter")
w.fs["/user/hub/a02.f3x"] = I.TOMBSTONE; A.remove(addr, ad, 2, sink, logs); check(w.fs["/user/hub/a02.f3x"] == I.TOMBSTONE and any(f.startswith("f3x_install-") for f in os.listdir(logs)), "remove through the adapter, with a log in the app folder")
random.seed(3); pkg = bytes(random.getrandbits(8) for _ in range(90000)); F.check_package = lambda p: (pkg, hashlib.sha256(pkg).hexdigest())
A.flash(addr, ad, "x.bin", True, False, sink, logs); check(w.fs[F.OTA_PATH] == pkg and ("read-back", 90000, 90000) in sink.prog and "OTA" not in w.log, "upload and verify through the adapter, no OTA command")
w.fs["/nand/system/image/a.res"] = b"x" * 10; check(A.pull(addr, ad, ["/nand/system/image/a.res"], tempfile.mkdtemp(), sink, logs) == {"/nand/system/image/a.res": 10}, "pull through the adapter")

# the package built by the adapter from the APK's variants is byte for byte what src/build_firmware.py makes (needs the stock package, arm-none-eabi-gcc, numpy, Pillow, Roboto; skipped without)
STOCK = os.path.join(HERE, "..", "..", "local", "firmware", "stock-aza3.bin")
if os.path.isfile(STOCK) and not os.environ.get("F3_SKIP_BUILD_TEST"):
    import json, subprocess
    work = tempfile.mkdtemp(); var = os.path.join(work, "variants")
    subprocess.run([sys.executable, "-I", os.path.join(HERE, "..", "tools", "make_variants.py"), var], check=True, capture_output=True)
    mj = open(os.path.join(var, "manifest.json")).read(); icon = open(os.path.join(var, "icon.bin"), "rb").read(); info = A.stock_info(STOCK)
    check(info["ok"] and info["known"] and info["size"] == 18265369, "stock_info recognises the stock package (size, SHA-256, structure)")
    open(os.path.join(work, "junk.bin"), "wb").write(b"junk" * 1000); bad = A.stock_info(os.path.join(work, "junk.bin")); check(not bad["ok"] and bad["why"], "stock_info refuses a junk file with a reason")
    for vid, extra in (("keyboard", ["--reply-keyboard", "--kb-lang", "all"]), ("plain", []), ("keyboard", ["--reply-keyboard", "--kb-lang", "all", "--no-bluetooth-patches"])):
        ref = os.path.join(work, "ref-%s.bin" % vid); out = os.path.join(work, "out-%s.bin" % vid)
        subprocess.run([sys.executable, "-I", os.path.join(SRC, "build_firmware.py"), STOCK, ref] + extra, check=True, capture_output=True)
        sink = Sink(); sha = A.build_package(STOCK, open(os.path.join(var, "loader-%s-2b.bin" % vid), "rb").read(), icon, mj, vid, "--no-bluetooth-patches" not in extra, out, sink)
        check(open(out, "rb").read() == open(ref, "rb").read() and sha == hashlib.sha256(open(ref, "rb").read()).hexdigest(), "adapter build of variant %s is identical to build_firmware.py %s" % (vid, " ".join(extra)))
    # the entry the hub replaces: the choices come from the stock package, and a build with another window is what build_firmware.py --slot makes
    ch = json.loads(A.slot_choices(STOCK)); byname = {c["name"]: c for c in ch}
    check(len(ch) == 12 and byname["World Clock"]["window"] == 0x2b and byname["World Clock"]["gated"] and byname["Camera Remote"]["gated"] and byname["Calculator"]["window"] == 0x8c and not byname["Calculator"]["gated"], "slot_choices lists the 12 entries of the app list, World Clock and Camera Remote gated")
    check([c["name"] for c in ch if c["refused"]] == ["Settings"] and all(c["pack"] == "/nand/system/image/app_applist.res" and c["size"] > 4000 for c in ch), "only Settings is refused, every icon is in app_applist.res")
    wins = {c["window"] for c in ch if not c["refused"]}
    check({int(k) for k in json.loads(mj)["variants"][0]["windows"]} == wins == {int(k) for k in json.loads(mj)["variants"][1]["windows"]}, "the APK carries a loader for every entry that can be replaced, and none for Settings")
    for win in sorted(wins):       # every entry: the adapter's package is what build_firmware.py --slot makes (the plain loader; the keyboard one differs only in code the slot does not touch)
        name = next(c["name"] for c in ch if c["window"] == win); ref = os.path.join(work, "ref-%02x.bin" % win); out = os.path.join(work, "out-%02x.bin" % win)
        subprocess.run([sys.executable, "-I", os.path.join(SRC, "build_firmware.py"), STOCK, ref, "--slot", "%#x" % win], check=True, capture_output=True)
        A.build_package(STOCK, open(os.path.join(var, "loader-plain-%02x.bin" % win), "rb").read(), icon, mj, "plain", True, out, Sink(), None, win)
        check(open(out, "rb").read() == open(ref, "rb").read(), "adapter build for %s (window %#x) is identical to build_firmware.py --slot" % (name, win))
    ref = os.path.join(work, "ref-calc.bin"); out = os.path.join(work, "out-calc.bin")
    subprocess.run([sys.executable, "-I", os.path.join(SRC, "build_firmware.py"), STOCK, ref, "--slot", "Calculator", "--reply-keyboard", "--kb-lang", "all"], check=True, capture_output=True)
    A.build_package(STOCK, open(os.path.join(var, "loader-keyboard-8c.bin"), "rb").read(), icon, mj, "keyboard", True, out, Sink(), None, 0x8c)
    check(open(out, "rb").read() == open(ref, "rb").read(), "adapter build with window 0x8c is identical to build_firmware.py --slot Calculator")
    PACK = os.path.join(HERE, "..", "..", "local", "assets", "images", "app_applist.res")
    if os.path.isfile(PACK):
        ic = A.slot_icons(json.dumps(ch), PACK)
        check(len(ic) == 12 and all((w, h, len(px)) == (64, 64, 64 * 64 * 4) for _, w, h, px in ic) and {i[0] for i in ic} == {c["window"] for c in ch}, "slot_icons decodes the 12 icons of a pack pulled from the watch")
        mean = lambda px: [sum(px[k::4]) for k in range(3)]
        by = {i[0]: mean(i[3]) for i in ic}; alarm, calc = by[0x90], by[0x8c]
        check(alarm[2] > alarm[0] and calc[1] > calc[0] and calc[1] > calc[2], "the icons have the colours of the watch's list (Alarm blue, Calculator green), not red and blue swapped")
        check(A.slot_icons(json.dumps(ch), STOCK) == [], "a file that is not the icon pack gives no icons instead of an error")
    # a subset of the layouts: the same loader with only KB_ORDER rewritten (the emulator test of the keyboard proves what the watch's code does with it)
    ld = open(os.path.join(var, "loader-keyboard-2b.bin"), "rb").read(); out = os.path.join(work, "out-sub.bin"); sub = ["pl", "en", "de"]; A.build_package(STOCK, ld, icon, mj, "keyboard", True, out, Sink(), sub)
    import fwd; pk = fwd.Package.load(out); main = pk.raw(fwd.MAIN); at = json.loads(mj)["variants"][1]["kb_order"]; ids = json.loads(mj)["variants"][1]["layouts"]
    A.build_package(STOCK, ld, icon, mj, "keyboard", True, os.path.join(work, "out-base.bin"), Sink()); base = fwd.Package.load(os.path.join(work, "out-base.bin")).raw(fwd.MAIN); nl = len(ids); off = [i for i in range(len(base)) if base[i:i + nl + 1] == bytes(range(nl)) + b"\xff"]
    d = [i for i in range(len(main)) if main[i] != base[i]]
    check(len(off) == 1 and len([i for i in d if i < 8192]) == 4 and set(i for i in d if i >= 8192) <= set(range(off[0], off[0] + nl + 1)) and main[off[0]:off[0] + 5] == bytes([ids.index("pl"), ids.index("en"), ids.index("de"), 0xff, 0xff]), "a subset of languages changes only KB_ORDER (pl, en, de, then end marks) and the image's CRC")
    langs = json.loads(mj)["variants"][1]["languages"]
    check([x["name"] for x in langs] == sorted(x["name"] for x in langs) and {x["layout"] for x in langs} == set(ids) and {"bs", "hr", "da", "nb", "az", "tr", "fi", "sv"} <= {x["id"] for x in langs}, "the languages to pick are sorted by name, each on its own, and every layout can be picked")
    for bad in ([], ["xx"], ["pl", "pl"]):
        try: A.build_package(STOCK, ld, icon, mj, "keyboard", True, out, Sink(), bad); check(False, "bad languages %r must fail" % bad)
        except L.Error as e: check("keyboard layouts" in str(e), "languages %r are refused" % bad)
    try: A.build_package(os.path.join(work, "junk.bin"), b"", icon, mj, "plain", True, os.path.join(work, "x.bin"), Sink()); check(False, "a junk stock must fail")
    except L.Error as e: check("could not be built" in str(e), "building from a junk stock raises L.Error")
else: print("  (build test skipped: no local/firmware/stock-aza3.bin)")
print("all %d checks passed" % n)
