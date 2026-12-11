package com.openvibes.appyard.ui

import android.Manifest
import android.os.Build
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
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
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.automirrored.outlined.ArrowForward
import androidx.compose.material.icons.filled.Apps
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.outlined.AccountCircle
import androidx.compose.material.icons.outlined.Apps
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material.icons.outlined.Update
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.PrimaryTabRow
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Tab as TabItem
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.openvibes.appyard.AppModel
import com.openvibes.appyard.BuildConfig
import com.openvibes.appyard.Chart
import com.openvibes.appyard.Notices
import com.openvibes.appyard.Page
import com.openvibes.appyard.StoreApp
import com.openvibes.appyard.Tab
import com.openvibes.appyard.byCategory
import com.openvibes.appyard.bytes
import com.openvibes.appyard.lead
import com.openvibes.appyard.search

@Composable
fun Root(m: AppModel) {
    val snack = remember { SnackbarHostState() }
    LaunchedEffect(m.message) { m.message?.let { snack.showSnackbar(it); m.message = null } }
    Surface(Modifier.fillMaxSize(), color = C.bg, contentColor = C.text) {
        Box {
            if (!m.signedIn) SignIn(m) else Store(m)
            SnackbarHost(snack, Modifier.align(Alignment.BottomCenter).safeDrawingPadding().padding(bottom = 80.dp))
        }
    }
    Dialogs(m)
}

/** The tabs, with whatever's been opened on top of them. */
@Composable
private fun Store(m: AppModel) {
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {}
    val context = LocalContext.current
    LaunchedEffect(Unit) { if (Build.VERSION.SDK_INT >= 33 && m.session.notify && !Notices.allowed(context)) ask.launch(Manifest.permission.POST_NOTIFICATIONS) }
    BackHandler(m.pages.isEmpty() && (m.tab != Tab.Apps || m.section != 0)) { if (m.tab != Tab.Apps) m.tab = Tab.Apps else m.section = 0 }
    BackHandler(m.pages.isNotEmpty()) { m.back() }
    val kept = rememberSaveableStateHolder()  // where each page was scrolled to
    AnimatedContent(m.pages.size to m.pages.lastOrNull(), transitionSpec = {
        if (targetState.first > initialState.first) (fadeIn(tween(160)) + slideInVertically(tween(220)) { it / 24 }) togetherWith fadeOut(tween(90))
        else fadeIn(tween(160)) togetherWith fadeOut(tween(120))
    }, label = "page") { (depth, page) ->
        kept.SaveableStateProvider("$depth $page") {
            when (page) {
                null -> Tabs(m)
                is Page.OneApp -> m.apps?.firstOrNull { it.pkg == page.pkg }.let { if (it != null) AppScreen(m, it) else Titled(m, "") { if (m.apps != null) item { Text("This app isn't in the store any more.", Modifier.padding(EDGE), C.dim) } } }
                is Page.Category -> Titled(m, page.name) { items(Chart.Trending.of(m.apps.orEmpty().filter { it.category == page.name }), key = { it.pkg }) { AppRow(m, it) } }
                is Page.Developer -> {
                    val list = Chart.New.of(m.apps.orEmpty().filter { it.developer == page.name })
                    Titled(m, page.name) {
                        item { Text("${list.size} app${if (list.size == 1) "" else "s"} in this store", Modifier.padding(EDGE, 0.dp, EDGE, 16.dp), C.dim) }
                        items(list, key = { it.pkg }) { BigCard(m, it, modifier = Modifier.padding(EDGE, 0.dp, EDGE, 24.dp)) }
                    }
                }
            }
        }
    }
}

