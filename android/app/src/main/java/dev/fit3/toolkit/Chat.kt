package dev.fit3.toolkit

import android.app.Notification
import android.app.PendingIntent
import android.app.RemoteInput
import android.bluetooth.BluetoothManager
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.os.Handler
import android.os.HandlerThread
import android.os.Parcelable
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.Calendar

/**
 * Chat sync: the rooms of the messenger's notifications go to the watch's Chat app (src/watch/apps/chat.c), and the replies typed there go back through the notifications' own Reply action.
 * Only KakaoTalk (its notifications use MessagingStyle and carry a Reply action). The rooms and their last messages are kept in filesDir/chat.json, on this phone only; the Reply actions only in
 * memory (a PendingIntent cannot be saved), so a room can be answered from the watch once a notification of it arrived since the app last started.
 */
object Chat {
    const val PKG = "com.kakao.talk"
    private const val MAX_ROOMS = 12
    private const val MAX_MSGS = 15

    class Msg(val who: String, val sender: String, val text: String, val time: Long)
    class Room(val tag: String, var title: String, var group: Boolean, var unread: Int, var updated: Long, val msgs: MutableList<Msg> = mutableListOf())

    private val rooms = LinkedHashMap<String, Room>()
    private val actions = HashMap<String, Notification.Action>()       // room tag -> the notification's Reply action
    private var loaded = false
    val status = MutableStateFlow("")                                    // the last sync, for the app's screen
    val roomCount = MutableStateFlow(0)

    /** the 32-bit key of a room, as chatfile.room_key: FNV-1a of the tag's UTF-8 */
    fun key(tag: String): Long {
        var h = 0x811C9DC5L
        for (b in tag.toByteArray(Charsets.UTF_8)) h = ((h xor (b.toLong() and 0xFF)) * 0x01000193L) and 0xFFFFFFFFL
        return if (h == 0L) 1L else h
    }

    private fun file(ctx: Context) = File(ctx.filesDir, "chat.json")
    private fun prefs(ctx: Context) = ctx.getSharedPreferences("fit3", Context.MODE_PRIVATE)
    fun enabled(ctx: Context) = prefs(ctx).getBoolean("chat_sync", false)
    fun setEnabled(ctx: Context, on: Boolean) { prefs(ctx).edit().putBoolean("chat_sync", on).apply(); if (on) refresh(ctx) }
    /** reads the notifications in the shade again (when the listener is connected), then syncs */
    fun refresh(ctx: Context) { ChatListener.instance?.importActive() ?: ChatSync.kick(ctx, write = true) }

    @Synchronized fun load(ctx: Context) {
        if (loaded) return; loaded = true
        try {
            val a = JSONArray(file(ctx).readText())
            for (i in 0 until a.length()) {
                val o = a.getJSONObject(i); val r = Room(o.getString("tag"), o.getString("title"), o.getBoolean("group"), o.getInt("unread"), o.getLong("updated"))
                val ms = o.getJSONArray("msgs"); for (k in 0 until ms.length()) ms.getJSONObject(k).let { m -> r.msgs.add(Msg(m.getString("who"), m.getString("sender"), m.getString("text"), m.getLong("time"))) }
                rooms[r.tag] = r
            }
        } catch (_: Exception) {}
        roomCount.value = rooms.size
    }
    @Synchronized private fun save(ctx: Context) {
        val a = JSONArray()
        for (r in rooms.values) a.put(JSONObject().put("tag", r.tag).put("title", r.title).put("group", r.group).put("unread", r.unread).put("updated", r.updated)
            .put("msgs", JSONArray().apply { r.msgs.forEach { m -> put(JSONObject().put("who", m.who).put("sender", m.sender).put("text", m.text).put("time", m.time)) } }))
        file(ctx).writeText(a.toString()); roomCount.value = rooms.size
    }
    @Synchronized fun clear(ctx: Context) { rooms.clear(); actions.clear(); file(ctx).delete(); roomCount.value = 0; ChatSync.kick(ctx, write = true) }

