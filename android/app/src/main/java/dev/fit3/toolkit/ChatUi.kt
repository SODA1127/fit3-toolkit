package dev.fit3.toolkit

import android.content.Context
import android.content.Intent
import android.provider.Settings
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import java.text.DateFormat
import java.util.Date

private fun listenerAllowed(ctx: Context) = (Settings.Secure.getString(ctx.contentResolver, "enabled_notification_listeners") ?: "").split(":").any { it.startsWith(ctx.packageName + "/") }

/** the Apps tab's part for the Chat app: the switch, notification access, the state of the last sync */
@Composable
fun ChatSection(ok: Boolean) {
    val ctx = LocalContext.current
    var on by remember { mutableStateOf(Chat.enabled(ctx)) }
    var allowed by remember { mutableStateOf(listenerAllowed(ctx)) }
    var clearing by remember { mutableStateOf(false) }
    val owner = LocalLifecycleOwner.current
    DisposableEffect(owner) {                                          // back from the system settings: look again
        val o = LifecycleEventObserver { _, e -> if (e == Lifecycle.Event.ON_RESUME) allowed = listenerAllowed(ctx) }
        owner.lifecycle.addObserver(o); onDispose { owner.lifecycle.removeObserver(o) }
    }
    LaunchedEffect(Unit) { Chat.load(ctx) }
    val status by Chat.status.collectAsState(); val rooms by Chat.roomCount.collectAsState()

    Heading(stringResource(R.string.chat_title))
    Text(stringResource(R.string.chat_body), style = MaterialTheme.typography.bodySmall, color = muted)
    SwitchRow(stringResource(R.string.chat_switch), on, { v -> on = v; Chat.setEnabled(ctx, v) }, stringResource(R.string.chat_switch_caption))
    if (on && !allowed) Notice(Tone.Warn, stringResource(R.string.chat_access), action = {
        NoticeButton({ ctx.startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }) { Text(stringResource(R.string.chat_access_btn)) }
    }) { Text(stringResource(R.string.chat_access_body), style = MaterialTheme.typography.bodySmall) }
    if (on && !ok) Text(stringResource(R.string.chat_no_watch), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
    if (on) {
        val (kind, rest) = status.split(" ", limit = 2).let { it[0] to it.getOrElse(1) { "" } }
        val line = when (kind) {
            "ok" -> stringResource(R.string.chat_synced, rooms, DateFormat.getTimeInstance(DateFormat.MEDIUM).format(Date(rest.toLongOrNull() ?: 0)))
            "error" -> stringResource(R.string.chat_failed, rest)
            else -> stringResource(R.string.chat_waiting, rooms)
        }
        Text(line, style = MaterialTheme.typography.bodySmall, color = if (kind == "error") MaterialTheme.colorScheme.error else muted)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            SecondaryButton({ Chat.refresh(ctx) }, enabled = ok) { Text(stringResource(R.string.chat_sync_now)) }
            TextButton({ clearing = true }, Modifier.heightIn(min = 48.dp)) { Text(stringResource(R.string.chat_clear)) }
        }
    }
    if (clearing) AlertDialog({ clearing = false }, title = { Text(stringResource(R.string.chat_clear_title)) }, text = { Text(stringResource(R.string.chat_clear_body)) },
        confirmButton = { TextButton({ clearing = false; Chat.clear(ctx) }) { Text(stringResource(R.string.chat_clear)) } }, dismissButton = { TextButton({ clearing = false }) { Text(stringResource(R.string.cancel)) } })
}

