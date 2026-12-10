package com.openvibes.apkyard.ui

import android.Manifest
import android.os.Build
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.Apps
import androidx.compose.material.icons.outlined.MoreVert
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material.icons.outlined.Update
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.openvibes.apkyard.AppModel
import com.openvibes.apkyard.BuildConfig
import com.openvibes.apkyard.Notices
import com.openvibes.apkyard.R
import com.openvibes.apkyard.Status
import com.openvibes.apkyard.StoreApp
import com.openvibes.apkyard.Tab
import com.openvibes.apkyard.Version
import com.openvibes.apkyard.androidName
import com.openvibes.apkyard.bytes
import com.openvibes.apkyard.offered
import com.openvibes.apkyard.signedDifferently

@Composable
fun Root(m: AppModel) {
    val snack = remember { SnackbarHostState() }
    LaunchedEffect(m.message) { m.message?.let { snack.showSnackbar(it); m.message = null } }
    Surface(Modifier.fillMaxSize(), color = C.bg, contentColor = C.text) {
        Box {
            if (!m.signedIn) SignIn(m) else Main(m)
            SnackbarHost(snack, Modifier.align(Alignment.BottomCenter).safeDrawingPadding().padding(bottom = 80.dp))
        }
    }
    Dialogs(m)
}

@Composable
private fun Main(m: AppModel) {
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {}
    val context = LocalContext.current
    LaunchedEffect(Unit) { if (Build.VERSION.SDK_INT >= 33 && m.session.notify && !Notices.allowed(context)) ask.launch(Manifest.permission.POST_NOTIFICATIONS) }
    BackHandler(m.open == null && m.tab != Tab.Store) { m.tab = Tab.Store }
    BackHandler(m.open != null) { m.open = null }
    val app = m.apps?.firstOrNull { it.pkg == m.open }
    if (app != null) return AppScreen(m, app)
    Scaffold(containerColor = C.bg, bottomBar = {
        NavigationBar(containerColor = C.panel) {
            val colors = NavigationBarItemDefaults.colors(selectedIconColor = C.accent, selectedTextColor = C.text, indicatorColor = C.panel2, unselectedIconColor = C.dim, unselectedTextColor = C.dim)
            NavigationBarItem(m.tab == Tab.Store, { m.tab = Tab.Store }, { Icon(Icons.Outlined.Apps, null) }, label = { Text("Store") }, colors = colors)
            NavigationBarItem(m.tab == Tab.Updates, { m.tab = Tab.Updates }, {
                BadgedBox({ if (m.updates.isNotEmpty()) Badge(containerColor = C.accent, contentColor = Color.White) { Text("${m.updates.size}") } }) { Icon(Icons.Outlined.Update, null) }
            }, label = { Text("Updates") }, colors = colors)
            NavigationBarItem(m.tab == Tab.Settings, { m.tab = Tab.Settings }, { Icon(Icons.Outlined.Settings, null) }, label = { Text("Settings") }, colors = colors)
        }
    }) { pad ->
        Box(Modifier.padding(pad)) {
            when (m.tab) {
                Tab.Store -> StoreScreen(m)
                Tab.Updates -> UpdatesScreen(m)
                Tab.Settings -> SettingsScreen(m)
            }
        }
    }
}

// -------------------------------------------------------------------- sign in

