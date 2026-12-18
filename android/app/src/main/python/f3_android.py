# SPDX-License-Identifier: Apache-2.0
"""f3_android.py: the thin Python side of the Android app. The Bluetooth socket is Kotlin's (BtSocket); this wraps it in the socket interface that f3_link.Link expects and exposes
one function per operation of the toolkit (the same library calls the command-line tools use). `bt` objects only need: connect(addr, channel), write(bytes), read(max, timeout_ms) -> bytes | None (timeout) | empty (closed), close()."""
import hashlib, json, os, socket, struct
import lvlang, lvres
import f3_link as L, f3_flash as F, f3x_install as I, f3_pull as P, f3x, f3_stock as S, fwd, build_package as B, validate_fwd, chat_sync as CS, docs_sync as DS, docsfile as DF


class AndroidSocket:
    def __init__(self, bt): self.bt = bt; self.timeout = None
    def settimeout(self, t): self.timeout = t
    def connect(self, target):
        try: self.bt.connect(target[0], target[1])
        except Exception as e: raise OSError(str(e))
    def sendall(self, data):
        try: self.bt.write(bytes(data))
        except Exception as e: raise OSError(str(e))
    send = sendall
    def recv(self, n):
        ms = 30000 if self.timeout is None else max(0, int(self.timeout * 1000))
        try: got = self.bt.read(n, ms)
        except Exception as e: raise OSError(str(e))
        if got is None: raise socket.timeout("timed out")
        return bytes(got)                                     # b"" means the other side closed
    def close(self):
        try: self.bt.close()
        except Exception: pass


def connector(addr, adapter):
    """-> connect(): an open Link. `adapter.newSocket()` gives a fresh unconnected Kotlin socket"""
    return lambda: L.open_link(addr, factory=lambda: AndroidSocket(adapter.newSocket()))


def _journal(prefix, say, log_dir):
    os.environ["F3_LOG_DIR"] = log_dir
    return F.Journal(F.default_log(prefix), say)


def _say(sink): return lambda m: sink.line(str(m))


def check_f3x(data):
    """-> (name, image bytes, relocations); raises f3x.Error when the file is not an app for this firmware"""
    app = f3x.parse(bytes(data)); return app["name"], len(app["image"]), len(app["relocs"])


def list_slots(addr, adapter, sink, log_dir):
    j = _journal("f3x_install", _say(sink), log_dir)
    try: table = I.list_slots(connector(addr, adapter), j)
    finally: j.close()
    return ["" if e is None else "free" if e[0] == "free" else e[1] for e in table]


def install(addr, adapter, data, label, slot, force, sink, log_dir):
    j = _journal("f3x_install", _say(sink), log_dir)
    try: return I.install(connector(addr, adapter), j, bytes(data), label, None if slot < 0 else slot, force)
    finally: j.close()


def remove(addr, adapter, slot, sink, log_dir):
    j = _journal("f3x_install", _say(sink), log_dir)
    try: I.remove(connector(addr, adapter), j, slot)
    finally: j.close()


def check_package(path):
    """local checks of a firmware package (the watch is not touched): -> sha256 hex, raises f3_link.Error"""
    return F.check_package(path)[1]


def flash(addr, adapter, path, verify, start, sink, log_dir):
    """upload (always), verify (optional), start the update (optional). The caller has already asked for both confirmations; the library's own FLASH prompt is skipped"""
    j = _journal("f3_flash", _say(sink), log_dir)
    try: F.run_plan(path, connector(addr, adapter), j, do_upload=True, verify=verify, do_start=start, yes_flash=True, progress=lambda label, d, t: sink.progress(label, d, t))
    finally: j.close()


def pull(addr, adapter, paths, out, sink, log_dir):
    return P.pull(connector(addr, adapter), list(paths), out, say=_say(sink), progress=lambda p, d, t: sink.progress(p, d, t))


STOCK_SHA256 = "25e692badec82afe111c517c19c5dbdb1d28c8558c2b027143c43f5c8d05998a"      # the package fit3-flasher's page serves; any other R390XXU0AZA3 package may be fine too (check_stock decides)


