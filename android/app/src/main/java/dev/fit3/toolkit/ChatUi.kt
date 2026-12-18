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
import androidx.compose.ui.unit.dp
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
            SecondaryButton({ ChatSync.kick(ctx, write = true) }, enabled = ok) { Text(stringResource(R.string.chat_sync_now)) }
            TextButton({ clearing = true }, Modifier.heightIn(min = 48.dp)) { Text(stringResource(R.string.chat_clear)) }
        }
    }
    if (clearing) AlertDialog({ clearing = false }, title = { Text(stringResource(R.string.chat_clear_title)) }, text = { Text(stringResource(R.string.chat_clear_body)) },
        confirmButton = { TextButton({ clearing = false; Chat.clear(ctx) }) { Text(stringResource(R.string.chat_clear)) } }, dismissButton = { TextButton({ clearing = false }) { Text(stringResource(R.string.cancel)) } })
}
