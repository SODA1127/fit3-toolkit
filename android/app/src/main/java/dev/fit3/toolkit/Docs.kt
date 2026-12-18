package dev.fit3.toolkit

import android.app.Activity
import android.bluetooth.BluetoothManager
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.pdf.PdfRenderer
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.HandlerThread
import android.os.ParcelFileDescriptor
import android.provider.OpenableColumns
import android.widget.Toast
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/**
 * Documents for the watch's Docs app (src/watch/apps/docs.c): files shared to this app (Markdown, text, PDF) kept as plain text in filesDir/docs/<slot>.txt, at most 8,
 * and written to the watch (src/device/docs_sync.py). Markdown becomes styled lines (docsfile.md_blocks, drawn styled by the watch); a PDF gives its text (Android 15+), a scanned one has none.
 * Images, at most 8 a document, in 16 colours chosen for each (or 16 greys, docs_gray) in filesDir/docs/<slot>_<n>.bin, and when the picture has the detail, the same at twice
 * the size in <slot>_<n>z.bin for the watch's zoom: a Markdown file's web (or data:) images, and the images placed in a PDF (src/device/pdfimages.py:
 * the pictures themselves, not the pages; drawings made of lines are not images and are left out). The text marks each with a line "[image n...]", where the watch shows an Image button.
 */
object Docs {
    const val MAX = 8
    class Doc(val slot: Int, val kind: String, val title: String, val size: Int, val added: Long, val images: Int = 0, val styled: Boolean = false)    // styled: Markdown as md_blocks (the watch draws it styled)

    val list = MutableStateFlow<List<Doc>>(emptyList())
    val status = MutableStateFlow("")
    private var loaded = false

    private fun dir(ctx: Context) = File(ctx.filesDir, "docs").apply { mkdirs() }
    fun file(ctx: Context, slot: Int) = File(dir(ctx), "$slot.txt")
    private fun image(ctx: Context, slot: Int, n: Int) = File(dir(ctx), "${slot}_$n.bin")
    private fun zoom(ctx: Context, slot: Int, n: Int) = File(dir(ctx), "${slot}_${n}z.bin")
    private fun dropImages(ctx: Context, slot: Int) { for (n in 1..8) { image(ctx, slot, n).delete(); zoom(ctx, slot, n).delete() } }
    fun gray(ctx: Context) = prefs(ctx).getBoolean("docs_gray", false)
    fun setGray(ctx: Context, on: Boolean) = prefs(ctx).edit().putBoolean("docs_gray", on).apply()
    class Pic(val fit: ByteArray, val zoom: ByteArray?)
    private fun index(ctx: Context) = File(dir(ctx), "docs.json")
    private fun prefs(ctx: Context) = ctx.getSharedPreferences("fit3", Context.MODE_PRIVATE)

    @Synchronized fun load(ctx: Context) {
        if (loaded) return; loaded = true
        list.value = try { JSONArray(index(ctx).readText()).let { a -> (0 until a.length()).map { a.getJSONObject(it) }.map { Doc(it.getInt("slot"), it.getString("kind"), it.getString("title"), it.getInt("size"), it.getLong("added"), it.optInt("images", 0), it.optBoolean("styled", false)) } } } catch (_: Exception) { emptyList() }
    }
    @Synchronized private fun save(ctx: Context, docs: List<Doc>) {
        list.value = docs
        index(ctx).writeText(JSONArray(docs.map { JSONObject().put("slot", it.slot).put("kind", it.kind).put("title", it.title).put("size", it.size).put("added", it.added).put("images", it.images).put("styled", it.styled) }).toString())
    }

