package com.openvibes.appyard.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowForward
import androidx.compose.material.icons.automirrored.outlined.Chat
import androidx.compose.material.icons.outlined.Build
import androidx.compose.material.icons.outlined.Code
import androidx.compose.material.icons.outlined.Description
import androidx.compose.material.icons.outlined.FavoriteBorder
import androidx.compose.material.icons.outlined.Palette
import androidx.compose.material.icons.outlined.PlayCircleOutline
import androidx.compose.material.icons.outlined.School
import androidx.compose.material.icons.outlined.SportsEsports
import androidx.compose.material.icons.outlined.Widgets
import androidx.compose.material.icons.rounded.Star
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.openvibes.appyard.AppModel
import com.openvibes.appyard.Page
import com.openvibes.appyard.Status
import com.openvibes.appyard.StoreApp
import com.openvibes.appyard.bytes
import java.util.Locale

// The pieces the store's pages are made of, the same ones as on the web.

/** The space at the edges of the screen. */
val EDGE = 20.dp

fun oneDecimal(n: Double): String = String.format(Locale.US, "%.1f", n)

fun categoryIcon(c: String): ImageVector = when (c.lowercase()) {
    "productivity" -> Icons.Outlined.Description
    "tools", "utilities" -> Icons.Outlined.Build
    "developer tools" -> Icons.Outlined.Code
    "entertainment", "music" -> Icons.Outlined.PlayCircleOutline
    "art & design" -> Icons.Outlined.Palette
    "communication" -> Icons.AutoMirrored.Outlined.Chat
    "education" -> Icons.Outlined.School
    "games" -> Icons.Outlined.SportsEsports
    "health" -> Icons.Outlined.FavoriteBorder
    else -> Icons.Outlined.Widgets
}

@Composable
fun Heading(title: String, modifier: Modifier = Modifier, onMore: (() -> Unit)? = null) = Row(
    modifier.fillMaxWidth().then(if (onMore != null) Modifier.clickable(onClickLabel = "See all", onClick = onMore) else Modifier).padding(horizontal = EDGE, vertical = 10.dp).semantics { heading() },
    Arrangement.SpaceBetween, Alignment.CenterVertically,
) {
    Text(title, style = MaterialTheme.typography.titleLarge)
    if (onMore != null) Icon(Icons.AutoMirrored.Outlined.ArrowForward, null, Modifier.size(22.dp), C.dim)
}

@Composable
fun Stars(n: Double, size: Dp = 16.dp) = Row(Modifier.clearAndSetSemantics { contentDescription = "${oneDecimal(n)} out of 5 stars" }) {
    for (i in 1..5) Icon(Icons.Rounded.Star, null, Modifier.size(size), if (i <= Math.round(n)) C.accent else C.line2)
}

/** "4.5★ · 8.2 MB", and where the app stands on this phone. */
@Composable
fun Meta(m: AppModel, a: StoreApp) = Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
    if (a.ratings > 0) Row(verticalAlignment = Alignment.CenterVertically) {
        Text(oneDecimal(a.stars), color = C.dim, fontSize = 12.sp)
        Icon(Icons.Rounded.Star, "stars", Modifier.padding(start = 2.dp).size(12.dp), C.dim)
    }
    val s = m.status(a)
    when {
        s is Status.Update -> Text("Update ready", color = C.accent, fontSize = 12.sp, maxLines = 1)
        s == Status.SignedDifferently -> Text("Signed differently here", color = C.beta, fontSize = 12.sp, maxLines = 1)
        a.pkg in m.installed -> Text("Installed", color = C.good, fontSize = 12.sp, maxLines = 1)
        else -> Text(a.newest?.let { bytes(it.size) } ?: "No version offered", color = C.dim, fontSize = 12.sp, maxLines = 1)
    }
}