    /** a message notification of the messenger: its room, its messages (MessagingStyle), its Reply action. Returns true when something changed */
    @Synchronized fun posted(ctx: Context, sbn: StatusBarNotification, label: String? = null): Boolean {
        val n = sbn.notification; val tag = sbn.tag ?: return false
        if (n.flags and Notification.FLAG_GROUP_SUMMARY != 0) return false
        val ex = n.extras
        @Suppress("DEPRECATION") val bundles: Array<Parcelable> = ex.getParcelableArray(Notification.EXTRA_MESSAGES) ?: return false
        load(ctx)
        // the room's name: KakaoTalk puts the sender in the title of a group's notification and no conversation title; the name is the label of the conversation's shortcut
        val group = ex.getBoolean(Notification.EXTRA_IS_GROUP_CONVERSATION, false)
        val title = label?.takeIf { it.isNotBlank() } ?: ex.getCharSequence(Notification.EXTRA_CONVERSATION_TITLE)?.toString()
            ?: rooms[tag]?.title?.takeIf { group } ?: ex.getCharSequence(Notification.EXTRA_TITLE)?.toString() ?: return false
        val r = rooms.getOrPut(tag) { Room(tag, title, false, 0, 0) }
        r.title = title; r.group = group; r.unread = ex.getInt("android.conversationUnreadMessageCount", r.unread)
        var added = false
        for (p in bundles) {
            val b = p as? Bundle ?: continue
            val text = b.getCharSequence("text")?.toString() ?: continue; val time = b.getLong("time")
            @Suppress("DEPRECATION") val person = b.getParcelable<android.app.Person>("sender_person")
            val sender = (person?.name ?: b.getCharSequence("sender"))?.toString()
            val who = if (sender == null) "me" else "them"
            if (r.msgs.any { it.time == time && it.text == text }) continue
            if (who == "me" && r.msgs.any { it.who == "me" && it.text == text && kotlin.math.abs(it.time - time) < 120_000 }) continue     // our own reply, already added when we sent it
            r.msgs.add(Msg(who, sender ?: "", text, time)); added = true
        }
        r.msgs.sortBy { it.time }; while (r.msgs.size > MAX_MSGS) r.msgs.removeAt(0)
        n.actions?.firstOrNull { a -> a.remoteInputs?.isNotEmpty() == true }?.let { actions[tag] = it }
        if (added) r.updated = maxOf(r.updated, r.msgs.last().time)          // the newest message's own time: rooms read from the shade at once keep their order
        trim(); save(ctx); return true
    }
    /** the notification went away (read on the phone): nothing unread in the room */
    @Synchronized fun removed(ctx: Context, sbn: StatusBarNotification) {
        load(ctx); val r = rooms[sbn.tag ?: return] ?: return
        if (r.unread != 0) { r.unread = 0; save(ctx); ChatSync.kick(ctx, write = true) }
    }
    private fun trim() {
        while (rooms.size > MAX_ROOMS) { val old = rooms.values.minByOrNull { it.updated } ?: break; rooms.remove(old.tag); actions.remove(old.tag) }
    }

    /** the rooms for chatfile.encode_in, newest first */
    @Synchronized fun json(ctx: Context): String {
        load(ctx); val all = mutableListOf<JSONObject>(); val cal = Calendar.getInstance()
        for (r in rooms.values) {
            all.add(JSONObject().put("key", key(r.tag)).put("title", r.title).put("group", r.group).put("can_reply", actions.containsKey(r.tag)).put("self", false).put("unread", r.unread)
                .put("messages", JSONArray().apply { r.msgs.forEach { m -> cal.timeInMillis = m.time
                    put(JSONObject().put("who", m.who).put("sender", m.sender).put("text", m.text).put("minute", cal.get(Calendar.HOUR_OF_DAY) * 60 + cal.get(Calendar.MINUTE))) } })
                .put("updated", r.updated))
        }
        return JSONArray(all.sortedByDescending { it.getLong("updated") }).toString()
    }