    /** a shared file as a document: its text kept, newest first; the oldest goes when there are 8. Throws with a reason the user can read */
    fun add(ctx: Context, uri: Uri, type: String?) {
        load(ctx)
        val name = ctx.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c -> if (c.moveToFirst()) c.getString(0) else null } ?: uri.lastPathSegment ?: "document"
        val low = name.lowercase(); val mime = type ?: ctx.contentResolver.getType(uri) ?: ""
        val kind = when { mime == "application/pdf" || low.endsWith(".pdf") -> "pdf"; low.endsWith(".md") || low.endsWith(".markdown") || mime == "text/markdown" -> "md"; else -> "text" }
        if (kind == "text" && !(mime.startsWith("text/") || low.endsWith(".txt") || mime == "application/octet-stream" || mime.isEmpty())) throw IllegalArgumentException("not a text, Markdown or PDF file")
        if (!Python.isStarted()) Python.start(AndroidPlatform(ctx))
        val fa = Python.getInstance().getModule("f3_android")
        val imgs = mutableListOf<Pic>(); val grey = gray(ctx)
        val text = when (kind) {
            "pdf" -> pdfText(ctx, uri, fa, imgs, grey)
            else -> {
                val raw = ctx.contentResolver.openInputStream(uri)?.use { it.readBytes() } ?: throw IllegalArgumentException("cannot read the file")
                if (raw.size > 4 * 1024 * 1024) throw IllegalArgumentException("the file is over 4 MB")
                val s = decode(raw)
                if (kind == "md") {
                    val got = JSONArray()
                    val urls = JSONArray(fa.callAttr("md_images", s).toString()).let { a -> (0 until a.length()).map { a.getString(it) } }
                    for (u in urls.take(16)) { if (imgs.size >= MAX) break; val b = try { fetch(u) } catch (_: Exception) { null } ?: continue; encode(fa, b, grey)?.let { imgs.add(it); got.put(u) } }
                    fa.callAttr("md_blocks", s, got.toString()).toString()
                } else s
            }
        }
        if (text.isBlank()) throw IllegalArgumentException(if (kind == "pdf") "this PDF has no text (a scan?)" else "the file is empty")
        val py = Python.getInstance().getModule("docsfile")
        val bytes = py.callAttr("fit", text).toJava(ByteArray::class.java)
        val title = name.substringBeforeLast('.').ifBlank { name }
        synchronized(this) {
            var docs = list.value.filter { it.title != title || it.kind != kind }                 // the same file shared again replaces the one before
            while (docs.size >= MAX) docs = docs.dropLast(1)                                      // the oldest
            val slot = (0 until MAX).first { s -> docs.none { it.slot == s } }
            file(ctx, slot).writeBytes(bytes); dropImages(ctx, slot)
            imgs.forEachIndexed { i, b -> image(ctx, slot, i + 1).writeBytes(b.fit); b.zoom?.let { zoom(ctx, slot, i + 1).writeBytes(it) } }
            save(ctx, listOf(Doc(slot, kind, title, bytes.size, System.currentTimeMillis(), imgs.size, kind == "md")) + docs)
            pending(ctx, slot, true)
        }
        DocsSync.kick(ctx)
    }
    fun remove(ctx: Context, slot: Int) {
        load(ctx); synchronized(this) { save(ctx, list.value.filter { it.slot != slot }); file(ctx, slot).delete(); dropImages(ctx, slot); pending(ctx, slot, false) }
        DocsSync.kick(ctx)
    }

    private fun decode(b: ByteArray): String {
        val d = Charsets.UTF_8.newDecoder()
        return try { d.decode(java.nio.ByteBuffer.wrap(b)).toString().removePrefix("\uFEFF") } catch (_: java.nio.charset.CharacterCodingException) { String(b, charset("MS949")) }     // old Korean text files
    }
    /** the bytes of a Markdown image: from the web (http, https) or a data: address; null for a file beside the Markdown, which a shared file does not bring */
    private val http by lazy { okhttp3.OkHttpClient.Builder().callTimeout(15, java.util.concurrent.TimeUnit.SECONDS).build() }
    private fun fetch(u: String): Bitmap? {
        val raw: ByteArray = when {
            u.startsWith("data:image/") && u.contains(";base64,") -> android.util.Base64.decode(u.substringAfter(";base64,"), android.util.Base64.DEFAULT)
            u.startsWith("https://") || u.startsWith("http://") -> http.newCall(okhttp3.Request.Builder().url(u).build()).execute().use { r ->
                if (!r.isSuccessful) return null; val body = r.body ?: return null
                if (body.contentLength() > 8L * 1024 * 1024) return null
                body.bytes().also { if (it.size > 8 * 1024 * 1024) return null }
            }
            else -> return null
        }
        val o = BitmapFactory.Options().apply { inJustDecodeBounds = true }; BitmapFactory.decodeByteArray(raw, 0, raw.size, o)
        if (o.outWidth <= 0 || o.outHeight <= 0) return null
        var k = 1; while (o.outWidth / (k * 2) >= 472 && o.outHeight / (k * 2) >= 600) k *= 2              // no more pixels than twice the watch's
        return BitmapFactory.decodeByteArray(raw, 0, raw.size, BitmapFactory.Options().apply { inSampleSize = k })
    }
    /** a picture as watch images (docsfile.img_pack): the white margins cut off, fitted in 236 x 300, and at twice that (472 x 600) when the picture has the pixels for it.
     *  Both in the same 16 colours, chosen for the picture (a median cut, then a few rounds of k-means), with Floyd-Steinberg dithering; in grey, 16 greys */
    private fun encode(fa: PyObject, src: Bitmap, grey: Boolean): Pic? {
        val w0 = src.width; val h0 = src.height; if (w0 < 8 || h0 < 8) return null
        val px = IntArray(w0 * h0); src.getPixels(px, 0, w0, 0, 0, w0, h0)
        for (i in px.indices) px[i] = flat(px[i])
        var x0 = w0; var y0 = h0; var x1 = -1; var y1 = -1
        for (y in 0 until h0) for (x in 0 until w0) if (lum(px[y * w0 + x]) < 240) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y }
        if (x1 < 0) return null                                                                    // all white
        x0 = maxOf(0, x0 - 4); y0 = maxOf(0, y0 - 4); x1 = minOf(w0 - 1, x1 + 4); y1 = minOf(h0 - 1, y1 + 4)
        val cw = x1 - x0 + 1; val ch = y1 - y0 + 1
        val crop = Bitmap.createBitmap(src, x0, y0, cw, ch)
        val sc = minOf(236f / cw, 300f / ch, 3f); val w = maxOf(1, minOf(236, (cw * sc).toInt())); val h = maxOf(1, minOf(300, (ch * sc).toInt()))
        val zs = minOf(472f / cw, 600f / ch, 1f); val zw = minOf(472, (cw * zs).toInt()); val zh = minOf(600, (ch * zs).toInt())
        val big = zw >= w * 3 / 2 || zh >= h * 3 / 2                                               // a zoom only when it shows more
        fun pixels(bw: Int, bh: Int): IntArray { val b = Bitmap.createScaledBitmap(crop, bw, bh, true); val q = IntArray(bw * bh); b.getPixels(q, 0, bw, 0, 0, bw, bh); for (i in q.indices) q[i] = flat(q[i]); return q }
        val fit = pixels(w, h); val zp = if (big) pixels(zw, zh) else null
        val pal = if (grey) IntArray(16) { Color.rgb(it * 17, it * 17, it * 17) } else palette(zp ?: fit)
        val pb = ByteArray(48).also { b -> for (i in 0 until 16) { b[3 * i] = Color.red(pal[i]).toByte(); b[3 * i + 1] = Color.green(pal[i]).toByte(); b[3 * i + 2] = Color.blue(pal[i]).toByte() } }
        val f = fa.callAttr("img_pack", w, h, pb, dither(fit, w, h, pal), false).toJava(ByteArray::class.java)
        val z = zp?.let { fa.callAttr("img_pack", zw, zh, pb, dither(it, zw, zh, pal), true).toJava(ByteArray::class.java) }
        return Pic(f, z)
    }
    private fun lum(c: Int) = (Color.red(c) * 299 + Color.green(c) * 587 + Color.blue(c) * 114) / 1000
    private fun flat(c: Int): Int {                                                                // on white
        val a = Color.alpha(c); if (a == 255) return c
        return Color.rgb((Color.red(c) * a + 255 * (255 - a)) / 255, (Color.green(c) * a + 255 * (255 - a)) / 255, (Color.blue(c) * a + 255 * (255 - a)) / 255)
    }
    private fun d2(c: Int, r: Int, g: Int, b: Int): Int { val dr = Color.red(c) - r; val dg = Color.green(c) - g; val db = Color.blue(c) - b; return 3 * dr * dr + 4 * dg * dg + 2 * db * db }
    /** 16 colours for a picture: a median cut of a sample of its pixels, refined by k-means */
    private fun palette(px: IntArray): IntArray {
        val step = maxOf(1, px.size / 30000); val sm = IntArray(px.size / step) { px[it * step] }
        val boxes = mutableListOf(sm.toMutableList())
        fun ch(c: Int, k: Int) = when (k) { 0 -> Color.red(c); 1 -> Color.green(c); else -> Color.blue(c) }
        fun range(b: List<Int>): Pair<Int, Int> { var best = 0; var bk = 0; for (k in 0..2) { var lo = 255; var hi = 0; for (c in b) { val v = ch(c, k); if (v < lo) lo = v; if (v > hi) hi = v }; if (hi - lo > best) { best = hi - lo; bk = k } }; return best to bk }
        while (boxes.size < 16) {
            val ranked = boxes.filter { it.size > 1 }.map { it to range(it) }.filter { it.second.first > 0 }.maxByOrNull { it.second.first.toLong() * it.first.size } ?: break
            val (b, r) = ranked; b.sortBy { ch(it, r.second) }
            boxes.remove(b); boxes.add(b.subList(0, b.size / 2).toMutableList()); boxes.add(b.subList(b.size / 2, b.size).toMutableList())
        }
        var cent = boxes.map { b -> Color.rgb(b.sumOf { Color.red(it) } / b.size, b.sumOf { Color.green(it) } / b.size, b.sumOf { Color.blue(it) } / b.size) }.toIntArray()
        repeat(4) {
            val sr = LongArray(cent.size); val sg = LongArray(cent.size); val sb = LongArray(cent.size); val n = IntArray(cent.size)
            for (c in sm) { val r = Color.red(c); val g = Color.green(c); val b = Color.blue(c); var bi = 0; var bd = Int.MAX_VALUE
                for (i in cent.indices) { val d = d2(cent[i], r, g, b); if (d < bd) { bd = d; bi = i } }
                sr[bi] += r.toLong(); sg[bi] += g.toLong(); sb[bi] += b.toLong(); n[bi]++ }
            cent = IntArray(cent.size) { i -> if (n[i] == 0) cent[i] else Color.rgb((sr[i] / n[i]).toInt(), (sg[i] / n[i]).toInt(), (sb[i] / n[i]).toInt()) }
        }
        return IntArray(16) { if (it < cent.size) cent[it] else cent[0] }                           // a picture of few colours: the rest repeat one
    }
    /** a colour number a pixel, Floyd-Steinberg */
    private fun dither(px: IntArray, w: Int, h: Int, pal: IntArray): ByteArray {
        val e = FloatArray(px.size * 3); for (i in px.indices) { e[3 * i] = Color.red(px[i]).toFloat(); e[3 * i + 1] = Color.green(px[i]).toFloat(); e[3 * i + 2] = Color.blue(px[i]).toFloat() }
        val out = ByteArray(px.size)
        for (y in 0 until h) for (x in 0 until w) {
            val i = y * w + x; val r = e[3 * i].coerceIn(0f, 255f).toInt(); val g = e[3 * i + 1].coerceIn(0f, 255f).toInt(); val b = e[3 * i + 2].coerceIn(0f, 255f).toInt()
            var bi = 0; var bd = Int.MAX_VALUE; for (k in 0 until 16) { val d = d2(pal[k], r, g, b); if (d < bd) { bd = d; bi = k } }
            out[i] = bi.toByte()
            val er = e[3 * i] - Color.red(pal[bi]); val eg = e[3 * i + 1] - Color.green(pal[bi]); val eb = e[3 * i + 2] - Color.blue(pal[bi])
            fun add(j: Int, f: Float) { e[3 * j] += er * f; e[3 * j + 1] += eg * f; e[3 * j + 2] += eb * f }
            if (x + 1 < w) add(i + 1, 7f / 16)
            if (y + 1 < h) { if (x > 0) add(i + w - 1, 3f / 16); add(i + w, 5f / 16); if (x + 1 < w) add(i + w + 1, 1f / 16) }
        }
        return out
    }
    /** an image from pdfimages.extract as a bitmap: a JPEG decoded (no more pixels than needed), raw samples drawn as pdfimages.to_rgb does */
    private fun pdfBitmap(e: JSONObject): Bitmap? {
        val f = e.getString("file"); val w = e.getInt("w"); val h = e.getInt("h")
        if (e.getString("kind") == "jpeg") {
            var k = 1; while (w / (k * 2) >= 708 && h / (k * 2) >= 900) k *= 2
            return BitmapFactory.decodeFile(f, BitmapFactory.Options().apply { inSampleSize = k })
        }
        val cs = e.getString("cs"); val bpc = e.getInt("bpc"); val inv = e.getBoolean("invert")
        val n = when (cs) { "rgb" -> 3; "cmyk" -> 4; else -> 1 }
        val data = File(f).readBytes(); val alpha = e.getString("alpha").let { if (it.isEmpty()) null else File(it).readBytes() }
        val pal = e.getString("palette").chunked(2).map { it.toInt(16) }
        val row = (w * n * bpc + 7) / 8; val mx = if (bpc < 16) (1 shl bpc) - 1 else 65535
        val px = IntArray(w * h)
        for (y in 0 until h) {
            val o = y * row
            fun s(i: Int): Int = when (bpc) {
                8 -> data[o + i].toInt() and 255
                16 -> ((data[o + 2 * i].toInt() and 255) shl 8) or (data[o + 2 * i + 1].toInt() and 255)
                else -> { val b = i * bpc; ((data[o + (b shr 3)].toInt() and 255) shr (8 - bpc - (b and 7))) and mx }
            }
            for (x in 0 until w) {
                var r: Int; var g: Int; var b: Int
                if (cs == "indexed") { val k = s(x); if (3 * k + 2 < pal.size) { r = pal[3 * k]; g = pal[3 * k + 1]; b = pal[3 * k + 2] } else { r = 0; g = 0; b = 0 } }
                else {
                    val v = IntArray(n) { j -> s(x * n + j) * 255 / mx }
                    when (cs) {
                        "rgb" -> { r = v[0]; g = v[1]; b = v[2] }
                        "cmyk" -> { r = (255 - v[0]) * (255 - v[3]) / 255; g = (255 - v[1]) * (255 - v[3]) / 255; b = (255 - v[2]) * (255 - v[3]) / 255 }
                        else -> { val q = if (inv) 255 - v[0] else v[0]; r = q; g = q; b = q }
                    }
                }
                if (alpha != null) { val a = alpha[y * w + x].toInt() and 255; r = (r * a + 255 * (255 - a)) / 255; g = (g * a + 255 * (255 - a)) / 255; b = (b * a + 255 * (255 - a)) / 255 }
                px[y * w + x] = Color.rgb(r, g, b)
            }
        }
        return Bitmap.createBitmap(px, w, h, Bitmap.Config.ARGB_8888)
    }
    private fun pdfText(ctx: Context, uri: Uri, fa: PyObject, imgs: MutableList<Pic>, grey: Boolean): String {
        if (Build.VERSION.SDK_INT < 35) throw IllegalArgumentException("reading a PDF's text needs Android 15")
        val tmp = File(ctx.cacheDir, "share.pdf")
        try {
            ctx.contentResolver.openInputStream(uri)?.use { i -> tmp.outputStream().use { i.copyTo(it) } } ?: throw IllegalArgumentException("cannot read the file")
            ParcelFileDescriptor.open(tmp, ParcelFileDescriptor.MODE_READ_ONLY).use { fd ->
                PdfRenderer(fd).use { r ->
                    val texts = (0 until minOf(r.pageCount, 400)).map { i -> r.openPage(i).use { p -> p.textContents.joinToString("\n") { it.text }.trim() } }
                    val byPage = HashMap<Int, MutableList<Int>>()                              // page (from 1) -> the numbers of its images
                    val out = File(ctx.cacheDir, "pdfimg").apply { deleteRecursively(); mkdirs() }
                    try {
                        val a = JSONArray(fa.callAttr("pdf_images", tmp.absolutePath, out.absolutePath).toString())
                        for (k in 0 until a.length()) {
                            val e = a.getJSONObject(k); if (imgs.size >= MAX) break
                            val bm = try { pdfBitmap(e) } catch (_: Exception) { null } ?: continue
                            val pic = encode(fa, bm, grey) ?: continue
                            imgs.add(pic); byPage.getOrPut(e.getInt("page")) { mutableListOf() }.add(imgs.size)
                        }
                    } catch (e: Exception) { android.util.Log.w("Fit3Docs", "pdf images: " + e.javaClass.simpleName) }
                    finally { out.deleteRecursively() }
                    val sb = StringBuilder()
                    for (i in texts.indices) {
                        val t = texts[i]; val ims = byPage[i + 1].orEmpty(); if (t.isEmpty() && ims.isEmpty()) continue
                        if (sb.isNotEmpty()) sb.append("\n\n[p. ${i + 1}]\n") else if (i > 0) sb.append("[p. ${i + 1}]\n")
                        for (n in ims) sb.append("[image $n: p. ${i + 1}]\n")
                        sb.append(t)
                        if (sb.length > 200_000) break                                         // far more than the watch takes
                    }
                    return sb.toString()
                }
            }
        } finally { tmp.delete() }
    }

    // what the watch has: the slots written since they were added (pending: not yet), and the slots its index names
    private fun pending(ctx: Context, slot: Int, on: Boolean) {
        val s = pendingSlots(ctx).toMutableSet(); if (on) s.add(slot) else s.remove(slot)
        prefs(ctx).edit().putString("docs_pending", s.joinToString(",")).apply()
    }
    fun pendingSlots(ctx: Context) = (prefs(ctx).getString("docs_pending", "") ?: "").split(",").mapNotNull { it.toIntOrNull() }.toSet()
    fun shownSlots(ctx: Context) = (prefs(ctx).getString("docs_shown", "") ?: "").split(",").mapNotNull { it.toIntOrNull() }.toSet()
    fun synced(ctx: Context, written: Set<Int>, shown: Set<Int>, seq: Long) {
        val left = pendingSlots(ctx) - written
        prefs(ctx).edit().putString("docs_pending", left.joinToString(",")).putString("docs_shown", shown.joinToString(",")).putLong("docs_seq", seq).putBoolean("docs_dirty", false).apply()
    }
    fun json(ctx: Context): String = JSONArray(list.value.map { JSONObject().put("slot", it.slot).put("kind", if (it.styled) "mdx" else it.kind).put("title", it.title).put("size", it.size).put("path", file(ctx, it.slot).absolutePath)
        .put("images", JSONArray((1..it.images).map { n -> image(ctx, it.slot, n).absolutePath }))
        .put("zooms", JSONArray((1..it.images).map { n -> zoom(ctx, it.slot, n).let { f -> if (f.exists()) f.absolutePath else "" } })) }).toString()
}