def stock_info(path):
    """what the phone can tell about a file the user picked: -> {"size", "sha256", "known" (the SHA-256 recorded in docs/howto.md), "ok" (it is an R390XXU0AZA3 package the build accepts), "why"}"""
    h = hashlib.sha256(); n = 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""): h.update(chunk); n += len(chunk)
    info = {"size": n, "sha256": h.hexdigest(), "known": h.hexdigest() == STOCK_SHA256, "ok": False, "why": ""}
    try: validate_fwd.validate_data(open(path, "rb").read(), os.path.basename(path), lambda m: None); B.check_stock(fwd.Package.load(path)); info["ok"] = True
    except Exception as e: info["why"] = str(e) or e.__class__.__name__
    return info


ICON_PACK = "/nand/system/image/app_applist.res"          # the 64 x 64 icons of the app list live on the watch, not in the package (docs/details.md)


def slot_choices(stock_path):
    """the entries of the app list the hub can replace, read from the user's stock package -> JSON list of {window, name, kind, icon_id, pack, offset, size, gated, refused}.
    `gated`: the firmware lists World Clock and Camera Remote only when the phone app enables them; `refused`: the build will not take the entry over (Settings)"""
    p = fwd.Package.load(stock_path); raw = B.check_stock(p)
    english = next(lvlang.Lang(p.raw(k)) for k in p.paths() if k.endswith("/language_en.res"))
    fw = lvres.Firmware(raw); out = []
    for r in B.slot_table(raw, english):
        icon_id = int(fw.cstr(r["icon_ptr"])); path, off, size = fw.locate(icon_id)
        out.append({"window": r["window"], "name": r["name"], "kind": r["kind"], "icon_id": icon_id, "pack": path.split(":", 1)[-1], "offset": off, "size": size,
                    "gated": r["kind"] in (10, 11), "refused": r["window"] in B.FORBIDDEN})
    return json.dumps(out)


def slot_icons(choices_json, pack_path):
    """decodes the icons of `slot_choices` from the pack pulled from the watch (ICON_PACK) -> [(window, width, height, RGBA bytes)]; an icon that does not decode is left out"""
    data = open(pack_path, "rb").read(); out = []
    for c in json.loads(choices_json):
        if c["pack"] != ICON_PACK: continue
        try:
            if c["offset"] + c["size"] > len(data): continue            # a pack that is too short is not the right file
            rec = lvres.walk(data, [(c["offset"], c["size"])])[0]
            if (rec["w"], rec["h"]) != (64, 64): continue                # the app-list icons are all 64 x 64: anything else is not what we expect there
            w, h, rgba = lvres.to_rgba(data, rec); rgba = bytearray(rgba)
            rgba[0::4], rgba[2::4] = rgba[2::4], rgba[0::4]          # lvres reads the palette as B, G, R, A; this pack's is the other way round (checked against the list on a watch: the Alarm disc is blue)
            out.append((c["window"], w, h, bytes(rgba)))
        except (ValueError, struct.error, IndexError): continue
    return out


