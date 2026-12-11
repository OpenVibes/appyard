package com.openvibes.appyard.ui

import android.content.Intent
import android.net.Uri
import android.text.format.DateFormat
import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Code
import androidx.compose.material.icons.outlined.Language
import androidx.compose.material.icons.outlined.MoreVert
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material.icons.rounded.Star
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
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
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.openvibes.appyard.AppModel
import com.openvibes.appyard.Chart
import com.openvibes.appyard.Page
import com.openvibes.appyard.Reviews
import com.openvibes.appyard.Status
import com.openvibes.appyard.StoreApp
import com.openvibes.appyard.Tab
import com.openvibes.appyard.Version
import com.openvibes.appyard.alike
import com.openvibes.appyard.androidName
import com.openvibes.appyard.bytes
import com.openvibes.appyard.offered
import com.openvibes.appyard.permissionName
import com.openvibes.appyard.signedDifferently
import java.util.Date

@Composable
private fun day(seconds: Double): String = DateFormat.getMediumDateFormat(LocalContext.current).format(Date((seconds * 1000).toLong()))

@Composable
fun AppScreen(m: AppModel, a: StoreApp) {
    LaunchedEffect(a.pkg) {
        if (a.pkg !in m.versions) m.loadVersions(a.pkg)
        if (a.pkg !in m.reviews) m.loadReviews(a.pkg)
    }
    val context = LocalContext.current
    val v = offered(a, m.beta) ?: a.newest
    val all = m.versions[a.pkg]
    var viewing by remember { mutableStateOf<Int?>(null) }
    var rating by remember { mutableStateOf<Int?>(null) }
    var permissions by remember { mutableStateOf(false) }
    var everyVersion by rememberSaveable { mutableStateOf(false) }

    Column(Modifier.fillMaxSize().background(C.bg).statusBarsPadding()) {
        Row(Modifier.fillMaxWidth().padding(4.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton({ m.back() }) { Icon(Icons.AutoMirrored.Outlined.ArrowBack, "Back") }
            Box(Modifier.weight(1f))
            IconButton({ m.pages.clear(); m.query = ""; m.tab = Tab.Search }) { Icon(Icons.Outlined.Search, "Search") }
            if (a.pkg in m.installed && a.pkg != context.packageName) {
                var menu by remember { mutableStateOf(false) }
                Box {
                    IconButton({ menu = true }) { Icon(Icons.Outlined.MoreVert, "More") }
                    DropdownMenu(menu, { menu = false }, containerColor = C.panel2) { DropdownMenuItem({ Text("Uninstall") }, { menu = false; m.uninstall(a) }) }
                }
            }
        }
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 56.dp)) {
            item { Banner(m, a, Modifier.padding(horizontal = EDGE).fillMaxWidth().clip(RoundedCornerShape(18.dp))) }
            item {
                Row(Modifier.padding(EDGE, 20.dp, EDGE, 0.dp), Arrangement.spacedBy(18.dp), Alignment.CenterVertically) {
                    AppIcon(m, a, 80.dp)
                    Column(Modifier.weight(1f)) {
                        Text(a.label, style = MaterialTheme.typography.headlineSmall)
                        if (a.developer.isNotEmpty()) Text(a.developer, Modifier.clip(RoundedCornerShape(6.dp)).clickable { m.push(Page.Developer(a.developer)) }.padding(vertical = 2.dp), C.accent, fontWeight = FontWeight.Medium)
                        if (a.summary.isNotEmpty()) Text(a.summary, color = C.dim, fontSize = 13.sp)
                    }
                }
            }
            item { Facts(a, v) }
            item { Actions(m, a) }
            if (m.status(a) == Status.SignedDifferently) item {
                Text("The copy on this phone is signed with another key, so Android can't update it. You can replace it with the store's version.", Modifier.padding(EDGE, 12.dp, EDGE, 0.dp), C.beta, fontSize = 14.sp)
            }
            if (a.shots.isNotEmpty()) item {
                val api = m.session.api()
                LazyRow(Modifier.padding(top = 24.dp), contentPadding = PaddingValues(horizontal = EDGE), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    itemsIndexed(a.shots, key = { _, s -> s }) { i, s ->
                        val bmp = picture(api?.shot(a.pkg, s), 1100)
                        val h = 330.dp
                        Box(
                            Modifier.height(h).width(h * (bmp?.let { it.width.toFloat() / it.height } ?: 0.45f)).clip(RoundedCornerShape(14.dp)).background(C.panel2)
                                .border(1.dp, C.line, RoundedCornerShape(14.dp)).clickable { viewing = i }.semantics { contentDescription = "Screenshot ${i + 1} of ${a.shots.size}" },
                        ) { if (bmp != null) Image(bmp, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop) }
                    }
                }
            }
            item { Heading("About this app", Modifier.padding(top = 22.dp)) }
            item {
                var open by rememberSaveable { mutableStateOf(false) }
                var cut by remember { mutableStateOf(false) }
                Column(Modifier.padding(horizontal = EDGE).animateContentSize(), Arrangement.spacedBy(6.dp)) {
                    Markdown(a.description.ifBlank { a.summary.ifBlank { "No description yet." } }, maxLines = if (open) Int.MAX_VALUE else 6) { if (!open) cut = it }
                    if (cut) Text(if (open) "Show less" else "Read more", Modifier.clip(RoundedCornerShape(6.dp)).clickable { open = !open }.padding(vertical = 6.dp), C.accent, fontWeight = FontWeight.Medium)
                }
            }
            if (a.category.isNotEmpty()) item { Box(Modifier.padding(EDGE, 14.dp, EDGE, 0.dp)) { Chip(a.category, categoryIcon(a.category)) { m.push(Page.Category(a.category)) } } }
            if (v != null && v.notes.isNotBlank()) {
                item { Heading("What's new in ${v.name}", Modifier.padding(top = 18.dp)) }
                item { Box(Modifier.padding(horizontal = EDGE)) { Markdown(v.notes) } }
            }
            item { Heading("App info", Modifier.padding(top = 18.dp)) }
            item { Info(m, a, v, all) { permissions = true } }
            m.reviews[a.pkg]?.let { r -> ratings(r) { rating = it } }
            item { Heading("Version history", Modifier.padding(top = 18.dp)) }
            if (all == null) item { Text("Loading…", Modifier.padding(horizontal = EDGE), C.dim) }
            else {
                items(if (everyVersion) all else all.take(3), key = { it.code }) { VersionCard(m, a, it) }
                if (all.size > 3 && !everyVersion) item { TextButton({ everyVersion = true }, Modifier.padding(horizontal = EDGE - 12.dp)) { Text("Show all ${all.size} versions") } }
            }
            val links = listOfNotNull(Triple(Icons.Outlined.Language, "Website", a.site), Triple(Icons.Outlined.Code, "Source code", a.repo)).filter { it.third.startsWith("https://") || it.third.startsWith("http://") }
            if (links.isNotEmpty()) {
                item { Heading("Developer contact", Modifier.padding(top = 18.dp)) }
                items(links) { (icon, title, url) -> Contact(icon, title, url) }
            }
            val others = alike(m.apps.orEmpty(), a)
            if (others.isNotEmpty()) {
                item { Heading("You might also like", Modifier.padding(top = 18.dp)) }
                item { Tiles(m, others) }
            }
        }
    }
    viewing?.let { Viewer(m, a, it) { viewing = null } }
    rating?.let { n -> Rate(m, a, n) { rating = null } }
    if (permissions && v?.permissions != null) AlertDialog(
        { permissions = false }, containerColor = C.panel2, title = { Text("App permissions") },
        text = {
            Column(Modifier.heightIn(max = 420.dp).verticalScroll(rememberScrollState()), Arrangement.spacedBy(12.dp)) {
                Text("Version ${v.name} can ask for:", color = C.dim)
                v.permissions.forEach { p -> Column { Text(permissionName(p)); Text(p, color = C.dim, fontSize = 11.sp, fontFamily = FontFamily.Monospace, lineHeight = 15.sp) } }
            }
        },
        confirmButton = { TextButton({ permissions = false }) { Text("Close") } },
    )
}