/** writes the documents to the watch on a thread of its own, a moment after a change; never while the app's own operation runs, and not at the same time as the chat sync */
object DocsSync {
    private val h = Handler(HandlerThread("docs-sync").apply { start() }.looper)
    fun kick(ctx: Context) {
        val app = ctx.applicationContext
        app.getSharedPreferences("fit3", Context.MODE_PRIVATE).edit().putBoolean("docs_dirty", true).apply()
        h.removeCallbacksAndMessages(null); h.postDelayed({ run(app, 0) }, 1000)
    }
    private fun run(ctx: Context, tries: Int) {
        val p = ctx.getSharedPreferences("fit3", Context.MODE_PRIVATE); val addr = p.getString("addr", "") ?: ""
        if (!p.getBoolean("docs_dirty", false) && Docs.pendingSlots(ctx).isEmpty()) return           // (a document added during the last send is still pending)
        if (!ADDR_RE.matches(addr)) { Docs.status.value = "error no watch chosen"; return }
        try {
            if (Ops.busy.value) throw IllegalStateException("the watch is busy")
            val bm = ctx.getSystemService(Context.BLUETOOTH_SERVICE) as BluetoothManager; val adapter = BtAdapter(bm.adapter ?: throw IllegalStateException("no Bluetooth"))
            if (!Python.isStarted()) Python.start(AndroidPlatform(ctx))
            val py = Python.getInstance().getModule("f3_android")
            Docs.load(ctx); Docs.status.value = "sending"
            synchronized(Ops.bluetooth) {
                if (Ops.busy.value) throw IllegalStateException("the watch is busy")
                val docs = Docs.list.value; val write = Docs.pendingSlots(ctx).filter { s -> docs.any { it.slot == s } }
                val seq = py.callAttr("docs_sync", addr, adapter, Docs.json(ctx), p.getLong("docs_seq", 0) + 1, JSONArray(write).toString(), JSONArray(Docs.shownSlots(ctx).toList()).toString()).toLong()
                Docs.synced(ctx, write.toSet(), docs.map { it.slot }.toSet(), seq)
            }
            Docs.status.value = "ok " + System.currentTimeMillis()
        } catch (e: Exception) {
            Docs.status.value = "error " + (e.message?.lineSequence()?.firstOrNull()?.take(200) ?: e.javaClass.simpleName)
            if (tries < 3) h.postDelayed({ run(ctx, tries + 1) }, 20_000L * (tries + 1))         // the watch away or busy: again a little later
        }
    }
}