    /** a reply typed on the watch: sent through the room's Reply action; kept in the room as ours, or as not sent */
    @Synchronized fun reply(ctx: Context, roomKey: Long, text: String): Boolean {
        load(ctx); val r = rooms.values.firstOrNull { key(it.tag) == roomKey } ?: return false
        val a = actions[r.tag]; var ok = false
        if (a != null) try {
            val intent = Intent(); val res = Bundle(); a.remoteInputs.forEach { res.putCharSequence(it.resultKey, text) }
            RemoteInput.addResultsToIntent(a.remoteInputs, intent, res)
            a.actionIntent.send(ctx, 0, intent); ok = true
        } catch (_: PendingIntent.CanceledException) { actions.remove(r.tag) }
        r.msgs.add(Msg(if (ok) "me" else "failed", "", text, System.currentTimeMillis())); while (r.msgs.size > MAX_MSGS) r.msgs.removeAt(0)
        if (ok) r.unread = 0
        r.updated = System.currentTimeMillis(); save(ctx); return ok
    }
}

/** the messenger's notifications, while the user allows this app to read them (Settings > Notification access) */
class ChatListener : NotificationListenerService() {
    override fun onListenerConnected() { instance = this; if (Chat.enabled(this)) importActive() }
    override fun onListenerDisconnected() { if (instance === this) instance = null }
    override fun onNotificationPosted(sbn: StatusBarNotification) {
        if (sbn.packageName != Chat.PKG || !Chat.enabled(this)) return
        if (Chat.posted(this, sbn, label(sbn))) ChatSync.kick(this, write = true)
    }
    /** the conversation's name from its shortcut (Android 11+); null when there is none */
    private fun label(sbn: StatusBarNotification): String? = try {
        if (android.os.Build.VERSION.SDK_INT < 30) null
        else Ranking().let { rk -> if (currentRanking.getRanking(sbn.key, rk)) rk.conversationShortcutInfo?.let { (it.longLabel ?: it.shortLabel)?.toString() } else null }
    } catch (_: Exception) { null }
    /** every message notification already in the shade: the rooms that had messages before the switch was turned on */
    fun importActive() {
        try { activeNotifications?.filter { it.packageName == Chat.PKG }?.sortedBy { it.postTime }?.forEach { Chat.posted(this, it, label(it)) } } catch (_: Exception) {}
        ChatSync.kick(this, write = true)
    }
    companion object { @Volatile var instance: ChatListener? = null }
    override fun onNotificationRemoved(sbn: StatusBarNotification) { if (sbn.packageName == Chat.PKG && Chat.enabled(this)) Chat.removed(this, sbn) }
}

/**
 * Talks to the watch for the Chat app on a thread of its own: a write a moment after a change (several notifications in a row make one write), then the replies the watch has.
 * For five minutes after a message the replies are read every 15 s (one short Bluetooth session each); after that, every 5 minutes. Never while the app's own operation runs.
 */
object ChatSync {
    private val thread = HandlerThread("chat-sync").apply { start() }
    private val h = Handler(thread.looper)
    private var dirty = false
    private var agentDirty = false
    private var activeUntil = 0L
    private const val DEBOUNCE = 1500L
    private const val FAST = 15_000L
    private const val SLOW = 300_000L
    private const val ACTIVE = 300_000L

    fun kick(ctx: Context, write: Boolean, agent: Boolean = false) {
        val app = ctx.applicationContext
        h.post { if (write) dirty = true; if (agent) agentDirty = true; activeUntil = System.currentTimeMillis() + ACTIVE; h.removeCallbacksAndMessages(null); h.postDelayed({ run(app) }, DEBOUNCE) }
    }