/** Stars, downloads, size, version and Android, side by side. */
@Composable
private fun Facts(a: StoreApp, v: Version?) = Row(Modifier.padding(top = 18.dp).horizontalScroll(rememberScrollState()).padding(horizontal = EDGE - 14.dp).height(46.dp), verticalAlignment = Alignment.CenterVertically) {
    val cells = listOfNotNull(
        if (a.ratings > 0) oneDecimal(a.stars) to (if (a.ratings == 1) "1 rating" else "${a.ratings} ratings") else null,
        "${a.downloads}" to (if (a.downloads == 1) "download" else "downloads"),
        v?.let { bytes(it.size) to "size" }, v?.let { it.name to "version" }, v?.takeIf { it.minSdk > 0 }?.let { "${androidName(it.minSdk)}+" to "Android" },
    )
    cells.forEachIndexed { i, (top, under) ->
        if (i > 0) Box(Modifier.width(1.dp).height(28.dp).background(C.line2))
        Column(Modifier.padding(horizontal = 14.dp).heightIn(min = 46.dp), Arrangement.Center, Alignment.CenterHorizontally) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(top, fontWeight = FontWeight.SemiBold, maxLines = 1)
                if (i == 0 && a.ratings > 0) Icon(Icons.Rounded.Star, "stars", Modifier.padding(start = 2.dp).size(15.dp), C.accent)
            }
            Text(under, color = C.dim, fontSize = 12.sp, maxLines = 1)
        }
    }
}

