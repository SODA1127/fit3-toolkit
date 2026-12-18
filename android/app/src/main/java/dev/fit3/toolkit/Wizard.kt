package dev.fit3.toolkit

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.annotation.StringRes
import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp

private val STEPS = listOf(R.string.step_prepare, R.string.step_reset, R.string.step_connect, R.string.step_options, R.string.step_build, R.string.step_install, R.string.step_done)
/** window id of World Clock: the entry tried on a watch, and the default */
private const val WORLD_CLOCK = 0x2b
private val small @Composable get() = MaterialTheme.typography.bodySmall

/** The choices of the options step, kept on the phone */
private class Options(private val sp: android.content.SharedPreferences) {
    var keyboard by mutableStateOf(sp.getBoolean("keyboard", true)); var patches by mutableStateOf(sp.getBoolean("patches", true)); var verify by mutableStateOf(sp.getBoolean("verify", true))
    var langs by mutableStateOf((sp.getString("langs", "en") ?: "en").split(",").filter { it.isNotEmpty() })      // in the order the watch cycles them; the first is the fallback
    var labelKo by mutableStateOf(sp.getString("label_ko", "") ?: "")                         // the entry's name on a watch in Korean (empty: the stock name stays)
    fun save() { sp.edit().putBoolean("keyboard", keyboard).putBoolean("patches", patches).putBoolean("verify", verify).putString("langs", langs.joinToString(",")).putString("label_ko", labelKo).apply() }
    var prep by mutableStateOf(sp.getInt("prep", 0))                      // the three boxes of the first step, as bits
    fun prepSet(bit: Int, on: Boolean) { prep = if (on) prep or bit else prep and bit.inv(); sp.edit().putInt("prep", prep).apply() }
    val variant get() = if (keyboard) "keyboard" else "plain"
    var slot by mutableStateOf(sp.getInt("slot", WORLD_CLOCK)); var slotName by mutableStateOf(sp.getString("slot_name", "World Clock") ?: "World Clock")          // the app-list entry the hub replaces (window id, name for the Done screen)
    fun pickSlot(c: SlotChoice) { slot = c.window; slotName = c.name; sp.edit().putInt("slot", slot).putString("slot_name", slotName).apply() }
}

/**
 * The first tab: from a watch on stock firmware to the hub, one step at a time. The step and the choices are kept on the phone, so the wizard can be left and resumed.
 * Every step answers with what is still missing (a string resource) or null when it can be left: the Next button says why it is off instead of just being grey.
 */
