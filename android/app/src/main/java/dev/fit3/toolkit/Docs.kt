package dev.fit3.toolkit

import android.app.Activity
import android.bluetooth.BluetoothManager
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.Matrix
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
 * and written to the watch (src/device/docs_sync.py). Markdown becomes text (docsfile.md_text); a PDF gives its text (Android 15+), a scanned one has none.
 * Images, at most 8 a document, as 16 greys in filesDir/docs/<slot>_<n>.bin: a Markdown file's web (or data:) images, and pictures of a PDF's pages (all when there are 8 or
 * fewer, else the ones with little text, likely figures). The text marks each with a line "[image n...]", where the watch shows an Image button.
 */
object Docs {
    const val MAX = 8
    class Doc(val slot: Int, val kind: String, val title: String, val size: Int, val added: Long, val images: Int = 0)

    val list = MutableStateFlow<List<Doc>>(emptyList())
    val status = MutableStateFlow("")
    private var loaded = false

    private fun dir(ctx: Context) = File(ctx.filesDir, "docs").apply { mkdirs() }
    fun file(ctx: Context, slot: Int) = File(dir(ctx), "$slot.txt")
    private fun image(ctx: Context, slot: Int, n: Int) = File(dir(ctx), "${slot}_$n.bin")
    private fun dropImages(ctx: Context, slot: Int) { for (n in 1..8) image(ctx, slot, n).delete() }
    private fun index(ctx: Context) = File(dir(ctx), "docs.json")
    private fun prefs(ctx: Context) = ctx.getSharedPreferences("fit3", Context.MODE_PRIVATE)

    @Synchronized fun load(ctx: Context) {
        if (loaded) return; loaded = true
        list.value = try { JSONArray(index(ctx).readText()).let { a -> (0 until a.length()).map { a.getJSONObject(it) }.map { Doc(it.getInt("slot"), it.getString("kind"), it.getString("title"), it.getInt("size"), it.getLong("added"), it.optInt("images", 0)) } } } catch (_: Exception) { emptyList() }
    }
    @Synchronized private fun save(ctx: Context, docs: List<Doc>) {
        list.value = docs
        index(ctx).writeText(JSONArray(docs.map { JSONObject().put("slot", it.slot).put("kind", it.kind).put("title", it.title).put("size", it.size).put("added", it.added).put("images", it.images) }).toString())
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
        val imgs = mutableListOf<ByteArray>()
        val text = when (kind) {
            "pdf" -> pdfText(ctx, uri, fa, imgs)
            else -> {
                val raw = ctx.contentResolver.openInputStream(uri)?.use { it.readBytes() } ?: throw IllegalArgumentException("cannot read the file")
                if (raw.size > 4 * 1024 * 1024) throw IllegalArgumentException("the file is over 4 MB")
                val s = decode(raw)
                if (kind == "md") {
                    val got = JSONArray()
                    val urls = JSONArray(fa.callAttr("md_images", s).toString()).let { a -> (0 until a.length()).map { a.getString(it) } }
                    for (u in urls.take(16)) { if (imgs.size >= MAX) break; val b = try { fetch(u) } catch (_: Exception) { null } ?: continue; encode(fa, b)?.let { imgs.add(it); got.put(u) } }
                    fa.callAttr("md_text", s, got.toString()).toString()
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
            imgs.forEachIndexed { i, b -> image(ctx, slot, i + 1).writeBytes(b) }
            save(ctx, listOf(Doc(slot, kind, title, bytes.size, System.currentTimeMillis(), imgs.size)) + docs)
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
    /** a picture as a watch image (docsfile.img_encode): the white margins cut off, fitted in 236 x 300, as greys on white */
    private fun encode(fa: PyObject, src: Bitmap): ByteArray? {
        val w0 = src.width; val h0 = src.height; if (w0 < 8 || h0 < 8) return null
        val px = IntArray(w0 * h0); src.getPixels(px, 0, w0, 0, 0, w0, h0)
        fun lum(c: Int): Int { val a = Color.alpha(c); val l = (Color.red(c) * 299 + Color.green(c) * 587 + Color.blue(c) * 114) / 1000; return (l * a + 255 * (255 - a)) / 255 }
        var x0 = w0; var y0 = h0; var x1 = -1; var y1 = -1
        for (y in 0 until h0) for (x in 0 until w0) if (lum(px[y * w0 + x]) < 240) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y }
        if (x1 < 0) return null                                                                    // all white
        x0 = maxOf(0, x0 - 4); y0 = maxOf(0, y0 - 4); x1 = minOf(w0 - 1, x1 + 4); y1 = minOf(h0 - 1, y1 + 4)
        val cw = x1 - x0 + 1; val ch = y1 - y0 + 1
        val sc = minOf(236f / cw, 300f / ch); val w = maxOf(1, minOf(236, (cw * sc).toInt())); val h = maxOf(1, minOf(300, (ch * sc).toInt()))
        val crop = Bitmap.createBitmap(src, x0, y0, cw, ch); val fit = Bitmap.createScaledBitmap(crop, w, h, true)
        val q = IntArray(w * h); fit.getPixels(q, 0, w, 0, 0, w, h)
        val gray = ByteArray(w * h) { lum(q[it]).toByte() }
        return fa.callAttr("img_encode", w, h, gray).toJava(ByteArray::class.java)
    }
    private fun pdfText(ctx: Context, uri: Uri, fa: PyObject, imgs: MutableList<ByteArray>): String {
        if (Build.VERSION.SDK_INT < 35) throw IllegalArgumentException("reading a PDF's text needs Android 15")
        val tmp = File(ctx.cacheDir, "share.pdf")
        try {
            ctx.contentResolver.openInputStream(uri)?.use { i -> tmp.outputStream().use { i.copyTo(it) } } ?: throw IllegalArgumentException("cannot read the file")
            ParcelFileDescriptor.open(tmp, ParcelFileDescriptor.MODE_READ_ONLY).use { fd ->
                PdfRenderer(fd).use { r ->
                    val n = r.pageCount
                    val texts = (0 until minOf(n, 400)).map { i -> r.openPage(i).use { p -> p.textContents.joinToString("\n") { it.text }.trim() } }
                    val pics = (if (texts.size <= MAX) texts.indices.toList() else texts.indices.filter { texts[it].length < 600 }).take(MAX).toSet()   // the pages to picture
                    val sb = StringBuilder()
                    for (i in texts.indices) {
                        val img = if (i in pics) r.openPage(i).use { p ->
                            val sc = minOf(472f / p.width, 600f / p.height); val bm = Bitmap.createBitmap(maxOf(1, (p.width * sc).toInt()), maxOf(1, (p.height * sc).toInt()), Bitmap.Config.ARGB_8888)
                            bm.eraseColor(Color.WHITE); p.render(bm, null, Matrix().apply { setScale(sc, sc) }, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY); encode(fa, bm)
                        } else null
                        if (img != null) imgs.add(img)
                        val t = texts[i]; if (t.isEmpty() && img == null) continue
                        if (sb.isNotEmpty()) sb.append("\n\n[p. ${i + 1}]\n") else if (i > 0) sb.append("[p. ${i + 1}]\n")
                        if (img != null) sb.append("[image ${imgs.size}: p. ${i + 1}]\n")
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
    fun json(ctx: Context): String = JSONArray(list.value.map { JSONObject().put("slot", it.slot).put("kind", it.kind).put("title", it.title).put("size", it.size).put("path", file(ctx, it.slot).absolutePath)
        .put("images", JSONArray((1..it.images).map { n -> image(ctx, it.slot, n).absolutePath })) }).toString()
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