    private fun schedule(ctx: Context) {
        h.removeCallbacksAndMessages(null)
        if (Chat.enabled(ctx) || Soda.enabled(ctx)) h.postDelayed({ run(ctx) }, if (System.currentTimeMillis() < activeUntil) FAST else SLOW)
    }

    private fun run(ctx: Context) {
        try {
            val p = ctx.getSharedPreferences("fit3", Context.MODE_PRIVATE); val addr = p.getString("addr", "") ?: ""
            if (!(Chat.enabled(ctx) || Soda.enabled(ctx) || agentDirty) || !ADDR_RE.matches(addr)) return
            if (Ops.busy.value) return                                   // an install or a flash has the watch: try again later
            val bm = ctx.getSystemService(Context.BLUETOOTH_SERVICE) as BluetoothManager; val adapter = BtAdapter(bm.adapter ?: return)
            if (!Python.isStarted()) Python.start(AndroidPlatform(ctx))
            val py = Python.getInstance().getModule("f3_android")
            val agent = Soda.enabled(ctx)
            if (Soda.refresh(ctx)) { agentDirty = true; activeUntil = System.currentTimeMillis() + ACTIVE }     // the agent's sessions moved: write, and keep looking often
            synchronized(Ops.bluetooth) {
                if (Ops.busy.value) return@synchronized
                val w = dirty; dirty = false
                if (Chat.enabled(ctx) && !sync(ctx, p, addr, adapter, py, "chat", w, { Chat.json(ctx) }) { k, t -> Chat.reply(ctx, k, t) }) dirty = dirty || w
                if (agent || agentDirty) {                                        // the Agent app's own files; once more after the console was turned off, for an empty list
                    Thread.sleep(2200)                                               // the pause the watch needs between two sessions
                    val aw = agentDirty; agentDirty = false
                    if (!sync(ctx, p, addr, adapter, py, "agent", aw, { JSONArray(Soda.json()).toString() }) { k, t -> Soda.reply(ctx, k, t) }) agentDirty = agentDirty || aw
                }
            }
        } catch (e: Exception) {
            Chat.status.value = "error " + (e.message?.lineSequence()?.firstOrNull()?.take(200) ?: e.javaClass.simpleName)
        } finally { schedule(ctx) }
    }

    /** one app's two files: writes its rooms (when `write`), reads its replies and hands them to `reply`. The app's seq and ack are kept apart (chat_seq, agent_seq, ...). False when it failed */
    private fun sync(ctx: Context, p: android.content.SharedPreferences, addr: String, adapter: BtAdapter, py: com.chaquo.python.PyObject, app: String, write0: Boolean,
                     rooms: () -> String, reply: (Long, String) -> Unit): Boolean {
        return try {
            var ack = p.getLong("${app}_ack", 0); var write = write0
            for (round in 0..1) {                                        // a second round writes the rooms with our sent replies and the new ack
                val seq = p.getLong("${app}_seq", 0) + (if (write) 1 else 0)
                val out = JSONArray(py.callAttr("chat_sync", addr, adapter, rooms(), seq, ack, write, app).toString())
                if (write) p.edit().putLong("${app}_seq", seq).apply()
                if (out.length() == 0) break
                for (i in 0 until out.length()) { val e = out.getJSONArray(i); reply(e.getLong(1), e.getString(2)); ack = maxOf(ack, e.getLong(0)) }
                p.edit().putLong("${app}_ack", ack).apply(); write = true; activeUntil = System.currentTimeMillis() + ACTIVE
                Thread.sleep(2200)
            }
            if (app == "chat") Chat.status.value = "ok " + System.currentTimeMillis()
            true
        } catch (e: Exception) {
            val msg = "error " + (e.message?.lineSequence()?.firstOrNull()?.take(200) ?: e.javaClass.simpleName)
            if (app == "chat") Chat.status.value = msg else Soda.status = msg
            false
        }
    }
}
