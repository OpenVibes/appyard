package com.openvibes.appyard.ui

import android.content.Context
import android.graphics.BitmapFactory
import android.text.format.DateUtils
import android.util.LruCache
import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.openvibes.appyard.AppModel
import com.openvibes.appyard.Status
import com.openvibes.appyard.StoreApp
import com.openvibes.appyard.Work
import com.openvibes.appyard.androidName
import com.openvibes.appyard.offered
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/** Near-black ground, neutral greys, one magenta accent, green for "up to date". */
object C {
    val bg = Color(0xFF0E0D10)
    val panel = Color(0xFF17151A)
    val panel2 = Color(0xFF1F1C23)
    val line = Color(0xFF2C2831)
    val text = Color(0xFFF4F1F5)
    val dim = Color(0xFFA39EA8)
    val accent = Color(0xFFE5398A)
    val good = Color(0xFF4ADE80)
    val bad = Color(0xFFFF6B6B)
    val beta = Color(0xFFFBBF24)
}

@Composable
fun AppYardTheme(content: @Composable () -> Unit) {
    val scheme = darkColorScheme(
        primary = C.accent, onPrimary = Color.White, secondary = C.accent, onSecondary = Color.White,
        background = C.bg, onBackground = C.text, surface = C.bg, onSurface = C.text,
        surfaceVariant = C.panel, onSurfaceVariant = C.dim, surfaceContainer = C.panel, surfaceContainerHigh = C.panel2,
        surfaceContainerHighest = C.panel2, surfaceContainerLow = C.panel, surfaceContainerLowest = C.bg,
        outline = C.line, outlineVariant = C.line, error = C.bad, onError = C.bg,
        secondaryContainer = C.panel2, onSecondaryContainer = C.text, primaryContainer = C.panel2, onPrimaryContainer = C.text,
    )
    val t = Typography()
    MaterialTheme(
        colorScheme = scheme,
        typography = t.copy(
            headlineMedium = t.headlineMedium.copy(fontWeight = FontWeight.Bold, letterSpacing = (-0.6).sp),
            headlineSmall = t.headlineSmall.copy(fontWeight = FontWeight.Bold, letterSpacing = (-0.4).sp),
            titleMedium = t.titleMedium.copy(fontWeight = FontWeight.SemiBold),
        ),
        content = content,
    )
}

// -------------------------------------------------------------------- pictures

private val memory = object : LruCache<String, ImageBitmap>(48 shl 20) {
    override fun sizeOf(key: String, value: ImageBitmap) = value.width * value.height * 4
}

/** Icons and screenshots have content-addressed names, so a picture on disk never goes stale. */
private fun loadPicture(context: Context, url: String): ImageBitmap? = runCatching {
    val name = MessageDigest.getInstance("SHA-256").digest(url.toByteArray()).joinToString("") { "%02x".format(it) }.take(40)
    val file = File(File(context.cacheDir, "pictures").apply { mkdirs() }, name)
    if (!file.exists()) {
        val c = URL(url).openConnection() as HttpURLConnection
        c.connectTimeout = 8000
        c.readTimeout = 20000
        try {
            if (c.responseCode != 200) return@runCatching null
            val tmp = File.createTempFile("pic", null, file.parentFile)
            c.inputStream.use { i -> tmp.outputStream().use { i.copyTo(it) } }
            tmp.renameTo(file)
        } finally {
            c.disconnect()
        }
    }
    BitmapFactory.decodeFile(file.path)?.asImageBitmap()
}.getOrNull()

@Composable
fun picture(url: String?): ImageBitmap? {
    val context = LocalContext.current.applicationContext
    val bmp by produceState(url?.let { memory.get(it) }, url) {
        if (url == null || value != null) return@produceState
        for (wait in listOf(0L, 2_000L, 10_000L)) {  // the network may come and go
            delay(wait)
            val got = withContext(Dispatchers.IO) { loadPicture(context, url) } ?: continue
            memory.put(url, got)
            value = got
            break
        }
    }
    return bmp
}

@Composable
fun AppIcon(m: AppModel, a: StoreApp, size: Dp) {
    val bmp = picture(a.iconSha?.let { m.session.api()?.icon(it) })
    Box(Modifier.size(size).clip(RoundedCornerShape(size * 0.23f)).background(C.panel2), Alignment.Center) {
        if (bmp != null) Image(bmp, null, Modifier.fillMaxSize()) else Text(a.label.take(1).uppercase(), color = C.dim, fontSize = (size.value * 0.4f).sp)
    }
}