/** Icon, name and facts on one line, with a place number in a chart. */
@Composable
fun AppRow(m: AppModel, a: StoreApp, rank: Int? = null, sub: String? = null, button: Boolean = true, modifier: Modifier = Modifier) = Row(
    modifier.fillMaxWidth().clickable { m.show(a.pkg) }.padding(horizontal = EDGE, vertical = 10.dp), Arrangement.spacedBy(16.dp), Alignment.CenterVertically,
) {
    if (rank != null) Text("$rank", Modifier.width(16.dp), C.dim, fontSize = 15.sp, textAlign = TextAlign.Center)
    AppIcon(m, a, 60.dp)
    Column(Modifier.weight(1f)) {
        Text(a.label, style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Text(sub ?: listOf(a.developer, a.category).filter { it.isNotEmpty() }.joinToString(" · ").ifEmpty { a.summary }, color = C.dim, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Meta(m, a)
    }
    if (button) AppAction(m, a)
}

/** A banner with the app under it. */
@Composable
fun BigCard(m: AppModel, a: StoreApp, note: String? = null, modifier: Modifier = Modifier, button: Boolean = true) = Column(
    modifier.clip(RoundedCornerShape(16.dp)).clickable { m.show(a.pkg) }, Arrangement.spacedBy(12.dp),
) {
    Banner(m, a, Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)))
    Row(Modifier.padding(bottom = 6.dp), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) {
        AppIcon(m, a, 44.dp)
        Column(Modifier.weight(1f)) {
            Text(a.label, style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(note ?: a.summary, color = C.dim, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (!button) Meta(m, a)
        }
        if (button) AppAction(m, a)
    }
}

/** Just the icon and the name. */
@Composable
fun Tile(m: AppModel, a: StoreApp) = Column(Modifier.width(104.dp).clip(RoundedCornerShape(22.dp)).clickable { m.show(a.pkg) }.padding(bottom = 6.dp)) {
    AppIcon(m, a, 104.dp)
    Text(a.label, Modifier.padding(top = 8.dp), fontSize = 13.sp, lineHeight = 17.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
    Meta(m, a)
}

@Composable
fun Tiles(m: AppModel, apps: List<StoreApp>) = LazyRow(contentPadding = PaddingValues(horizontal = EDGE), horizontalArrangement = Arrangement.spacedBy(16.dp)) { items(apps, key = { it.pkg }) { Tile(m, it) } }

@Composable
fun Chip(text: String, icon: ImageVector? = null, on: Boolean = false, onClick: () -> Unit) = Row(
    Modifier.clip(RoundedCornerShape(10.dp)).then(if (on) Modifier.background(C.tint) else Modifier.border(1.dp, C.line2, RoundedCornerShape(10.dp)))
        .clickable(onClick = onClick).heightIn(min = 40.dp).padding(horizontal = 14.dp, vertical = 8.dp),
    Arrangement.spacedBy(8.dp), Alignment.CenterVertically,
) {
    if (icon != null) Icon(icon, null, Modifier.size(18.dp), C.accent)
    Text(text, color = if (on) C.onTint else C.text, fontSize = 14.sp, style = MaterialTheme.typography.titleMedium.copy(fontSize = 14.sp))
}

@Composable
fun Chips(content: @Composable () -> Unit) = Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = EDGE), Arrangement.spacedBy(8.dp)) { content() }

@Composable
fun CategoryRow(m: AppModel, name: String, apps: List<StoreApp>) = Row(
    Modifier.fillMaxWidth().clickable { m.push(Page.Category(name)) }.padding(horizontal = EDGE, vertical = 10.dp), Arrangement.spacedBy(16.dp), Alignment.CenterVertically,
) {
    Box(Modifier.size(52.dp).clip(RoundedCornerShape(14.dp)).background(C.tint), Alignment.Center) { Icon(categoryIcon(name), null, tint = C.onTint) }
    Column(Modifier.weight(1f)) {
        Text(name, style = MaterialTheme.typography.titleMedium)
        Text("${apps.size} app${if (apps.size == 1) "" else "s"}", color = C.dim, fontSize = 13.sp)
    }
    Row(horizontalArrangement = Arrangement.spacedBy((-10).dp)) { apps.take(4).forEach { Box(Modifier.border(2.dp, C.bg, RoundedCornerShape(9.dp)).padding(2.dp)) { AppIcon(m, it, 34.dp) } } }
}

fun LazyListScope.gap(h: Dp) = item { Box(Modifier.height(h)) }