def build_package(stock_path, loader, icon, manifest_json, variant_id, bluetooth_patches, out_path, sink, languages=None, window=None, label_ko=None):
    """patches the user's stock package with our loader, entirely on this device, and validates the result in process -> sha256 hex of `out_path`. Raises L.Error"""
    m = json.loads(manifest_json); v = next((x for x in m["variants"] if x["id"] == variant_id), None)
    if v is None: raise L.Error("unknown variant %r" % variant_id)
    window = m["window"] if window is None else int(window)
    if v.get("windows"):          # the loader is built for one entry of the app list: its symbols come with it (the caller passes the loader of the same window)
        if str(window) not in v["windows"]: raise L.Error("the app list entry %#x cannot be replaced by this app" % window)
        v = dict(v, **{k: x for k, x in v["windows"][str(window)].items() if k != "file"})
    say = lambda t: sink.line(t)
    loader = bytearray(loader)
    if v["keyboard"]:                           # the layouts in use, in the order the language button cycles them (the first is the fallback): KB_ORDER of the loader, ended by 0xff
        ids = list(v["layouts"]); chosen = [str(x) for x in (languages if languages is not None else ids)]
        if not chosen or any(c not in ids for c in chosen) or len(set(chosen)) != len(chosen): raise L.Error("the keyboard layouts must be one or more of %s, each once" % ", ".join(ids))
        order = bytes(ids.index(c) for c in chosen) + b"\xff" * (len(ids) + 1 - len(chosen)); at = v["kb_order"]
        if bytes(loader[at:at + len(ids)]) != bytes(range(len(ids))): raise L.Error("the loader does not hold the language table where the manifest says")
        loader[at:at + len(order)] = order; say("reply keyboard languages: %s" % ", ".join(chosen))
    say("patching %s with the loader '%s' (%d bytes)%s" % (os.path.basename(stock_path), v["label"], len(loader), "" if bluetooth_patches else ", WITHOUT the Bluetooth patches"))
    try:
        labels = {"ko": str(label_ko).strip()} if label_ko and str(label_ko).strip() else None
        if labels: say("the name in Korean: %s" % labels["ko"])
        B.build(stock_path, out_path, bytes(loader), label=m["label"], labels=labels, icon=bytes(icon), slot=window, bluetooth_patches=bool(bluetooth_patches), validate=False, quiet=True,
                takeover={"create": v["world_create"], "event": v["world_event"]}, reply_hook={"main": v["reply_page"], "refresh": v["reply_refresh"]} if v["keyboard"] else None)
    except Exception as e: raise L.Error("the package could not be built: %s" % (e or e.__class__.__name__))
    data = open(out_path, "rb").read()
    try: validate_fwd.validate_data(data, os.path.basename(out_path), lambda m: None)
    except validate_fwd.Invalid as e: raise L.Error("the result did not validate: %s" % e)
    sha = hashlib.sha256(data).hexdigest(); say("built %d bytes, every checksum and the stock updater checked, sha256 %s" % (len(data), sha)); return sha


def docs_sync(addr, adapter, docs_json, seq, write_json, shown_json):
    """the Docs app's files (src/device/docs_sync.py) -> the last seq written. No log file: the titles are private"""
    return DS.sync(connector(addr, adapter), F.Journal(None, lambda m: None), json.loads(docs_json), int(seq), json.loads(write_json), json.loads(shown_json))


def md_text(md, images_json="[]"):
    return DF.md_text(str(md), json.loads(images_json))


def pdf_images(path, outdir):
    """the images placed in a PDF (src/device/pdfimages.py) -> JSON"""
    import pdfimages
    return pdfimages.extract_json(str(path), str(outdir))


def md_blocks(md, images_json="[]"):
    """Markdown as the styled lines the watch draws (docsfile.md_blocks)"""
    return DF.md_blocks(str(md), json.loads(images_json))


def md_images(md):
    return json.dumps(DF.md_images(str(md)))


def img_pack(w, h, palette, idx, zoom=False):
    """an image from the phone's 16 colours (48 bytes) and colour numbers (w * h bytes, Java byte[]s) as a watch file"""
    return DF.img_pack(int(w), int(h), bytes(palette), bytes(idx), bool(zoom))


def img_encode(w, h, gray):
    """w x h greys from the phone (a Java byte[]) as a watch image file"""
    return DF.img_encode(int(w), int(h), bytes(b & 255 for b in gray) if not isinstance(gray, (bytes, bytearray)) else gray)


def chat_sync(addr, adapter, rooms_json, seq, ack, write, app="chat"):
    """the Chat app's files (src/device/chat_sync.py): writes the rooms unless write is False, reads the replies typed on the watch. -> JSON [[id, room key, text], ...]
    No log file: it runs every few seconds while a chat is active, and the messages are private"""
    return json.dumps(CS.sync(connector(addr, adapter), F.Journal(None, lambda m: None), json.loads(rooms_json), int(seq), int(ack), bool(write), app=str(app)))