@Composable
fun Screenshot(url: String?, height: Dp) {
    val bmp = picture(url)
    Box(Modifier.heightIn(max = height).aspectRatio(bmp?.let { it.width.toFloat() / it.height } ?: 0.5f, matchHeightConstraintsFirst = true).clip(RoundedCornerShape(14.dp)).background(C.panel2)) {
        if (bmp != null) Image(bmp, "Screenshot", Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
    }
}

// -------------------------------------------------------------------- pieces

@Composable
fun Tag(text: String, color: Color) = Text(
    text, color = color, fontSize = 12.sp, fontWeight = FontWeight.SemiBold,
    modifier = Modifier.background(color.copy(alpha = 0.13f), RoundedCornerShape(99.dp)).padding(horizontal = 9.dp, vertical = 2.dp),
)

@Composable
fun Pill(text: String, primary: Boolean = true, enabled: Boolean = true, onClick: () -> Unit) = Button(
    onClick = onClick, enabled = enabled,
    colors = ButtonDefaults.buttonColors(
        containerColor = if (primary) C.accent else C.panel2, contentColor = if (primary) Color.White else C.text,
        disabledContainerColor = C.panel2, disabledContentColor = C.dim,
    ),
    contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 18.dp, vertical = 8.dp),
) { Text(text, fontWeight = FontWeight.SemiBold, maxLines = 1) }

@Composable
fun Working(w: Work, onStop: (() -> Unit)? = null) = Row(
    Modifier.clip(RoundedCornerShape(99.dp)).then(if (onStop != null) Modifier.clickable(onClickLabel = "Cancel", onClick = onStop) else Modifier).padding(horizontal = 10.dp, vertical = 8.dp).animateContentSize(),
    Arrangement.spacedBy(10.dp), Alignment.CenterVertically,
) {
    if (w.progress == null) CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.5.dp)
    else CircularProgressIndicator({ w.progress }, Modifier.size(22.dp), strokeWidth = 2.5.dp, trackColor = C.line)
    Text(if (w.progress == null) w.label else "${(w.progress * 100).toInt()}%", color = C.dim, fontSize = 13.sp)
    if (onStop != null) Text("✕", color = C.dim, fontSize = 13.sp)
}

/** The one button for an app: Install, Update, Open, or why there isn't one. */
@Composable
fun AppAction(m: AppModel, a: StoreApp) {
    m.work[a.pkg]?.let { return Working(it) { m.stop(a.pkg) } }
    when (val s = m.status(a)) {
        Status.NotInstalled -> Pill("Install") { offered(a, m.beta)?.let { m.install(a, it) } }
        is Status.Update -> Pill("Update") { m.install(a, s.to) }
        Status.SignedDifferently -> Pill("Replace", primary = false) { offered(a, m.beta)?.let { m.install(a, it) } }
        is Status.NeedsAndroid -> Text("Needs Android ${androidName(s.sdk)}", color = C.dim, fontSize = 13.sp)
        Status.NotOffered -> Text("Not offered", color = C.dim, fontSize = 13.sp)
        Status.UpToDate, Status.Newer -> if (m.canLaunch(a.pkg)) Pill("Open", primary = false) { m.launchApp(a.pkg) } else Text("Installed", color = C.good, fontSize = 13.sp)
    }
}

@Composable
fun Nothing(title: String, text: String, action: (@Composable () -> Unit)? = null) = Box(Modifier.fillMaxSize().padding(32.dp), Alignment.Center) {
    Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text(title, style = MaterialTheme.typography.titleLarge, textAlign = TextAlign.Center)
        Text(text, color = C.dim, textAlign = TextAlign.Center)
        if (action != null) Box(Modifier.padding(top = 8.dp)) { action() }
    }
}

fun ago(seconds: Double): String =
    if (seconds <= 0) "" else DateUtils.getRelativeTimeSpanString((seconds * 1000).toLong(), System.currentTimeMillis(), DateUtils.MINUTE_IN_MILLIS).toString()

/** Release notes and descriptions: bullets, headings, **bold** and `code`; everything else is plain text. */
@Composable
fun Markdown(src: String, color: Color = C.text) = Text(buildAnnotatedString {
    val re = Regex("""\*\*(.+?)\*\*|`([^`]+)`|\[([^]]+)]\([^)]+\)""")
    src.trim().lines().forEachIndexed { i, raw ->
        if (i > 0) append('\n')
        val heading = Regex("""^#{1,4}\s+(.*)""").find(raw)?.groupValues?.get(1)
        val line = heading ?: Regex("""^\s*[-*]\s+(.*)""").find(raw)?.let { "•  " + it.groupValues[1] } ?: raw
        withStyle(SpanStyle(fontWeight = if (heading != null) FontWeight.SemiBold else null)) {
            var at = 0
            for (m in re.findAll(line)) {
                append(line.substring(at, m.range.first))
                val (bold, code, link) = m.destructured
                when {
                    bold.isNotEmpty() -> withStyle(SpanStyle(fontWeight = FontWeight.SemiBold)) { append(bold) }
                    code.isNotEmpty() -> withStyle(SpanStyle(fontFamily = FontFamily.Monospace)) { append(code) }
                    else -> append(link)
                }
                at = m.range.last + 1
            }
            append(line.substring(at))
        }
    }
}, color = color, lineHeight = 22.sp)