@Composable
private fun SignIn(m: AppModel) {
    var server by rememberSaveable { mutableStateOf(m.session.server) }
    var email by rememberSaveable { mutableStateOf(m.session.email) }
    var password by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    val ready = server.isNotBlank() && email.isNotBlank() && password.isNotEmpty() && !busy
    fun go() { if (ready) { busy = true; error = null; m.signIn(server, email, password) { busy = false; error = it } } }
    Column(
        Modifier.fillMaxSize().safeDrawingPadding().imePadding().verticalScroll(rememberScrollState()).padding(28.dp),
        Arrangement.spacedBy(14.dp, Alignment.CenterVertically), Alignment.CenterHorizontally,
    ) {
        Column(Modifier.widthIn(max = 420.dp).fillMaxWidth(), Arrangement.spacedBy(14.dp)) {
            Image(painterResource(R.drawable.ic_launcher_foreground), null, Modifier.size(84.dp).clip(RoundedCornerShape(20.dp)).background(C.panel))
            Text("Apkyard", style = MaterialTheme.typography.headlineMedium)
            Text("Every app you build, one tap away.", color = C.dim)
            OutlinedTextField(server, { server = it }, Modifier.fillMaxWidth(), label = { Text("Server") }, placeholder = { Text("http://my-server:8860") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Next))
            OutlinedTextField(email, { email = it }, Modifier.fillMaxWidth(), label = { Text("Email") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email, imeAction = ImeAction.Next))
            OutlinedTextField(password, { password = it }, Modifier.fillMaxWidth(), label = { Text("Password") }, singleLine = true, visualTransformation = PasswordVisualTransformation(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Go), keyboardActions = KeyboardActions(onGo = { go() }))
            error?.let { Text(it, color = C.bad) }
            Pill(if (busy) "Signing in…" else "Sign in", enabled = ready) { go() }
            Text("Make your account in the web app first: open your server's address in a browser.", color = C.dim, fontSize = 13.sp)
        }
    }
}

// -------------------------------------------------------------------- store and updates

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun StoreScreen(m: AppModel) = PullToRefreshBox(m.loading, { m.refresh() }, Modifier.fillMaxSize()) {
    val apps = m.apps
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 24.dp)) {
        item { Text("Store", Modifier.padding(20.dp, 20.dp, 20.dp, 10.dp), style = MaterialTheme.typography.headlineMedium) }
        m.error?.let { item { Text(it, Modifier.padding(20.dp, 4.dp), color = C.bad) } }
        items(apps.orEmpty(), key = { it.pkg }) { AppRow(m, it, it.summary.ifEmpty { offered(it, m.beta)?.name.orEmpty() }) }
        if (apps != null && apps.isEmpty()) item { Box(Modifier.fillParentMaxSize()) { Nothing("Nothing here yet", "Apps show up here once they're published.") } }
    }
}