@Composable
fun ColumnScope.Setup(addr: String, setAddr: (String) -> Unit, ok: Boolean, busy: Boolean) {
    val ctx = LocalContext.current
    val sp = remember { ctx.getSharedPreferences("fit3", Context.MODE_PRIVATE) }; val opt = remember { Options(sp) }
    var step by remember { mutableIntStateOf(sp.getInt("step", 0).coerceIn(0, STEPS.lastIndex)) }
    fun go(n: Int) { step = n.coerceIn(0, STEPS.lastIndex); sp.edit().putInt("step", step).apply() }
    var tested by remember { mutableStateOf(sp.getString("tested", "") == addr && addr.isNotEmpty()) }
    val stock by Ops.stock.collectAsState(); val built by Ops.built.collectAsState(); val manifest = remember { Ops.manifest(ctx) }
    LaunchedEffect(Unit) { if (Ops.stock.value == null && Ops.stockFile(ctx).exists()) OpService.run(ctx) { Ops.refreshStock(ctx) } }
    val names = STEPS.map { stringResource(it) }
    val scroll = rememberScrollState()
    LaunchedEffect(step) { scroll.scrollTo(0) }          // a new step starts at its top

    var missing: Int? = null
    Column(Modifier.weight(1f).verticalScroll(scroll).padding(horizontal = 16.dp, vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
        Stepper(names, step)          // inside the scrolling area: on a low screen it gives its room back
        when (step) {
            0 -> missing = StepPrepare(stock, busy, opt)
            1 -> missing = StepReset()
            2 -> missing = StepConnect(addr, setAddr, ok, busy, tested) { tested = true; sp.edit().putString("tested", addr).apply() }
            3 -> missing = StepOptions(manifest, opt, stock, addr, ok, busy)
            4 -> missing = StepBuild(manifest, opt, built, stock, busy)
            5 -> missing = StepInstall(addr, ok, busy, built, opt)
            else -> StepDone(opt.patches, opt.slotName, Ops.slotChoices.value.firstOrNull { it.window == opt.slot }?.gated ?: (opt.slot == WORLD_CLOCK)) { go(3) }
        }
    }
    Surface(color = MaterialTheme.colorScheme.surfaceContainerLow) {
        Column {
            HorizontalDivider()
            Column(Modifier.padding(horizontal = 16.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                val why = missing
                if (why != null && !busy && step < STEPS.lastIndex) Row(Modifier.fillMaxWidth().semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite }, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    ToneIcon(Tone.Info, MaterialTheme.colorScheme.onSurfaceVariant, 18.dp); Text(stringResource(why), style = MaterialTheme.typography.bodyMedium, color = muted)
                }
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    if (step > 0) SecondaryButton({ go(step - 1) }, Modifier.weight(1f), enabled = !busy) { Text(stringResource(R.string.back)) }          // on the first step there is nothing to go back to: Next takes the whole width
                    if (step < STEPS.lastIndex) PrimaryButton({ go(step + 1) }, Modifier.weight(1f), enabled = missing == null && !busy) { Text(stringResource(R.string.next)) }
                    else PrimaryButton({ go(0) }, Modifier.weight(1f)) { Text(stringResource(R.string.start_over)) }
                }
            }
        }
    }
}

// the watch's own menus are quoted as the watch shows them; they are not ours to translate
private val MENU_VERSION = arrayOf("Settings", "About band", "Software information")
private val MENU_RESET = arrayOf("Settings", "General", "Reset")

@Composable
private fun StepPrepare(stock: StockInfo?, busy: Boolean, opt: Options): Int? {
    val ctx = LocalContext.current; var consent by rememberSaveable { mutableStateOf(false) }
    Text(stringResource(R.string.prep_tick), style = MaterialTheme.typography.bodyLarge)
    CheckRow(opt.prep and 1 != 0, { opt.prepSet(1, it) }) { Text(stringResource(R.string.prep_firmware), style = MaterialTheme.typography.bodyMedium); MenuPath(*MENU_VERSION) }
    CheckRow(opt.prep and 2 != 0, { opt.prepSet(2, it) }) { Text(stringResource(R.string.prep_battery), style = MaterialTheme.typography.bodyMedium) }
    CheckRow(opt.prep and 4 != 0, { opt.prepSet(4, it) }) { Text(stringResource(R.string.prep_wearable), style = MaterialTheme.typography.bodyMedium) }
    HorizontalDivider()
    Text(stringResource(R.string.prep_stock), style = MaterialTheme.typography.titleMedium)
    Text(stringResource(R.string.prep_stock_body), style = small, color = muted)
    val pick = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        uri ?: return@rememberLauncherForActivityResult
        OpService.run(ctx) { Ops.guard(OpKind.CopyStock) { ctx.contentResolver.openInputStream(uri)!!.use { i -> Ops.stockFile(ctx).outputStream().use { i.copyTo(it) } }; Ops.refreshStockNow(ctx) } }
    }
    StepAction({ pick.launch(arrayOf("*/*")) }, primary = stock?.ok != true, enabled = !busy) { Text(stringResource(if (stock == null) R.string.prep_choose else R.string.prep_choose_other)) }
    SecondaryButton({ consent = true }, enabled = !busy) { Text(stringResource(R.string.prep_download)) }
    stock?.let {
        if (it.ok) Notice(Tone.Good, stringResource(R.string.prep_good, it.size / 1_000_000.0)) {
            Text(stringResource(if (it.known) R.string.prep_known else R.string.prep_unknown), style = small)
            HashText(it.sha256) }
        else Notice(Tone.Warn, stringResource(R.string.prep_bad)) { Text(it.why, style = small) }
    }
    if (consent) AlertDialog({ consent = false }, title = { Text(stringResource(R.string.dl_title)) },
        text = { Text(stringResource(R.string.dl_body)) },
        confirmButton = { TextButton({ consent = false; OpService.run(ctx) { Ops.downloadStock(ctx) } }) { Text(stringResource(R.string.dl_go)) } }, dismissButton = { TextButton({ consent = false }) { Text(stringResource(R.string.cancel)) } })
    return if (opt.prep != 7) R.string.gate_prep else if (stock?.ok != true) R.string.gate_stock else null
}

