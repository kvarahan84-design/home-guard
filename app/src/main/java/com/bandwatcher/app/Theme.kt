package com.bandwatcher.app

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

object Palette {
    val Background = Color(0xFF0A0F14)
    val Card = Color(0xFF131B23)
    val CardHigh = Color(0xFF1C2732)
    val Ink = Color(0xFFE9F0F5)
    val Muted = Color(0xFF94A6B5)
    val Divider = Color(0xFF243240)

    val Teal = Color(0xFF3DD6B5)
    val OnTeal = Color(0xFF042620)
    val TealSoft = Color(0xFF123A33)
    val TealDeep = Color(0xFF86EDD6)
    val HeroGoodTop = Color(0xFF12594C)
    val HeroGoodBottom = Color(0xFF10232A)

    val Warn = Color(0xFFFFC266)
    val WarnSoft = Color(0xFF3B2A0F)
    val HeroWarnTop = Color(0xFF5C3F12)
    val HeroWarnBottom = Color(0xFF231C12)

    val Bad = Color(0xFFFF8078)

    // Signal quality, from best to worst. They differ in lightness as well as hue.
    val Excellent = Color(0xFF5BE3A4)
    val Good = Color(0xFF8FD0FF)
    val Fair = Color(0xFFFFC266)
    val Poor = Color(0xFFFF8078)
}

@Composable
fun BandWatcherTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = Palette.Teal,
            onPrimary = Palette.OnTeal,
            secondaryContainer = Palette.TealSoft,
            background = Palette.Background,
            onBackground = Palette.Ink,
            surface = Palette.Card,
            onSurface = Palette.Ink,
            surfaceVariant = Palette.CardHigh,
            onSurfaceVariant = Palette.Muted,
            surfaceContainerHigh = Palette.CardHigh,
            surfaceContainerHighest = Palette.CardHigh,
            outline = Color(0xFF4A5D6E),
            error = Palette.Bad,
        ),
        content = content,
    )
}