@Composable
private fun Titled(m: AppModel, title: String, content: androidx.compose.foundation.lazy.LazyListScope.() -> Unit) = Column(Modifier.fillMaxSize().background(C.bg).statusBarsPadding()) {
    Row(Modifier.fillMaxWidth().padding(4.dp), verticalAlignment = Alignment.CenterVertically) {
        IconButton({ m.back() }) { Icon(Icons.AutoMirrored.Outlined.ArrowBack, "Back") }
        Text(title, Modifier.padding(start = 8.dp), style = MaterialTheme.typography.titleLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(top = 8.dp, bottom = 56.dp), content = content)
}

@Composable
private fun Tabs(m: AppModel) {
    val kept = rememberSaveableStateHolder()
    Scaffold(containerColor = C.bg, bottomBar = {
        NavigationBar(containerColor = C.panel, tonalElevation = 0.dp) {
            val colors = NavigationBarItemDefaults.colors(selectedIconColor = C.onTint, selectedTextColor = C.text, indicatorColor = C.tint, unselectedIconColor = C.dim, unselectedTextColor = C.dim)
            NavigationBarItem(m.tab == Tab.Apps, { if (m.tab == Tab.Apps) m.section = 0; m.tab = Tab.Apps }, { Icon(if (m.tab == Tab.Apps) Icons.Filled.Apps else Icons.Outlined.Apps, null) }, label = { Text("Apps") }, colors = colors)
            NavigationBarItem(m.tab == Tab.Search, { m.tab = Tab.Search }, { Icon(if (m.tab == Tab.Search) Icons.Filled.Search else Icons.Outlined.Search, null) }, label = { Text("Search") }, colors = colors)
            NavigationBarItem(m.tab == Tab.Updates, { m.tab = Tab.Updates }, {
                BadgedBox({ if (m.updates.isNotEmpty()) Badge(containerColor = C.fill, contentColor = Color.White) { Text("${m.updates.size}") } }) { Icon(Icons.Outlined.Update, null) }
            }, label = { Text("Updates") }, colors = colors)
            NavigationBarItem(m.tab == Tab.You, { m.tab = Tab.You }, { Icon(Icons.Outlined.AccountCircle, null) }, label = { Text("You") }, colors = colors)
        }
    }) { pad ->
        Box(Modifier.padding(pad)) {
            kept.SaveableStateProvider(m.tab.name) {
                when (m.tab) {
                    Tab.Apps -> AppsScreen(m)
                    Tab.Search -> SearchScreen(m)
                    Tab.Updates -> UpdatesScreen(m)
                    Tab.You -> YouScreen(m)
                }
            }
        }
    }
}

// -------------------------------------------------------------------- apps

@Composable
private fun SearchPill(m: AppModel) = Row(Modifier.fillMaxWidth().padding(EDGE, 10.dp, 14.dp, 4.dp), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
    Row(
        Modifier.weight(1f).height(50.dp).clip(CircleShape).background(C.panel2).clickable(onClickLabel = "Search") { m.tab = Tab.Search }.padding(horizontal = 18.dp),
        Arrangement.spacedBy(12.dp), Alignment.CenterVertically,
    ) {
        Icon(Icons.Outlined.Search, null, Modifier.size(22.dp), C.dim)
        Text("Search apps", color = C.dim)
    }
    Box(Modifier.size(50.dp).clip(CircleShape).clickable { m.tab = Tab.You }.semantics { contentDescription = "Your account" }, Alignment.Center) { Avatar(m, 36) }
}

@Composable
fun Avatar(m: AppModel, size: Int) = Box(Modifier.size(size.dp).clip(CircleShape).background(C.fill), Alignment.Center) {
    Text(m.session.email.take(1).uppercase(), color = Color.White, fontWeight = FontWeight.SemiBold, fontSize = (size * 0.42f).sp)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun AppsScreen(m: AppModel) = Column(Modifier.fillMaxSize()) {
    val kept = rememberSaveableStateHolder()
    SearchPill(m)
    PrimaryTabRow(m.section, containerColor = C.bg, contentColor = C.accent) {
        listOf("For you", "Top charts", "Categories").forEachIndexed { i, t ->
            TabItem(m.section == i, { m.section = i }, selectedContentColor = C.accent, unselectedContentColor = C.dim, text = { Text(t, fontSize = 14.sp, fontWeight = FontWeight.Medium, maxLines = 1) })
        }
    }
    PullToRefreshBox(m.loading, { m.refresh() }, Modifier.fillMaxSize()) {
        val apps = m.apps
        kept.SaveableStateProvider(m.section) {
            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(top = 16.dp, bottom = 32.dp)) {
                m.error?.let { item { Text(it, Modifier.padding(EDGE, 0.dp, EDGE, 12.dp), color = C.bad) } }
                if (apps == null) return@LazyColumn
                if (apps.isEmpty()) return@LazyColumn item { Box(Modifier.fillParentMaxSize()) { Blank("Nothing here yet", "Apps show up here once they're published.") } }
                when (m.section) {
                    0 -> forYou(m, apps)
                    1 -> topCharts(m, apps)
                    else -> items(byCategory(apps), key = { it.first }) { (name, list) -> CategoryRow(m, name, list) }
                }
            }
        }
    }
}

private fun androidx.compose.foundation.lazy.LazyListScope.forYou(m: AppModel, apps: List<StoreApp>) {
    val ups = m.updates.size
    if (ups > 0) item {
        Row(
            Modifier.padding(EDGE, 0.dp, EDGE, 16.dp).fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(C.tint).clickable { m.tab = Tab.Updates }.padding(16.dp, 12.dp),
            Arrangement.SpaceBetween, Alignment.CenterVertically,
        ) {
            Text(if (ups == 1) "1 update is ready" else "$ups updates are ready", color = C.onTint, fontWeight = FontWeight.Medium)
            Icon(Icons.AutoMirrored.Outlined.ArrowForward, null, Modifier.size(20.dp), C.onTint)
        }
    }
    val big = lead(apps.filter { it.pkg != BuildConfig.APPLICATION_ID })
    if (big.isNotEmpty()) item {
        val state = rememberPagerState { big.size }
        HorizontalPager(state, contentPadding = PaddingValues(start = EDGE, end = 44.dp), pageSpacing = 14.dp, key = { big.getOrNull(it)?.pkg ?: it }) { i -> big.getOrNull(i)?.let { BigCard(m, it) } }
    }
    gap(22.dp)
    item { Heading("Trending now") { m.chart = Chart.Trending; m.section = 1 } }
    item {
        // three to a column, so a glance takes in a lot of apps
        val columns = Chart.Trending.of(apps).take(9).chunked(3)
        val w = minOf(LocalConfiguration.current.screenWidthDp - 48, 400)
        LazyRow { itemsIndexed(columns) { c, list -> Column(Modifier.width(w.dp)) { list.forEachIndexed { i, a -> AppRow(m, a, rank = c * 3 + i + 1, sub = a.category.ifEmpty { a.developer }) } } } }
    }
    val cats = byCategory(apps)
    if (cats.size > 1) {
        gap(22.dp)
        item { Heading("Browse the yard") { m.section = 2 } }
        item { Chips { cats.forEach { (c, _) -> Chip(c, categoryIcon(c)) { m.push(Page.Category(c)) } } } }
    }
    gap(22.dp)
    item { Heading("Fresh builds") { m.chart = Chart.New; m.section = 1 } }
    item {
        LazyRow(contentPadding = PaddingValues(horizontal = EDGE), horizontalArrangement = Arrangement.spacedBy(14.dp)) {
            items(Chart.New.of(apps).filter { it.newest != null }.take(8), key = { it.pkg }) { a -> BigCard(m, a, "Version ${a.newest!!.name}, ${ago(a.newest!!.created)}", Modifier.width(264.dp), button = false) }
        }
    }
    for ((c, list) in cats.filter { it.second.size > 1 }) {
        gap(22.dp)
        item { Heading(c) { m.push(Page.Category(c)) } }
        item { Tiles(m, Chart.Trending.of(list)) }
    }
    gap(22.dp)
    item { Heading("Every app") }
    items(apps, key = { "all " + it.pkg }) { AppRow(m, it) }
}

private fun androidx.compose.foundation.lazy.LazyListScope.topCharts(m: AppModel, apps: List<StoreApp>) {
    item { Chips { Chart.entries.forEach { Chip(it.title, on = m.chart == it) { m.chart = it } } } }
    item { Text(m.chart.says, Modifier.padding(EDGE, 12.dp, EDGE, 6.dp), C.dim, fontSize = 13.sp) }
    val list = m.chart.of(apps)
    itemsIndexed(list, key = { _, a -> a.pkg }) { i, a -> AppRow(m, a, rank = i + 1) }
    if (list.isEmpty()) item { Text("Nothing has been rated yet. Open an app and give it some stars.", Modifier.padding(EDGE, 12.dp), C.dim) }
}

// -------------------------------------------------------------------- search

@Composable
private fun SearchScreen(m: AppModel) = Column(Modifier.fillMaxSize()) {
    val focus = remember { FocusRequester() }
    val keys = LocalSoftwareKeyboardController.current
    LaunchedEffect(Unit) { if (m.query.isEmpty()) focus.requestFocus() }
    Row(Modifier.fillMaxWidth().padding(EDGE, 10.dp).height(50.dp).clip(CircleShape).background(C.panel2).padding(start = 18.dp, end = 4.dp), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) {
        Icon(Icons.Outlined.Search, null, Modifier.size(22.dp), C.dim)
        Box(Modifier.weight(1f)) {
            if (m.query.isEmpty()) Text("Search apps", color = C.dim)
            BasicTextField(
                m.query, { m.query = it }, Modifier.fillMaxWidth().focusRequester(focus).semantics { contentDescription = "Search apps" }, singleLine = true,
                textStyle = TextStyle(color = C.text, fontSize = 16.sp), cursorBrush = SolidColor(C.accent),
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search), keyboardActions = KeyboardActions(onSearch = { keys?.hide() }),
            )
        }
        if (m.query.isNotEmpty()) IconButton({ m.query = ""; focus.requestFocus() }) { Icon(Icons.Outlined.Close, "Clear", tint = C.dim) }
    }
    val apps = m.apps.orEmpty()
    val found = search(apps, m.query)
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 32.dp)) {
        if (m.query.isBlank()) {
            item { Heading("Trending") }
            items(Chart.Trending.of(apps).take(3), key = { it.pkg }) { AppRow(m, it) }
            val cats = byCategory(apps)
            if (cats.isNotEmpty()) item { Heading("Categories", Modifier.padding(top = 12.dp)) }
            items(cats, key = { it.first }) { (name, list) -> CategoryRow(m, name, list) }
        } else if (found.isEmpty()) item { Box(Modifier.fillParentMaxSize(0.7f)) { Blank("Nothing for “${m.query.trim()}”", "Try an app's name, its developer or a category.") } }
        else items(found, key = { it.pkg }) { AppRow(m, it) }
    }
}