/** the agent console as a second source of rooms: its address, password and TOTP key, kept in the app's own preferences (no backup) */
@Composable
fun SodaSection() {
    val ctx = LocalContext.current; val p = remember { ctx.getSharedPreferences("fit3", Context.MODE_PRIVATE) }
    var on by remember { mutableStateOf(p.getBoolean("soda_on", false)) }
    var url by remember { mutableStateOf(p.getString("soda_url", "") ?: "") }
    var pw by remember { mutableStateOf("") }; var key by remember { mutableStateOf("") }
    var result by remember { mutableStateOf<String?>(null) }; val scope = rememberCoroutineScope()
    Heading(stringResource(R.string.soda_title))
    Text(stringResource(R.string.soda_body), style = MaterialTheme.typography.bodySmall, color = muted)
    SwitchRow(stringResource(R.string.soda_switch), on, { v -> on = v; p.edit().putBoolean("soda_on", v).apply(); ChatSync.kick(ctx, write = false, agent = true) })
    if (!on) return
    val saved = stringResource(R.string.soda_saved_secret)
    OutlinedTextField(url, { url = it.trim(); p.edit().putString("soda_url", url).apply() }, Modifier.fillMaxWidth(), singleLine = true, label = { Text(stringResource(R.string.soda_url)) },
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri))
    OutlinedTextField(pw, { pw = it; p.edit().putString("soda_password", it).apply() }, Modifier.fillMaxWidth(), singleLine = true, label = { Text(stringResource(R.string.soda_password)) },
        placeholder = { if (!p.getString("soda_password", "").isNullOrEmpty()) Text(saved) }, visualTransformation = PasswordVisualTransformation(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password))
    OutlinedTextField(key, { key = it.trim(); p.edit().putString("soda_totp", key).apply() }, Modifier.fillMaxWidth(), singleLine = true, label = { Text(stringResource(R.string.soda_totp)) },
        placeholder = { if (!p.getString("soda_totp", "").isNullOrEmpty()) Text(saved) }, visualTransformation = PasswordVisualTransformation(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password))
    val testing = stringResource(R.string.soda_testing)
    SecondaryButton({ result = testing; scope.launch { val r = withContext(Dispatchers.IO) { Soda.test(ctx) }; result = r; if (r == "ok") ChatSync.kick(ctx, write = false, agent = true) } }, enabled = url.startsWith("https://") && result != testing) { Text(stringResource(R.string.soda_test)) }
    result?.let { r -> Text(when (r) { "ok" -> stringResource(R.string.soda_test_ok); testing -> testing; else -> stringResource(R.string.soda_test_fail, r) }, style = MaterialTheme.typography.bodySmall,
        color = if (r == "ok" || r == testing) muted else MaterialTheme.colorScheme.error) }
    if (Soda.status.startsWith("error")) Text(stringResource(R.string.soda_test_fail, Soda.status.removePrefix("error ")), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
}

/** the Apps tab's part for the Docs app: the documents kept for the watch, and the last send */
@Composable
fun DocsSection(ok: Boolean) {
    val ctx = LocalContext.current
    LaunchedEffect(Unit) { Docs.load(ctx) }
    val docs by Docs.list.collectAsState(); val status by Docs.status.collectAsState()
    var note by remember { mutableStateOf<String?>(null) }
    val pick = androidx.activity.compose.rememberLauncherForActivityResult(androidx.activity.result.contract.ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isEmpty()) return@rememberLauncherForActivityResult
        Thread {                                                       // the system picker grants the read; the text is taken out off the main thread
            note = try { uris.take(Docs.MAX).forEach { Docs.add(ctx, it, null) }; ctx.getString(R.string.docs_added, minOf(uris.size, Docs.MAX)) }
                   catch (e: Exception) { ctx.getString(R.string.docs_add_failed, e.message ?: e.javaClass.simpleName) }
        }.start()
    }
    Heading(stringResource(R.string.docs_title))
    Text(stringResource(R.string.docs_body), style = MaterialTheme.typography.bodySmall, color = muted)
    if (docs.isEmpty()) Text(stringResource(R.string.docs_none), style = MaterialTheme.typography.bodySmall, color = muted)
    for (d in docs) Row(Modifier.fillMaxWidth(), verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(d.title, style = MaterialTheme.typography.bodyMedium, maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
            Text("${if (d.kind == "pdf") "PDF" else if (d.kind == "md") "Markdown" else "Text"} · ${(d.size + 1023) / 1024} kB", style = MaterialTheme.typography.bodySmall, color = muted)
        }
        TextButton({ Docs.remove(ctx, d.slot) }, Modifier.heightIn(min = 48.dp)) { Text(stringResource(R.string.docs_remove)) }
    }
    val (kind, rest) = status.split(" ", limit = 2).let { it[0] to it.getOrElse(1) { "" } }
    if (docs.isNotEmpty() || kind == "error") Text(when (kind) {
        "ok" -> stringResource(R.string.docs_synced, DateFormat.getTimeInstance(DateFormat.SHORT).format(Date(rest.toLongOrNull() ?: 0)))
        "sending" -> stringResource(R.string.docs_sending)
        "error" -> stringResource(R.string.docs_failed, rest)
        else -> stringResource(R.string.docs_waiting)
    }, style = MaterialTheme.typography.bodySmall, color = if (kind == "error") MaterialTheme.colorScheme.error else muted)
    note?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = muted) }
    var grey by remember { mutableStateOf(Docs.gray(ctx)) }
    SwitchRow(stringResource(R.string.docs_gray), grey, { v -> grey = v; Docs.setGray(ctx, v) })
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        SecondaryButton({ note = null; pick.launch(arrayOf("application/pdf", "text/*", "application/octet-stream")) }) { Text(stringResource(R.string.docs_pick)) }
        if (docs.isNotEmpty()) TextButton({ DocsSync.kick(ctx) }, Modifier.heightIn(min = 48.dp), enabled = ok && kind != "sending") { Text(stringResource(R.string.docs_send)) }
    }
}