@Composable
private fun AppRow(m: AppModel, a: StoreApp, sub: String) = Row(
    Modifier.fillMaxWidth().clickable { m.show(a.pkg) }.padding(horizontal = 20.dp, vertical = 11.dp), Arrangement.spacedBy(14.dp), Alignment.CenterVertically,
) {
    AppIcon(m, a, 56.dp)
    Column(Modifier.weight(1f)) {
        Text(a.label, style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Text(sub, color = C.dim, fontSize = 14.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
        if (m.status(a) == Status.SignedDifferently) Text("Signed differently on this phone", color = C.beta, fontSize = 13.sp)
    }
    AppAction(m, a)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun UpdatesScreen(m: AppModel) = PullToRefreshBox(m.loading, { m.refresh() }, Modifier.fillMaxSize()) {
    val ups = m.updates
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 24.dp)) {
        item {
            Row(Modifier.fillMaxWidth().padding(20.dp, 20.dp, 20.dp, 10.dp), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                Text("Updates", style = MaterialTheme.typography.headlineMedium)
                if (ups.size > 1) Pill(if (m.updatingAll) "Updating…" else "Update all", enabled = !m.updatingAll) { m.updateAll() }
            }
        }
        m.error?.let { item { Text(it, Modifier.padding(20.dp, 4.dp), color = C.bad) } }
        if (ups.isEmpty() && m.apps != null) item { Box(Modifier.fillParentMaxSize(0.8f)) { Nothing("Everything's up to date", "New versions show up here, and in a notification.") } }
        items(ups, key = { it.first.pkg }) { (a, v) ->
            Column {
                AppRow(m, a, "${v.name} · ${bytes(v.size)}")
                if (v.notes.isNotBlank()) Box(Modifier.padding(start = 90.dp, end = 20.dp, bottom = 12.dp)) { Markdown(v.notes, C.dim) }
            }
        }
    }
}

// -------------------------------------------------------------------- one app

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun AppScreen(m: AppModel, a: StoreApp) {
    LaunchedEffect(a.pkg) { if (a.pkg !in m.versions) m.loadVersions(a.pkg) }
    val have = m.installed[a.pkg]
    val api = m.session.api()
    Column(Modifier.fillMaxSize().background(C.bg).statusBarsPadding()) {
        Row(Modifier.fillMaxWidth().padding(4.dp), Arrangement.SpaceBetween) {
            IconButton({ m.open = null }) { Icon(Icons.AutoMirrored.Outlined.ArrowBack, "Back") }
            if (have != null && a.pkg != LocalContext.current.packageName) {
                var menu by remember { mutableStateOf(false) }
                Box {
                    IconButton({ menu = true }) { Icon(Icons.Outlined.MoreVert, "More") }
                    DropdownMenu(menu, { menu = false }) { DropdownMenuItem({ Text("Uninstall") }, { menu = false; m.uninstall(a) }) }
                }
            }
        }
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(20.dp, 4.dp, 20.dp, 48.dp), verticalArrangement = Arrangement.spacedBy(20.dp)) {
            item {
                Row(horizontalArrangement = Arrangement.spacedBy(18.dp), verticalAlignment = Alignment.CenterVertically) {
                    AppIcon(m, a, 88.dp)
                    Column(Modifier.weight(1f), Arrangement.spacedBy(3.dp)) {
                        Text(a.label, style = MaterialTheme.typography.headlineSmall)
                        if (a.summary.isNotEmpty()) Text(a.summary, color = C.dim)
                        have?.let { h -> Text("On this phone: " + (m.versions[a.pkg]?.firstOrNull { it.code == h.code }?.name ?: "version ${h.code}"), color = C.dim, fontSize = 13.sp) }
                    }
                }
            }
            item { AppAction(m, a) }
            if (m.status(a) == Status.SignedDifferently) item {
                Text("The copy on this phone is signed with another key, so Android can't update it. You can replace it with the store's version.", color = C.beta, fontSize = 14.sp)
            }
            if (a.shots.isNotEmpty()) item {
                LazyRow(horizontalArrangement = Arrangement.spacedBy(10.dp)) { items(a.shots) { Box(Modifier.height(340.dp)) { Screenshot(api?.shot(a.pkg, it), 340.dp) } } }
            }
            if (a.description.isNotBlank()) item { Markdown(a.description) }
            item { Text("Versions", style = MaterialTheme.typography.titleLarge) }
            val list = m.versions[a.pkg]
            if (list == null) item { Text("Loading…", color = C.dim) }
            else items(list, key = { it.code }) { VersionCard(m, a, it) }
        }
    }
}

@Composable
private fun VersionCard(m: AppModel, a: StoreApp, v: Version) {
    val here = m.installed[a.pkg]?.code == v.code && !signedDifferently(a, m.installed[a.pkg], v)
    val tooNew = v.minSdk > m.sdk
    Column(Modifier.fillMaxWidth().border(1.dp, C.line, RoundedCornerShape(14.dp)).background(C.panel, RoundedCornerShape(14.dp)).padding(16.dp), Arrangement.spacedBy(8.dp)) {
        Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
            Text(v.name.ifEmpty { "?" }, style = MaterialTheme.typography.titleMedium)
            if (here) Tag("installed", C.good)
            if (v.channel == "beta") Tag("beta", C.beta)
            if (v.state == "yanked") Tag("not offered", C.bad)
        }
        Text(listOf("version code ${v.code}", bytes(v.size), ago(v.created)).filter { it.isNotEmpty() }.joinToString(" · "), color = C.dim, fontSize = 13.sp)
        if (v.notes.isNotBlank()) Markdown(v.notes)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            val w = m.work[a.pkg]
            when {
                here -> Unit
                tooNew -> Text("Needs Android ${androidName(v.minSdk)}", color = C.dim, fontSize = 13.sp)
                else -> Pill("Install", primary = false, enabled = w == null) { m.install(a, v) }
            }
            m.work["dl:${a.pkg}:${v.code}"]?.let { Working(it) } ?: TextButton({ m.download(a, v) }) { Text("Download", color = C.dim) }
        }
    }
}

