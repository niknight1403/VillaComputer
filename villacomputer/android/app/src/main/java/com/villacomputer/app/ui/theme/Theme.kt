package com.villacomputer.app.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color

@Immutable
data class VillaSemanticColors(
    val oledBackground: Color,
    val graphiteSurface: Color,
    val graphiteElevated: Color,
    val border: Color,
    val cyan: Color,
    val green: Color,
    val amber: Color,
    val red: Color,
    val mutedText: Color,
    val isDark: Boolean,
)

private val DarkSemantic = VillaSemanticColors(
    oledBackground = Color(0xFF04060A),
    graphiteSurface = Color(0xFF0C1018),
    graphiteElevated = Color(0xFF141B28),
    border = Color(0xFF1E293B),
    cyan = Color(0xFF22D3EE),
    green = Color(0xFF10B981),
    amber = Color(0xFFF59E0B),
    red = Color(0xFFEF4444),
    mutedText = Color(0xFF94A3B8),
    isDark = true,
)

private val LightSemantic = VillaSemanticColors(
    oledBackground = Color(0xFFF1F5F9),
    graphiteSurface = Color(0xFFFFFFFF),
    graphiteElevated = Color(0xFFE2E8F0),
    border = Color(0xFFCBD5E1),
    cyan = Color(0xFF0891B2),
    green = Color(0xFF059669),
    amber = Color(0xFFD97706),
    red = Color(0xFFDC2626),
    mutedText = Color(0xFF475569),
    isDark = false,
)

val LocalVillaColors = staticCompositionLocalOf { DarkSemantic }

private val DarkColorScheme = darkColorScheme(
    primary = Color(0xFF22D3EE),
    onPrimary = Color(0xFF03131A),
    secondary = Color(0xFF10B981),
    onSecondary = Color(0xFF031A12),
    tertiary = Color(0xFFF59E0B),
    error = Color(0xFFEF4444),
    background = Color(0xFF04060A),
    surface = Color(0xFF0C1018),
    surfaceVariant = Color(0xFF141B28),
    outline = Color(0xFF1E293B),
    onBackground = Color(0xFFF1F5F9),
    onSurface = Color(0xFFF1F5F9),
    onSurfaceVariant = Color(0xFF94A3B8),
)

private val LightColorScheme = lightColorScheme(
    primary = Color(0xFF0891B2),
    onPrimary = Color.White,
    secondary = Color(0xFF059669),
    onSecondary = Color.White,
    tertiary = Color(0xFFD97706),
    error = Color(0xFFDC2626),
    background = Color(0xFFF1F5F9),
    surface = Color(0xFFFFFFFF),
    surfaceVariant = Color(0xFFE2E8F0),
    outline = Color(0xFFCBD5E1),
    onBackground = Color(0xFF0F172A),
    onSurface = Color(0xFF0F172A),
    onSurfaceVariant = Color(0xFF475569),
)

@Composable
fun VillaComputerTheme(
    darkTheme: Boolean = true,
    content: @Composable () -> Unit,
) {
    val semantic = if (darkTheme) DarkSemantic else LightSemantic
    CompositionLocalProvider(LocalVillaColors provides semantic) {
        MaterialTheme(
            colorScheme = if (darkTheme) DarkColorScheme else LightColorScheme,
            content = content,
        )
    }
}
