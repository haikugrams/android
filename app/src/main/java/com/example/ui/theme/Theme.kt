package com.example.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color

@Immutable
data class HaikuColors(
    val appBar: Color,
    val appBarContent: Color,
    val chatWallpaperTop: Color,
    val chatWallpaperBottom: Color,
    val incomingBubble: Color,
    val outgoingBubble: Color,
    val incomingMeta: Color,
    val outgoingMeta: Color,
    val incomingText: Color,
    val outgoingText: Color,
    val divider: Color,
    val unreadBadge: Color,
    val unreadMuted: Color,
    val deletedTint: Color,
    val onlineDot: Color,
    val composerBg: Color,
    val drawerHeader: Color,
    val isDark: Boolean
)

private val LightHaikuColors = HaikuColors(
    appBar = TgLightAppBar,
    appBarContent = Color.White,
    chatWallpaperTop = TgLightChatWallpaperTop,
    chatWallpaperBottom = TgLightChatWallpaperBottom,
    incomingBubble = TgLightIncomingBubble,
    outgoingBubble = TgLightOutgoingBubble,
    incomingMeta = TgLightIncomingMeta,
    outgoingMeta = TgLightOutgoingMeta,
    incomingText = TgLightTextPrimary,
    outgoingText = TgLightTextPrimary,
    divider = TgLightDivider,
    unreadBadge = TgLightUnreadBadge,
    unreadMuted = TgLightUnreadMuted,
    deletedTint = HaikuDeletedAccent,
    onlineDot = HaikuOnlineGreen,
    composerBg = Color.White,
    drawerHeader = Color(0xFF5A8FBB),
    isDark = false
)

private val DarkHaikuColors = HaikuColors(
    appBar = TgDarkAppBar,
    appBarContent = TgDarkTextPrimary,
    chatWallpaperTop = TgDarkChatWallpaperTop,
    chatWallpaperBottom = TgDarkChatWallpaperBottom,
    incomingBubble = TgDarkIncomingBubble,
    outgoingBubble = TgDarkOutgoingBubble,
    incomingMeta = TgDarkIncomingMeta,
    outgoingMeta = TgDarkOutgoingMeta,
    incomingText = TgDarkTextPrimary,
    outgoingText = TgDarkTextPrimary,
    divider = TgDarkDivider,
    unreadBadge = TgDarkUnreadBadge,
    unreadMuted = TgDarkUnreadMuted,
    deletedTint = HaikuDeletedAccent,
    onlineDot = HaikuOnlineGreen,
    composerBg = TgDarkSurface,
    drawerHeader = Color(0xFF233040),
    isDark = true
)

private val LightColorScheme = lightColorScheme(
    primary = TgLightBlue,
    onPrimary = Color.White,
    primaryContainer = Color(0xFFD7EEFC),
    onPrimaryContainer = Color(0xFF0A3955),
    secondary = TgLightAppBar,
    onSecondary = Color.White,
    background = TgLightBackground,
    onBackground = TgLightTextPrimary,
    surface = TgLightSurface,
    onSurface = TgLightTextPrimary,
    surfaceVariant = TgLightSurfaceVariant,
    onSurfaceVariant = TgLightTextSecondary,
    outlineVariant = TgLightDivider,
    error = HaikuDeletedAccent,
    onError = Color.White
)

private val DarkColorScheme = darkColorScheme(
    primary = TgDarkBlueBright,
    onPrimary = Color(0xFF072136),
    primaryContainer = Color(0xFF203B56),
    onPrimaryContainer = Color(0xFFD2E8FF),
    secondary = TgDarkBlue,
    onSecondary = Color.White,
    background = TgDarkBackground,
    onBackground = TgDarkTextPrimary,
    surface = TgDarkSurface,
    onSurface = TgDarkTextPrimary,
    surfaceVariant = TgDarkSurfaceVariant,
    onSurfaceVariant = TgDarkTextSecondary,
    outlineVariant = TgDarkDivider,
    error = HaikuDeletedAccent,
    onError = Color.White
)

val LocalHaikuColors = staticCompositionLocalOf { LightHaikuColors }

object HaikuTheme {
    val colors: HaikuColors
        @Composable get() = LocalHaikuColors.current
}

@Composable
fun HaikuGramTheme(
    darkTheme: Boolean,
    content: @Composable () -> Unit
) {
    val colorScheme = if (darkTheme) DarkColorScheme else LightColorScheme
    val haikuColors = if (darkTheme) DarkHaikuColors else LightHaikuColors

    CompositionLocalProvider(LocalHaikuColors provides haikuColors) {
        MaterialTheme(
            colorScheme = colorScheme,
            typography = HaikuTypography,
            content = content
        )
    }
}
