package dev.fit3.toolkit

import android.content.Context
import okhttp3.*
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.util.Calendar
import java.util.concurrent.TimeUnit
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/**
 * An agent console as a chat source (optional): the Claude Code sessions of a SODA web console become rooms of the watch's Chat app.
 * The phone keeps the console's address, password and TOTP key (the user's choice: the phone then passes the console's step-up by itself), logs in, reads the
 * sessions and their transcripts (the session socket's backlog), and sends the watch's replies as messages, or as answers to an open permission ask.
 * Everything runs on ChatSync's thread. Nothing is hard-coded: the address is typed in the app.
 */
object Soda {
    private const val MAX_SESSIONS = 6
    private const val MAX_MSGS = 15
    private const val TAIL_BYTES = 280                                  // the watch shows 300 bytes a message: an answer's end
    private const val DAY_MS = 24 * 3600 * 1000L
    const val PREFIX = "soda:"

    class Room(val id: String, var title: String, var updated: Long, var lastSeq: Long = -1, var checked: Long = 0, val msgs: MutableList<Chat.Msg> = mutableListOf(), var ask: JSONObject? = null)
    private val rooms = LinkedHashMap<String, Room>()
    @Volatile var status = ""

    private val http = OkHttpClient.Builder().connectTimeout(10, TimeUnit.SECONDS).readTimeout(20, TimeUnit.SECONDS).build()
    private val cookies = HashMap<String, String>()
    private var stepUpUntil = 0L

    private fun prefs(ctx: Context) = ctx.getSharedPreferences("fit3", Context.MODE_PRIVATE)
    fun enabled(ctx: Context) = prefs(ctx).getBoolean("soda_on", false) && url(ctx).isNotEmpty()
    fun url(ctx: Context) = (prefs(ctx).getString("soda_url", "") ?: "").trim().trimEnd('/')
    private fun origin(ctx: Context) = java.net.URI(url(ctx)).let { "${it.scheme}://${it.authority}" }
    @Synchronized fun owns(key: Long) = rooms.keys.any { Chat.key(PREFIX + it) == key }

    // ---- TOTP (RFC 6238: SHA-1, 30 s, 6 digits), as the console's step-up expects
    private fun base32(s: String): ByteArray {
        val a = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"; var bits = 0; var v = 0; val out = java.io.ByteArrayOutputStream()
        for (c in s.uppercase().filter { it != '=' && !it.isWhitespace() }) { val i = a.indexOf(c); require(i >= 0) { "the TOTP key is not base32" }; v = (v shl 5) or i; bits += 5; if (bits >= 8) { out.write((v shr (bits - 8)) and 0xff); bits -= 8 } }
        return out.toByteArray()
    }
    fun totp(secret: String, t: Long = System.currentTimeMillis() / 1000 / 30): String {
        val mac = Mac.getInstance("HmacSHA1"); mac.init(SecretKeySpec(base32(secret), "HmacSHA1"))
        val h = mac.doFinal(java.nio.ByteBuffer.allocate(8).putLong(t).array()); val o = h[19].toInt() and 0xf
        val n = ((h[o].toInt() and 0x7f) shl 24) or ((h[o + 1].toInt() and 0xff) shl 16) or ((h[o + 2].toInt() and 0xff) shl 8) or (h[o + 3].toInt() and 0xff)
        return "%06d".format(n % 1_000_000)
    }