@Composable
private fun StepReset(): Int? {
    var sure by rememberSaveable { mutableStateOf(false) }
    Notice(Tone.Warn, stringResource(R.string.reset_warn)) { Text(stringResource(R.string.reset_warn_body), style = MaterialTheme.typography.bodyMedium) }
    Text(stringResource(R.string.reset_why), style = MaterialTheme.typography.bodyMedium)
    Bullet(stringResource(R.string.reset_open)) { MenuPath(*MENU_RESET); Text(stringResource(R.string.reset_name_differs), style = small, color = muted) }
    Bullet(stringResource(R.string.reset_confirm))
    CheckRow(sure, { sure = it }) { Text(stringResource(R.string.reset_sure), style = MaterialTheme.typography.bodyMedium) }
    return if (sure) null else R.string.gate_reset
}

@Composable
private fun StepConnect(addr: String, setAddr: (String) -> Unit, ok: Boolean, busy: Boolean, tested: Boolean, onTested: () -> Unit): Int? {
    val ctx = LocalContext.current
    val state by Ops.state.collectAsState()
    val noAnswer = (state as? OpState.Failed)?.kind == OpKind.ListApps
    Text(stringResource(R.string.conn_pair), style = MaterialTheme.typography.bodyLarge)
    SecondaryButton({ ctx.startActivity(Intent(Settings.ACTION_BLUETOOTH_SETTINGS)) }) { Text(stringResource(R.string.conn_bt_settings)) }
    DevicePicker(addr, setAddr)
    HorizontalDivider()
    StepAction({ OpService.run(ctx) { Ops.listSlots(ctx, addr); onTested() } }, primary = !tested, enabled = ok && !busy) { Text(stringResource(R.string.conn_test)) }
    if (!ok) Why(R.string.gate_watch)
    Text(stringResource(R.string.conn_reads_only), style = small, color = muted)
    if (tested) Notice(Tone.Good, stringResource(R.string.conn_answered)) else if (noAnswer) Notice(Tone.Warn, stringResource(R.string.conn_no_answer)) { Text(stringResource(R.string.conn_no_answer_body), style = small) }
    return if (!ok) R.string.gate_watch else if (!tested) R.string.gate_test else null
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun StepOptions(manifest: Manifest?, opt: Options, stock: StockInfo?, addr: String, ok: Boolean, busy: Boolean): Int? {
    if (manifest == null) { Notice(Tone.Warn, stringResource(R.string.opt_no_loaders)) { Text(stringResource(R.string.opt_no_loaders_body), style = small) }; return R.string.gate_no_loaders }
    val kb = manifest.variant("keyboard"); val plain = manifest.variant("plain"); val v = if (opt.keyboard) kb else plain
    SwitchRow(stringResource(R.string.opt_keyboard), opt.keyboard, { opt.keyboard = it; opt.save() }, stringResource(R.string.opt_keyboard_body))
    if (opt.keyboard) {
        var pick by rememberSaveable { mutableStateOf(false) }
        val chosenNames = opt.langs.mapNotNull { id -> kb.languages.firstOrNull { it.id == id }?.name }.joinToString(", ")      // in the order picked: the first is the fallback
        Card(Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant, contentColor = MaterialTheme.colorScheme.onSurfaceVariant)) {
            Row(Modifier.padding(start = 16.dp, top = 8.dp, bottom = 8.dp, end = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(stringResource(R.string.opt_languages, opt.langs.size, kb.languages.size), style = MaterialTheme.typography.labelMedium)
                    Text(chosenNames.ifEmpty { stringResource(R.string.none_chosen) }, style = MaterialTheme.typography.titleSmall, maxLines = 2, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                }
                TextButton({ pick = true }, Modifier.heightIn(min = 48.dp)) { Text(stringResource(R.string.change)) }
            }
        }
        if (pick) LanguageDialog(kb, opt) { pick = false }
        if (opt.langs.isEmpty()) Text(stringResource(R.string.opt_pick_one), style = small, color = MaterialTheme.colorScheme.error)
        else Text(stringResource(R.string.opt_follows, kb.languages.first { it.id == opt.langs.first() }.name), style = small, color = muted)
    }
    HorizontalDivider()
    SlotPicker(opt, stock, addr, ok, busy)
    HorizontalDivider()
    OutlinedTextField(opt.labelKo, { opt.labelKo = it.take(12); opt.save() }, Modifier.fillMaxWidth(), singleLine = true, label = { Text(stringResource(R.string.opt_label_ko)) },
        supportingText = { Text(stringResource(R.string.opt_label_ko_hint), style = small, color = muted) })
    HorizontalDivider()
    SwitchRow(stringResource(R.string.opt_patches), opt.patches, { opt.patches = it; opt.save() }, stringResource(if (opt.patches) R.string.opt_patches_on else R.string.opt_patches_off))
    HorizontalDivider()
    Text(stringResource(R.string.opt_flash_used, v.freeUsed / 1000, v.free / 1000), style = small, color = muted)
    LinearProgressIndicator(progress = { v.freeUsed.toFloat() / v.free }, Modifier.fillMaxWidth())
    return if (opt.keyboard && opt.langs.isEmpty()) R.string.gate_langs else null
}

/**
 * Which entry of the watch's app list the hub replaces. The names come from the stock package, the icons from the watch (one read-only file, on request); the entry is gone afterwards.
 * The firmware lists it (and Camera Remote) only when the phone app enables it, so the picker says so.
 */
@Composable
private fun SlotPicker(opt: Options, stock: StockInfo?, addr: String, ok: Boolean, busy: Boolean) {
    val ctx = LocalContext.current; val choices by Ops.slotChoices.collectAsState(); val icons by Ops.slotIcons.collectAsState()
    LaunchedEffect(stock?.sha256, stock?.ok) { if (stock?.ok == true && choices.isEmpty() && !Ops.busy.value) OpService.run(ctx) { Ops.loadSlots(ctx) } }
    // the icons are one read-only file of the watch: read them as soon as the names are there and the connection test has passed, once per start (the button below stays for a failed read)
    LaunchedEffect(ok, busy, choices.isEmpty(), icons.isEmpty()) { if (ok && !busy && choices.isNotEmpty() && icons.isEmpty() && !Ops.iconsTried) { Ops.iconsTried = true; OpService.run(ctx) { Ops.loadIcons(ctx, addr) } } }
    var open by rememberSaveable { mutableStateOf(false) }
    if (choices.isEmpty()) { Text(stringResource(R.string.slot_title), style = MaterialTheme.typography.titleMedium); Text(stringResource(if (stock?.ok == true) R.string.slot_loading else R.string.slot_need_stock), style = small, color = muted); return }
    // closed: one card with the entry that is picked; open: the whole list, and picking an entry closes it again
    Card(Modifier.fillMaxWidth().clickable(role = Role.Button) { open = !open }, colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant, contentColor = MaterialTheme.colorScheme.onSurfaceVariant)) {
        Row(Modifier.padding(start = 16.dp, top = 8.dp, bottom = 8.dp, end = 8.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            icons[opt.slot]?.let { Image(it.asImageBitmap(), null, Modifier.size(40.dp)) } ?: Spacer(Modifier.size(40.dp))
            Column(Modifier.weight(1f)) {
                Text(stringResource(R.string.slot_title), style = MaterialTheme.typography.labelMedium)
                Text(opt.slotName, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
            }
            TextButton({ open = !open }, Modifier.heightIn(min = 48.dp)) { Text(stringResource(if (open) R.string.close else R.string.change)) }
        }
    }
    Text(stringResource(R.string.slot_body), style = small, color = muted)
    if (open) choices.filter { !it.refused }.forEach { c ->          // Settings is not offered: replacing it would lock you out of the watch's settings
        val on = c.window == opt.slot
        Row(Modifier.fillMaxWidth().heightIn(min = 64.dp).selectable(on, role = Role.RadioButton) { opt.pickSlot(c); open = false; if (Ops.built.value != null) { Ops.built.value = null; Ops.packageFile(ctx).delete() } },
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            RadioButton(on, null)
            icons[c.window]?.let { Image(it.asImageBitmap(), null, Modifier.size(48.dp)) } ?: Spacer(Modifier.size(48.dp))
            Text(c.name, Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge)
        }
    }
    if (icons.isEmpty()) {
        SecondaryButton({ OpService.run(ctx) { Ops.loadIcons(ctx, addr) } }, enabled = ok && !busy) { Text(stringResource(R.string.slot_icons)) }
        if (!ok) Why(R.string.gate_watch) else Text(stringResource(R.string.slot_icons_body), style = small, color = muted)
    }
}

/** The languages as a list of 56 dp rows with check boxes (a chip is 32 dp high and sits too close to its neighbours); the first one picked wears the "Fallback" tag */
@Composable
private fun LanguageDialog(kb: Variant, opt: Options, onDismiss: () -> Unit) {
    AlertDialog(onDismiss, title = { Text(stringResource(R.string.lang_title)) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    TextButton({ opt.langs = kb.languages.map { it.id }; opt.save() }) { Text(stringResource(R.string.all)) }
                    TextButton({ opt.langs = emptyList(); opt.save() }) { Text(stringResource(R.string.none)) }
                }
                kb.languages.forEach { l ->
                    val on = l.id in opt.langs
                    Row(Modifier.fillMaxWidth().heightIn(min = 52.dp).toggleable(on, role = Role.Checkbox) { opt.langs = if (on) opt.langs - l.id else opt.langs + l.id; opt.save() }, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Checkbox(on, null)
                        Text(l.name, Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge)
                        if (on && opt.langs.first() == l.id) Surface(shape = MaterialTheme.shapes.small, color = MaterialTheme.colorScheme.primaryContainer, contentColor = MaterialTheme.colorScheme.onPrimaryContainer) {
                            Text(stringResource(R.string.lang_fallback), Modifier.padding(horizontal = 8.dp, vertical = 3.dp), style = MaterialTheme.typography.labelMedium) }
                    }
                }
                Text(stringResource(R.string.lang_hint), Modifier.padding(top = 8.dp), style = small, color = muted)
            }
        },
        confirmButton = { TextButton(onDismiss) { Text(stringResource(R.string.done)) } })
}