/** The big buttons: install, update, open, and how an install is going. */
@Composable
private fun Actions(m: AppModel, a: StoreApp) {
    val wide = Modifier.fillMaxWidth().heightIn(min = 46.dp)
    Box(Modifier.padding(EDGE, 18.dp, EDGE, 0.dp).fillMaxWidth()) {
        val w = m.work[a.pkg]
        if (w != null) return@Box Row(wide, Arrangement.spacedBy(14.dp), Alignment.CenterVertically) {
            Column(Modifier.weight(1f), Arrangement.spacedBy(8.dp)) {
                Text(if (w.progress == null) "${w.label}…" else "${w.label}, ${(w.progress * 100).toInt()}%", color = C.dim, fontSize = 13.sp)
                val line = Modifier.fillMaxWidth().height(6.dp).clip(CircleShape)
                if (w.progress == null) LinearProgressIndicator(line, color = C.fill, trackColor = C.panel2)
                else LinearProgressIndicator({ w.progress }, line, color = C.fill, trackColor = C.panel2, drawStopIndicator = {})
            }
            IconButton({ m.stop(a.pkg) }) { Icon(Icons.Outlined.Close, "Cancel") }
        }
        val open = m.canLaunch(a.pkg)
        when (val s = m.status(a)) {
            Status.NotInstalled -> Pill("Install", modifier = wide) { offered(a, m.beta)?.let { m.install(a, it) } }
            is Status.Update -> Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                if (open) Pill("Open", primary = false, modifier = Modifier.weight(1f).heightIn(min = 46.dp)) { m.launchApp(a.pkg) }
                Pill("Update", modifier = Modifier.weight(1f).heightIn(min = 46.dp)) { m.install(a, s.to) }
            }
            Status.SignedDifferently -> Pill("Replace", primary = false, modifier = wide) { offered(a, m.beta)?.let { m.install(a, it) } }
            is Status.NeedsAndroid -> Text("Needs Android ${androidName(s.sdk)}", color = C.dim)
            Status.NotOffered -> Text("No version is offered right now.", color = C.dim)
            Status.UpToDate, Status.Newer -> if (open) Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Pill("Uninstall", primary = false, modifier = Modifier.weight(1f).heightIn(min = 46.dp)) { m.uninstall(a) }
                Pill("Open", modifier = Modifier.weight(1f).heightIn(min = 46.dp)) { m.launchApp(a.pkg) }
            } else Text("Installed", color = C.good, fontWeight = FontWeight.Medium)
        }
    }
}