    // ---- HTTP with the console's cookies; every request carries its Origin (the console refuses writes without it)
    // the address as typed may carry a page (…/login): only its origin counts. Every request carries that Origin: the console refuses a write without it (403)
    private fun req(ctx: Context, path: String) = Request.Builder().url(origin(ctx) + path).header("Origin", origin(ctx))
        .apply { if (cookies.isNotEmpty()) header("Cookie", cookies.entries.joinToString("; ") { "${it.key}=${it.value}" }) }
    private fun keep(ctx: Context, r: Response) {
        for (h in r.headers("Set-Cookie")) { val kv = h.substringBefore(';'); val k = kv.substringBefore('='); val v = kv.substringAfter('=', "")
            if (v.isEmpty() || h.contains("Max-Age=0")) cookies.remove(k) else cookies[k] = v }
        prefs(ctx).edit().putString("soda_cookie", cookies["soda_session"] ?: "").apply()
    }
    /** a JSON answer of the API; an HTML page (the console's app, for a wrong path) is an error, never a success */
    private fun call(ctx: Context, b: Request.Builder): Pair<Int, JSONObject> = http.newCall(b.build()).execute().use { r ->
        keep(ctx, r); val t = r.body?.string() ?: ""
        if (r.header("Content-Type")?.contains("json") != true) throw IllegalStateException("not the console's API (HTTP ${r.code}, ${r.header("Content-Type") ?: "no type"}): check the address")
        r.code to (try { JSONObject(t) } catch (_: Exception) { JSONObject() })
    }
    private fun post(ctx: Context, path: String, body: JSONObject) = call(ctx, req(ctx, path).post(body.toString().toRequestBody("application/json".toMediaType())))

    private fun login(ctx: Context) {
        if (cookies["soda_session"] == null) prefs(ctx).getString("soda_cookie", "")?.takeIf { it.isNotEmpty() }?.let { cookies["soda_session"] = it }
        if (cookies["soda_session"] != null && call(ctx, req(ctx, "/api/session").get()).second.optBoolean("authenticated")) return
        cookies.clear(); stepUpUntil = 0
        val (code, _) = post(ctx, "/api/login", JSONObject().put("password", prefs(ctx).getString("soda_password", "")))
        if (code != 200 || cookies["soda_session"] == null) throw IllegalStateException(if (code == 401) "wrong password" else if (code == 429) "too many tries, wait a minute" else "login refused ($code)")
    }
    private fun stepUp(ctx: Context) {
        if (System.currentTimeMillis() < stepUpUntil) return
        val key = prefs(ctx).getString("soda_totp", "") ?: ""; require(key.isNotEmpty()) { "no TOTP key" }
        var (code, o) = post(ctx, "/api/stepup", JSONObject().put("code", totp(key)))
        if (code == 401 && o.optString("error") == "code_reused") {                                  // this 30 s step was used already: the next one
            Thread.sleep(31_000 - System.currentTimeMillis() % 30_000); val r = post(ctx, "/api/stepup", JSONObject().put("code", totp(key))); code = r.first; o = r.second
        }
        if (code != 200 || cookies["soda_stepup"] == null) throw IllegalStateException(if (code == 401) "TOTP code refused (${o.optString("error")}): check the key" else "step-up refused ($code ${o.optString("error")}, origin ${origin(ctx)})")
        stepUpUntil = System.currentTimeMillis() + 55 * 60 * 1000L
    }

