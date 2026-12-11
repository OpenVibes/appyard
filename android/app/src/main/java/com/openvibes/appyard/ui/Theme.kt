package com.openvibes.appyard.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

/** The same two palettes as the web store: white or near-black, neutral greys, one magenta. */
@Immutable
class Palette(
    val bg: Color, val panel: Color, val panel2: Color, val line: Color, val line2: Color,
    val text: Color, val soft: Color, val dim: Color,
    /** Magenta for words and icons, for filled buttons, and as a tint behind either. */
    val accent: Color, val fill: Color, val tint: Color, val onTint: Color,
    val good: Color, val bad: Color, val beta: Color, val dark: Boolean,
)

private val Light = Palette(
    bg = Color(0xFFFFFFFF), panel = Color(0xFFF7F5F8), panel2 = Color(0xFFEFECF1), line = Color(0xFFE3DFE6), line2 = Color(0xFFC9C3CE),
    text = Color(0xFF1C1A1F), soft = Color(0xFF3D3942), dim = Color(0xFF625D69),
    accent = Color(0xFFC81F6F), fill = Color(0xFFC81F6F), tint = Color(0xFFFCE6F0), onTint = Color(0xFF8E0F4C),
    good = Color(0xFF137A3A), bad = Color(0xFFC0262D), beta = Color(0xFF8A5A00), dark = false,
)

private val Dark = Palette(
    bg = Color(0xFF131215), panel = Color(0xFF1C1A1F), panel2 = Color(0xFF26232A), line = Color(0xFF302C35), line2 = Color(0xFF4C4653),
    text = Color(0xFFF2EFF4), soft = Color(0xFFD3CED8), dim = Color(0xFFA49EAB),
    accent = Color(0xFFFF7FB8), fill = Color(0xFFD6307F), tint = Color(0xFF3D1529), onTint = Color(0xFFFFB3D3),
    good = Color(0xFF5BD88A), bad = Color(0xFFFF8080), beta = Color(0xFFF5C451), dark = true,
)

private val Local = staticCompositionLocalOf { Light }

/** The colours in use right now. */
val C: Palette @Composable get() = Local.current

@Composable
fun AppYardTheme(dark: Boolean, content: @Composable () -> Unit) {
    val p = if (dark) Dark else Light
    val scheme = (if (dark) darkColorScheme() else lightColorScheme()).copy(
        primary = p.accent, onPrimary = if (dark) p.bg else Color.White, secondary = p.accent, onSecondary = Color.White, tertiary = p.accent,
        background = p.bg, onBackground = p.text, surface = p.bg, onSurface = p.text, surfaceTint = p.bg,
        surfaceVariant = p.panel2, onSurfaceVariant = p.dim, surfaceContainer = p.panel, surfaceContainerHigh = p.panel2,
        surfaceContainerHighest = p.panel2, surfaceContainerLow = p.panel, surfaceContainerLowest = p.bg,
        outline = p.line2, outlineVariant = p.line, error = p.bad, onError = p.bg,
        secondaryContainer = p.tint, onSecondaryContainer = p.onTint, primaryContainer = p.tint, onPrimaryContainer = p.onTint,
        inverseSurface = p.text, inverseOnSurface = p.bg, inversePrimary = p.accent,
    )
    val t = Typography()
    CompositionLocalProvider(Local provides p) {
        MaterialTheme(
            colorScheme = scheme,
            typography = t.copy(
                headlineMedium = t.headlineMedium.copy(fontWeight = FontWeight.SemiBold, letterSpacing = (-0.5).sp),
                headlineSmall = t.headlineSmall.copy(fontWeight = FontWeight.SemiBold, letterSpacing = (-0.4).sp),
                titleLarge = t.titleLarge.copy(fontSize = 20.sp, fontWeight = FontWeight.SemiBold, letterSpacing = (-0.2).sp),
                titleMedium = t.titleMedium.copy(fontWeight = FontWeight.Medium, letterSpacing = 0.sp),
            ),
            content = content,
        )
    }
}
