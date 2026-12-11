package com.openvibes.appyard.ui

// Signing in, the You tab and the store's questions.

import android.Manifest
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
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
import com.openvibes.appyard.AppModel
import com.openvibes.appyard.BuildConfig
import com.openvibes.appyard.Notices
import com.openvibes.appyard.R
import com.openvibes.appyard.Version
import com.openvibes.appyard.signedDifferently
import com.openvibes.appyard.Theme

@Composable
fun SignIn(m: AppModel) {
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
            Image(painterResource(R.drawable.ic_launcher_foreground), null, Modifier.size(84.dp).clip(RoundedCornerShape(20.dp)).background(Color(0xFF131215)))
            Text("AppYard", style = MaterialTheme.typography.headlineMedium)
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

@Composable
fun YouScreen(m: AppModel) {
    val context = LocalContext.current
    var notify by remember { mutableStateOf(m.session.notify) }
    var interval by remember { mutableIntStateOf(m.session.interval) }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok -> if (!ok) m.message = "Notifications are off for AppYard in Android's settings." }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(EDGE, 18.dp), Arrangement.spacedBy(24.dp)) {
        Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(C.panel).padding(16.dp), Arrangement.spacedBy(14.dp), Alignment.CenterVertically) {
            Avatar(m, 48)
            Column(Modifier.weight(1f)) {
                Text(m.session.email, style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(m.session.server.substringAfter("://"), color = C.dim, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("Theme", fontWeight = FontWeight.Medium)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { Theme.entries.forEach { t -> Chip(t.name, on = m.theme == t) { m.pickTheme(t) } } }
        }
        Toggle("New version notifications", "Tells you when an app you have gets a new version.", notify) {
            notify = it; m.session.notify = it
            if (it && Build.VERSION.SDK_INT >= 33 && !Notices.allowed(context)) ask.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("Check for updates", fontWeight = FontWeight.Medium)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf(15 to "15 min", 60 to "Hourly", 360 to "6 hours", 1440 to "Daily").forEach { (min, label) -> Chip(label, on = interval == min) { interval = min; m.setInterval(min) } }
            }
        }
        Toggle("Include beta versions", "Offers versions marked as betas.", m.beta) { m.setBetaVersions(it) }
        HorizontalDivider(color = C.line)
        Pill("Sign out", primary = false) { m.signOut() }
        Text("AppYard ${BuildConfig.VERSION_NAME}. Every app you build, one tap away.", color = C.dim, fontSize = 13.sp)
    }
}

@Composable
private fun Toggle(title: String, text: String, on: Boolean, set: (Boolean) -> Unit) = Row(Modifier.fillMaxWidth().clickable { set(!on) }, Arrangement.spacedBy(16.dp), Alignment.CenterVertically) {
    Column(Modifier.weight(1f)) {
        Text(title, fontWeight = FontWeight.Medium)
        Text(text, color = C.dim, fontSize = 14.sp)
    }
    Switch(on, set, colors = SwitchDefaults.colors(checkedTrackColor = C.fill, checkedThumbColor = Color.White, uncheckedTrackColor = C.panel2, uncheckedBorderColor = C.line2, uncheckedThumbColor = C.dim))
}

@Composable
fun Dialogs(m: AppModel) {
    val context = LocalContext.current
    if (m.askPermission) AlertDialog(
        { m.askPermission = false }, containerColor = C.panel2,
        title = { Text("Let AppYard install apps") },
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