@Composable
private fun Info(m: AppModel, a: StoreApp, v: Version?, all: List<Version>?, onPermissions: () -> Unit) {
    val have = m.installed[a.pkg]
    val cells = listOfNotNull(
        v?.let { "Version" to "${it.name} (${it.code})" }, v?.let { "Updated on" to day(it.created) },
        v?.let { "Download size" to bytes(it.size) }, v?.takeIf { it.minSdk > 0 }?.let { "Requires Android" to "${androidName(it.minSdk)} and up" },
        "Downloads" to "${a.downloads}", all?.minOfOrNull { it.created }?.let { "In the store since" to day(it) },
        a.developer.takeIf { it.isNotEmpty() }?.let { "Offered by" to it },
        v?.permissions?.let { "Permissions" to if (it.isEmpty()) "None" else "View ${it.size}" },
        have?.let { h -> "On this phone" to (all?.firstOrNull { it.code == h.code }?.name ?: "version ${h.code}") },
    )
    Column(Modifier.padding(horizontal = EDGE), Arrangement.spacedBy(16.dp)) {
        cells.chunked(2).forEach { two ->
            Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(16.dp)) {
                two.forEach { (k, x) ->
                    Column(Modifier.weight(1f)) {
                        Text(k, fontWeight = FontWeight.Medium, fontSize = 14.sp)
                        if (k == "Permissions" && x != "None") Text(x, Modifier.clip(RoundedCornerShape(6.dp)).clickable(onClick = onPermissions).padding(end = 12.dp, bottom = 6.dp), C.accent, fontSize = 14.sp) else Text(x, color = C.dim, fontSize = 14.sp)
                    }
                }
                if (two.size == 1) Box(Modifier.weight(1f))
            }
        }
        Column {
            Text("Package", fontWeight = FontWeight.Medium, fontSize = 14.sp)
            Text(a.pkg, color = C.dim, fontSize = 13.sp, fontFamily = FontFamily.Monospace)
        }
    }
}

@Composable
private fun Contact(icon: ImageVector, title: String, url: String) {
    val context = LocalContext.current
    Row(Modifier.fillMaxWidth().clickable { runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) } }.padding(horizontal = EDGE, vertical = 10.dp), Arrangement.spacedBy(18.dp), Alignment.CenterVertically) {
        Icon(icon, null, tint = C.dim)
        Column {
            Text(title, fontWeight = FontWeight.Medium)
            Text(url.substringAfter("://").trimEnd('/'), color = C.dim, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}

// -------------------------------------------------------------------- ratings

private fun androidx.compose.foundation.lazy.LazyListScope.ratings(r: Reviews, onRate: (Int) -> Unit) {
    item { Heading("Ratings and reviews", Modifier.padding(top = 18.dp)) }
    if (r.count > 0) item {
        Row(Modifier.padding(EDGE, 0.dp, EDGE, 16.dp), Arrangement.spacedBy(28.dp), Alignment.CenterVertically) {
            Column {
                Text(oneDecimal(r.avg), fontSize = 50.sp, lineHeight = 56.sp)
                Stars(r.avg)
                Text(if (r.count == 1) "1 rating" else "${r.count} ratings", Modifier.padding(top = 4.dp), C.dim, fontSize = 12.sp)
            }
            Column(Modifier.weight(1f), Arrangement.spacedBy(5.dp)) {
                val most = maxOf(1, r.bars.values.max())
                for (n in 5 downTo 1) Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text("$n", color = C.dim, fontSize = 12.sp)
                    Box(Modifier.weight(1f).height(8.dp).clip(CircleShape).background(C.panel2)) { Box(Modifier.fillMaxHeight().fillMaxWidth((r.bars[n] ?: 0).toFloat() / most).clip(CircleShape).background(C.fill)) }
                }
            }
        }
    }
    item {
        Column(Modifier.padding(horizontal = EDGE).fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(C.panel).padding(16.dp), Arrangement.spacedBy(6.dp)) {
            val mine = r.mine
            Text(if (mine != null) "Your rating" else "Rate this app", fontWeight = FontWeight.Medium)
            Text(mine?.text?.ifEmpty { null } ?: if (mine != null) "Tap a star to change it." else "Tell the developer what you think.", color = C.dim, fontSize = 13.sp)
            Pick(mine?.stars ?: 0, onRate)
        }
    }
    items(r.all.filter { !it.mine }) { x ->
        Column(Modifier.padding(EDGE, 18.dp, EDGE, 0.dp), Arrangement.spacedBy(6.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(34.dp).clip(CircleShape).background(C.tint), Alignment.Center) { Text(x.name.take(1).uppercase(), color = C.onTint, fontWeight = FontWeight.SemiBold) }
                Column {
                    Text(x.name, fontWeight = FontWeight.Medium, fontSize = 14.sp)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) { Stars(x.stars.toDouble(), 13.dp); Text(ago(x.updated), color = C.dim, fontSize = 12.sp) }
                }
            }
            if (x.text.isNotEmpty()) Text(x.text, color = C.soft, fontSize = 14.sp, lineHeight = 20.sp)
        }
    }
}