// -------------------------------------------------------------------- settings

@Composable
private fun SettingsScreen(m: AppModel) {
    val context = LocalContext.current
    var notify by remember { mutableStateOf(m.session.notify) }
    var interval by remember { mutableIntStateOf(m.session.interval) }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok -> if (!ok) m.message = "Notifications are off for Apkyard in Android's settings." }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp), Arrangement.spacedBy(18.dp)) {
        Text("Settings", style = MaterialTheme.typography.headlineMedium)
        Toggle("New version notifications", "Tells you when an app you have gets a new version.", notify) {
            notify = it; m.session.notify = it
            if (it && Build.VERSION.SDK_INT >= 33 && !Notices.allowed(context)) ask.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("Check for updates", fontWeight = FontWeight.Medium)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf(15 to "15 min", 60 to "Hourly", 360 to "6 hours", 1440 to "Daily").forEach { (min, label) ->
                    FilterChip(interval == min, { interval = min; m.setInterval(min) }, { Text(label) })
                }
            }
        }
        Toggle("Include beta versions", "Offers versions marked as betas.", m.beta) { m.setBetaVersions(it) }
        HorizontalDivider(color = C.line)
        Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(m.session.email, fontWeight = FontWeight.Medium)
            Text(m.session.server, color = C.dim, fontSize = 14.sp)
        }
        Pill("Sign out", primary = false) { m.signOut() }
        Text("Apkyard ${BuildConfig.VERSION_NAME}. Every app you build, one tap away.", color = C.dim, fontSize = 13.sp)
        Spacer(Modifier.height(8.dp))
    }
}

@Composable
private fun Toggle(title: String, text: String, on: Boolean, set: (Boolean) -> Unit) = Row(Modifier.fillMaxWidth().clickable { set(!on) }, Arrangement.spacedBy(16.dp), Alignment.CenterVertically) {
    Column(Modifier.weight(1f)) {
        Text(title, fontWeight = FontWeight.Medium)
        Text(text, color = C.dim, fontSize = 14.sp)
    }
    Switch(on, set, colors = SwitchDefaults.colors(checkedTrackColor = C.accent, checkedThumbColor = Color.White, uncheckedTrackColor = C.panel2, uncheckedBorderColor = C.line))
}

// -------------------------------------------------------------------- dialogs

@Composable
private fun Dialogs(m: AppModel) {
    val context = LocalContext.current
    if (m.askPermission) AlertDialog(
        { m.askPermission = false }, containerColor = C.panel2,
        title = { Text("Let Apkyard install apps") },
        text = { Text("Android needs your OK once. On the next screen, turn on “Allow from this source”, then come back.") },
        confirmButton = { TextButton({ m.askPermission = false; context.startActivity(m.permissionSettings()) }) { Text("Open settings") } },
        dismissButton = { TextButton({ m.askPermission = false }) { Text("Not now", color = C.dim) } },
    )
    m.replace?.let { r ->
        val why = if (signedDifferently(r.app, r.installed, r.version)) "The copy on this phone is signed with another key" else "Version ${r.version.name} is older than the one on this phone"
        AlertDialog(
            { m.replace = null }, containerColor = C.panel2,
            title = { Text("Remove ${r.app.label} first?") },
            text = { Text("$why, so Android can only install it after removing ${r.app.label}. Its data on this phone will be deleted.") },
            confirmButton = { TextButton({ m.confirmReplace(r) }) { Text("Remove and install", color = C.bad) } },
            dismissButton = { TextButton({ m.replace = null }) { Text("Cancel", color = C.dim) } },
        )
    }
}