    private fun real(f: JSONObject) = f.optString("type") in setOf("asks", "unavailable") || (f.optJSONArray("events")?.let { a -> (0 until a.length()).any { a.getJSONObject(it).optString("kind") != "tasks" } } ?: false)
    /** the frames each socket sends (its backlog on connect), all open at once: a socket closes once its backlog has come and it was quiet a second, or at its time limit.
     * A session the hub holds no events of asks the Mac for them: they come 5 to 8 s after the connect. */
    private fun frames(ctx: Context, paths: Map<String, Long>, quietMs: Long = 1000): Map<String, List<JSONObject>> {
        class S(val path: String, val until: Long) { val out = mutableListOf<JSONObject>(); var last = 0L; @Volatile var closed = false; var ws: WebSocket? = null }
        val start = System.currentTimeMillis(); val all = paths.map { (p, ms) -> S(p, start + ms) }
        for (x in all) x.ws = http.newWebSocket(req(ctx, x.path).build(), object : WebSocketListener() {
            override fun onMessage(webSocket: WebSocket, text: String) { synchronized(x) { try { x.out.add(JSONObject(text)) } catch (_: Exception) {}; x.last = System.currentTimeMillis() } }
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) { x.closed = true }
            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) { x.closed = true }
        })
        while (true) {
            val now = System.currentTimeMillis()
            for (x in all) if (!x.closed && (now > x.until || synchronized(x) { x.last > 0 && now - x.last > quietMs && x.out.any(::real) })) { x.ws?.close(1000, null); x.closed = true }
            if (all.all { it.closed }) break
            Thread.sleep(100)
        }
        return all.associate { it.path to synchronized(it) { it.out.toList() } }
    }

    /** an ISO time (with Z or an offset), or seconds / milliseconds since 1970; 0 when it is none */
    private fun ms(s: String): Long = try { Instant.parse(s).toEpochMilli() } catch (_: Exception) {
        try { java.time.OffsetDateTime.parse(s).toInstant().toEpochMilli() } catch (_: Exception) { s.toDoubleOrNull()?.let { if (it < 1e11) (it * 1000).toLong() else it.toLong() } ?: 0L } }
    private fun tail(s: String): String {
        val b = s.trim().toByteArray(Charsets.UTF_8); if (b.size <= TAIL_BYTES) return s.trim()
        var i = b.size - TAIL_BYTES; while (i < b.size && (b[i].toInt() and 0xC0) == 0x80) i++
        return "..." + String(b, i, b.size - i, Charsets.UTF_8)
    }
    private fun head(s: String, n: Int): String {
        val b = s.trim().toByteArray(Charsets.UTF_8); if (b.size <= n) return s.trim()
        var i = n; while (i > 0 && (b[i].toInt() and 0xC0) == 0x80) i--
        return String(b, 0, i, Charsets.UTF_8) + "..."
    }

    /** reads the sessions, their new events and the open asks; true when the rooms changed */
    @Synchronized fun refresh(ctx: Context): Boolean {
        if (!enabled(ctx)) { val had = rooms.isNotEmpty(); rooms.clear(); return had }
        try {
            login(ctx)
            val (code, list) = call(ctx, req(ctx, "/api/cmux/sessions").get()); if (code != 200) throw IllegalStateException("sessions: $code")
            val items = list.optJSONArray("items") ?: throw IllegalStateException("no session list"); val now = System.currentTimeMillis()
            val recent = (0 until items.length()).map { items.getJSONObject(it) }.filter { it.optBoolean("pidExists", true) }
                .map { it to ms(it.optString("updated")) }
                .filter { now - it.second < DAY_MS }.sortedByDescending { it.second }.take(MAX_SESSIONS)
            var changed = rooms.keys.retainAll(recent.map { it.first.getString("id") }.toSet())
            val todo = mutableListOf<Room>()
            for ((it, upd) in recent) {
                val id = it.getString("id"); val title = it.optString("title").ifEmpty { it.optString("cwd").substringAfterLast('/') }.ifEmpty { "Claude" }
                val r = rooms.getOrPut(id) { changed = true; Room(id, title, upd) }
                if (r.title != title) { r.title = title; changed = true }
                if (upd <= r.updated && r.lastSeq >= 0 && now - r.checked < 60_000) continue      // nothing new in this session (looked again each minute anyway)
                r.updated = maxOf(r.updated, upd); r.checked = now; todo.add(r)
            }
            val path = { r: Room -> "/api/cmux/sessions/${r.id}/stream" + (if (r.lastSeq >= 0) "?since=${r.lastSeq}" else "") }
            val got = frames(ctx, todo.associate { path(it) to (if (it.lastSeq >= 0) 5000L else 15000L) } + ("/api/cmux/live" to 5000L))
            for (r in todo) {
                var since = r.lastSeq                                                   // events come by line (seq); one line can make several (sub)
                for (f in got[path(r)].orEmpty()) {
                    if (f.optString("type") == "reset") { r.msgs.clear(); r.lastSeq = -1; since = -1 }
                    val evs = f.optJSONArray("events") ?: continue
                    for (k in 0 until evs.length()) {
                        val e = evs.getJSONObject(k); val seq = e.optLong("seq", -1); if (seq <= since) continue
                        r.lastSeq = maxOf(r.lastSeq, seq)
                        if (e.optString("kind") != "message") continue
                        val text = tail(e.optString("text")); if (text.isEmpty()) continue
                        val t = ms(e.optString("ts")).takeIf { it > 0 } ?: now
                        if (e.optString("role") == "user") {
                            if (r.msgs.any { it.who == "me" && it.text == text && kotlin.math.abs(it.time - t) < 300_000 }) continue     // our own message from the watch, already shown
                            r.msgs.add(Chat.Msg("me", "", text, t))
                        } else r.msgs.add(Chat.Msg("them", "Claude", text, t))
                        changed = true
                    }
                }
                r.msgs.sortBy { it.time }; while (r.msgs.size > MAX_MSGS) r.msgs.removeAt(0)
            }
            // the open permission asks: one per room at most, shown as a message
            val asks = got["/api/cmux/live"].orEmpty().firstOrNull { it.optString("type") == "asks" }?.optJSONArray("items") ?: JSONArray()
            for (r in rooms.values) {
                val a = (0 until asks.length()).map { asks.getJSONObject(it) }.firstOrNull { it.optString("sessionId") == r.id }
                if (a?.optString("askId") != r.ask?.optString("askId")) {
                    r.ask = a; changed = true
                    if (a != null) r.msgs.add(Chat.Msg("them", "🔐 권한", head("${a.optString("tool")}: ${a.optString("input")}", 220) + "\n(y: allow, n: deny)", now))
                    while (r.msgs.size > MAX_MSGS) r.msgs.removeAt(0)
                }
            }
            status = "ok ${rooms.size}"
            return changed
        } catch (e: Exception) { status = "error " + (e.message ?: e.javaClass.simpleName); return false }
    }

    /** rooms for chatfile.encode_in */
    @Synchronized fun json(): List<JSONObject> {
        val cal = Calendar.getInstance()
        return rooms.values.map { r ->
            JSONObject().put("key", Chat.key(PREFIX + r.id)).put("title", r.title).put("group", false).put("can_reply", true).put("self", false).put("unread", if (r.ask != null) 1 else 0)
                .put("messages", JSONArray().apply { r.msgs.forEach { m -> cal.timeInMillis = m.time
                    put(JSONObject().put("who", m.who).put("sender", m.sender).put("text", m.text).put("minute", cal.get(Calendar.HOUR_OF_DAY) * 60 + cal.get(Calendar.MINUTE))) } })
                .put("updated", r.updated)
        }
    }

    /** a reply typed on the watch: an answer to the room's open ask (y / n), or a message to the session */
    @Synchronized fun reply(ctx: Context, key: Long, text: String): Boolean {
        val r = rooms.values.firstOrNull { Chat.key(PREFIX + it.id) == key } ?: return false
        val t = text.trim(); val ask = r.ask
        val decision = when (t.lowercase()) { "y", "yes", "ㅇ", "ㅇㅇ", "허용", "allow" -> "allow"; "n", "no", "ㄴ", "거부", "deny" -> "deny"; else -> null }
        val ok = try {
            login(ctx); stepUp(ctx)
            if (ask != null && decision != null) post(ctx, "/api/cmux/permissions/${ask.getString("askId")}", JSONObject().put("decision", decision)).first == 200
            else post(ctx, "/api/cmux/sessions/${r.id}/messages", JSONObject().put("text", t)).first == 200
        } catch (e: Exception) { status = "error " + (e.message ?: e.javaClass.simpleName); false }
        if (ok && ask != null && decision != null) r.ask = null
        r.msgs.add(Chat.Msg(if (ok) "me" else "failed", "", if (decision != null && ask != null) (if (decision == "allow") "✅ 허용" else "⛔ 거부") else tail(t), System.currentTimeMillis()))
        while (r.msgs.size > MAX_MSGS) r.msgs.removeAt(0)
        return ok
    }

    /** checks the settings: login and step-up; a line for the screen */
    @Synchronized fun test(ctx: Context): String = try { cookies.clear(); stepUpUntil = 0; login(ctx); stepUp(ctx); "ok" } catch (e: Exception) { e.message ?: e.javaClass.simpleName }
}