/** Five stars to tap. */
@Composable
private fun Pick(now: Int, onPick: (Int) -> Unit) = Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
    for (i in 1..5) IconButton({ onPick(i) }) { Icon(Icons.Rounded.Star, "$i star${if (i == 1) "" else "s"}", Modifier.size(36.dp), if (i <= now) C.accent else C.line2) }
}

@Composable
private fun Rate(m: AppModel, a: StoreApp, first: Int, close: () -> Unit) {
    val mine = m.reviews[a.pkg]?.mine
    var stars by remember { mutableIntStateOf(first) }
    var text by remember { mutableStateOf(mine?.text.orEmpty()) }
    AlertDialog(
        close, containerColor = C.panel2, title = { Text("Rate ${a.label}") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Pick(stars) { stars = it }
                OutlinedTextField(text, { text = it.take(2000) }, Modifier.fillMaxWidth(), label = { Text("What do you think? (optional)") }, minLines = 3, maxLines = 6)
            }
        },
        confirmButton = { TextButton({ m.rate(a.pkg, stars, text.trim()); close() }) { Text("Post") } },
        dismissButton = { if (mine != null) TextButton({ m.rate(a.pkg, 0, ""); close() }) { Text("Remove my rating", color = C.dim) } else TextButton(close) { Text("Cancel", color = C.dim) } },
    )
}

// -------------------------------------------------------------------- screenshots

@Composable
private fun Viewer(m: AppModel, a: StoreApp, first: Int, close: () -> Unit) = Dialog(close, DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
    val state = rememberPagerState(first) { a.shots.size }
    val api = m.session.api()
    Box(Modifier.fillMaxSize().background(Color(0xFF0B0A0C))) {
        HorizontalPager(state, Modifier.fillMaxSize(), key = { it }) { i ->
            Box(Modifier.fillMaxSize().safeDrawingPadding().padding(16.dp, 56.dp, 16.dp, 16.dp), Alignment.Center) {
                picture(api?.shot(a.pkg, a.shots[i]))?.let { Image(it, "Screenshot ${i + 1} of ${a.shots.size}", Modifier.aspectRatio(it.width.toFloat() / it.height).clip(RoundedCornerShape(16.dp)), contentScale = ContentScale.Crop) }
            }
        }
        Row(Modifier.fillMaxWidth().safeDrawingPadding().padding(4.dp), Arrangement.SpaceBetween, Alignment.CenterVertically) {
            IconButton(close) { Icon(Icons.Outlined.Close, "Close", tint = Color.White) }
            Text("${state.currentPage + 1} of ${a.shots.size}", Modifier.padding(end = 16.dp), Color.White, fontSize = 14.sp)
        }
    }
}

// -------------------------------------------------------------------- versions

@Composable
private fun VersionCard(m: AppModel, a: StoreApp, v: Version) {
    val here = m.installed[a.pkg]?.code == v.code && !signedDifferently(a, m.installed[a.pkg], v)
    val tooNew = v.minSdk > m.sdk
    Column(Modifier.padding(EDGE, 0.dp, EDGE, 10.dp).fillMaxWidth().border(1.dp, C.line, RoundedCornerShape(14.dp)).padding(16.dp, 14.dp, 16.dp, 8.dp), Arrangement.spacedBy(6.dp)) {
        Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
            Text(v.name.ifEmpty { "?" }, style = MaterialTheme.typography.titleMedium)
            if (here) Tag("installed", C.good)
            if (v.channel == "beta") Tag("beta", C.beta)
            if (v.state == "yanked") Tag("not offered", C.bad)
        }
        Text(listOf("version code ${v.code}", bytes(v.size), ago(v.created)).filter { it.isNotEmpty() }.joinToString(" · "), color = C.dim, fontSize = 13.sp)
        if (v.notes.isNotBlank()) Markdown(v.notes, C.dim)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            val w = m.work[a.pkg]
            when {
                here -> Unit
                tooNew -> Text("Needs Android ${androidName(v.minSdk)}", color = C.dim, fontSize = 13.sp)
                else -> TextButton({ m.install(a, v) }, enabled = w == null, contentPadding = PaddingValues(0.dp, 8.dp, 12.dp, 8.dp)) { Text("Install") }
            }
            m.work["dl:${a.pkg}:${v.code}"]?.let { Working(it) } ?: TextButton({ m.download(a, v) }, contentPadding = PaddingValues(0.dp, 8.dp, 12.dp, 8.dp)) { Text("Download", color = C.dim) }
        }
    }
}