// -------------------------------------------------------------------- updates

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun UpdatesScreen(m: AppModel) = PullToRefreshBox(m.loading, { m.refresh() }, Modifier.fillMaxSize()) {
    val ups = m.updates
    val have = m.apps.orEmpty().filter { it.pkg in m.installed && ups.none { u -> u.first.pkg == it.pkg } }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 24.dp)) {
        item {
            Row(Modifier.fillMaxWidth().padding(EDGE, 18.dp, EDGE, 8.dp), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                Column {
                    Text("Updates", style = MaterialTheme.typography.headlineSmall)
                    if (ups.isNotEmpty()) Text("${if (ups.size == 1) "1 app" else "${ups.size} apps"}, ${bytes(ups.sumOf { it.second.size })}", color = C.dim, fontSize = 13.sp)
                }
                if (ups.size > 1) Pill(if (m.updatingAll) "Updating…" else "Update all", enabled = !m.updatingAll) { m.updateAll() }
            }
        }
        m.error?.let { item { Text(it, Modifier.padding(EDGE, 4.dp), color = C.bad) } }
        if (ups.isEmpty() && m.apps != null && have.isEmpty()) item { Box(Modifier.fillParentMaxSize(0.8f)) { Blank("Nothing installed yet", "Apps you install from here show up on this page, with their updates.") } }
        else if (ups.isEmpty() && m.apps != null) item { Text("Everything's up to date.", Modifier.padding(EDGE, 4.dp, EDGE, 16.dp), C.dim) }
        items(ups, key = { it.first.pkg }) { (a, v) ->
            Column {
                AppRow(m, a, sub = "${v.name} · ${bytes(v.size)}")
                if (v.notes.isNotBlank()) Box(Modifier.padding(start = EDGE + 76.dp, end = EDGE, bottom = 14.dp)) { Markdown(v.notes, C.dim) }
            }
        }
        if (have.isNotEmpty()) item { Heading("On this phone", Modifier.padding(top = 12.dp)) }
        items(have, key = { it.pkg }) { AppRow(m, it) }
    }
}