/** the layouts of the picked languages, each once, in the order of the first pick (the first is the fallback) */
private fun layouts(m: Manifest?, picked: List<String>): List<String> {
    val all = m?.variant("keyboard")?.languages ?: return emptyList()
    return picked.mapNotNull { id -> all.firstOrNull { it.id == id }?.layout }.distinct()
}

@Composable
private fun StepBuild(manifest: Manifest?, opt: Options, built: String?, stock: StockInfo?, busy: Boolean): Int? {
    val ctx = LocalContext.current
    LaunchedEffect(Unit) { if (Ops.built.value == null && Ops.packageFile(ctx).exists()) Ops.built.value = try { Ops.checkPackage(ctx, Ops.packageFile(ctx).path) } catch (_: Exception) { null } }
    val names = manifest?.variant("keyboard")?.let { k -> opt.langs.mapNotNull { id -> k.languages.firstOrNull { it.id == id }?.name } }?.joinToString(", ")
    val canBuild = stock?.ok == true && manifest != null
    Text(stringResource(R.string.build_intro), style = MaterialTheme.typography.bodyLarge)
    Bullet(if (opt.keyboard) stringResource(R.string.build_kb, names ?: "") else stringResource(R.string.build_no_kb))
    Bullet(stringResource(R.string.build_slot, opt.slotName))
    Bullet(stringResource(if (opt.patches) R.string.build_patches_on else R.string.build_patches_off))
    StepAction({ OpService.run(ctx) { Ops.buildPackage(ctx, opt.variant, opt.patches, if (opt.keyboard) layouts(manifest, opt.langs) else null, opt.slot, opt.labelKo) } }, primary = built == null, enabled = canBuild && !busy) {
        Text(stringResource(if (built == null) R.string.build_go else R.string.build_again)) }
    if (!canBuild) Why(R.string.gate_stock)
    if (built != null) Notice(Tone.Good, stringResource(R.string.build_done)) {
        Text(stringResource(R.string.build_done_body), style = small)
        Text(stringResource(R.string.build_size, Ops.packageFile(ctx).length() / 1000, built), style = MaterialTheme.typography.labelSmall) }
    return if (built != null) null else R.string.gate_build
}