/** the target of Android's Share: takes the files and closes, with a short note */
class ShareActivity : Activity() {
    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        val uris: List<Uri> = when (intent?.action) {
            Intent.ACTION_SEND -> listOfNotNull(if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java) else @Suppress("DEPRECATION") intent.getParcelableExtra(Intent.EXTRA_STREAM))
            Intent.ACTION_SEND_MULTIPLE -> (if (Build.VERSION.SDK_INT >= 33) intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM, Uri::class.java) else @Suppress("DEPRECATION") intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM)) ?: emptyList()
            else -> emptyList()
        }
        val shared = intent?.getStringExtra(Intent.EXTRA_TEXT)
        val app = applicationContext; val type = intent?.type
        Thread {
            val msg = try {
                if (uris.isEmpty() && shared.isNullOrBlank()) throw IllegalArgumentException("nothing to read")
                if (uris.isEmpty()) {                                                             // text shared without a file: a note
                    val f = File(cacheDir, "Shared text.txt"); f.writeText(shared!!); Docs.add(app, Uri.fromFile(f), "text/plain"); f.delete()
                } else uris.take(Docs.MAX).forEach { Docs.add(app, it, if (uris.size == 1) type else null) }
                getString(R.string.docs_added, if (uris.isEmpty()) 1 else minOf(uris.size, Docs.MAX))
            } catch (e: Exception) { android.util.Log.w("Fit3Docs", "share refused: " + e.javaClass.simpleName); getString(R.string.docs_add_failed, e.message ?: e.javaClass.simpleName) }
            runOnUiThread { Toast.makeText(app, msg, Toast.LENGTH_LONG).show(); finish() }
        }.start()
    }
}