@Composable
private fun StepInstall(addr: String, ok: Boolean, busy: Boolean, built: String?, opt: Options): Int? {
    val ctx = LocalContext.current; var s by rememberSaveable { mutableIntStateOf(0) }
    val path = Ops.packageFile(ctx).path
    Text(stringResource(R.string.install_intro), style = MaterialTheme.typography.bodyLarge)
    SwitchRow(stringResource(R.string.install_verify), opt.verify, { opt.verify = it; opt.save() }, stringResource(if (opt.verify) R.string.install_verify_on else R.string.install_verify_off))
    Notice(Tone.Info, stringResource(R.string.install_wait)) { Text(stringResource(R.string.install_wait_body), style = small) }          // read before the button, not after it
    DangerButton({ s = 1 }, enabled = ok && built != null && !busy) { Text(stringResource(R.string.install_go)) }
    if (!ok) Why(R.string.gate_watch) else if (built == null) Why(R.string.gate_build)
    FlashConfirm(s, { s = it }, compareFirst = false) { OpService.run(ctx) { Ops.flash(ctx, addr, path, opt.verify, true) } }
    val state by Ops.state.collectAsState()
    return if (state == OpState.Done(OpKind.Flash)) null else R.string.gate_install
}

@Composable
private fun StepDone(patches: Boolean, slotName: String, gated: Boolean, buildWithout: () -> Unit) {
    Notice(Tone.Good, stringResource(R.string.done_title)) {
        Text(stringResource(R.string.done_body, slotName), style = MaterialTheme.typography.bodyMedium)
        if (gated) Text(stringResource(R.string.done_gated, slotName), style = small) }
    Bullet(stringResource(R.string.done_apps))
    Bullet(stringResource(R.string.done_samsung))
    if (patches) {
        HorizontalDivider()
        Text(stringResource(R.string.done_close), style = MaterialTheme.typography.titleSmall)
        Text(stringResource(R.string.done_close_body), style = small, color = muted)
        SecondaryButton(buildWithout) { Text(stringResource(R.string.done_change)) }
    }
}
