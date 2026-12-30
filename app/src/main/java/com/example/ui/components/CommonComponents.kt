package com.example.ui.components

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Bookmark
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import com.example.ui.theme.HaikuAvatarColors
import com.example.ui.theme.HaikuTheme
import java.io.File
import kotlin.math.abs

@Composable
fun TelegramAvatar(
    title: String,
    initials: String,
    avatarPath: String?,
    id: Long,
    size: Dp = 52.dp,
    isSavedMessages: Boolean = false,
    isOnline: Boolean = false,
    modifier: Modifier = Modifier
) {
    val bgColor = if (isSavedMessages) {
        Color(0xFF4CA5E8)
    } else {
        HaikuAvatarColors[abs(id.toInt()) % HaikuAvatarColors.size]
    }
    val onlineDotColor = HaikuTheme.colors.onlineDot
    val ringColor = androidx.compose.material3.MaterialTheme.colorScheme.surface

    Box(modifier = modifier.size(size)) {
        val validFile = avatarPath?.let { File(it) }?.takeIf { it.exists() && it.length() > 0 }
        if (isSavedMessages) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .clip(CircleShape)
                    .background(
                        Brush.verticalGradient(listOf(Color(0xFF67C1F5), Color(0xFF3E95DC)))
                    ),
                contentAlignment = Alignment.Center
            ) {
                Icon(
                    imageVector = Icons.Rounded.Bookmark,
                    contentDescription = "Избранное",
                    tint = Color.White,
                    modifier = Modifier.size(size * 0.5f)
                )
            }
        } else if (validFile != null) {
            AsyncImage(
                model = validFile,
                contentDescription = title,
                contentScale = ContentScale.Crop,
                modifier = Modifier
                    .fillMaxSize()
                    .clip(CircleShape)
            )
        } else {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .clip(CircleShape)
                    .background(
                        Brush.verticalGradient(
                            listOf(bgColor.copy(alpha = 0.88f), bgColor)
                        )
                    ),
                contentAlignment = Alignment.Center
            ) {
                Text(
                    text = initials,
                    color = Color.White,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = (size.value * 0.36f).sp
                )
            }
        }

        if (isOnline && !isSavedMessages) {
            Box(
                modifier = Modifier
                    .align(Alignment.BottomEnd)
                    .size(14.dp)
                    .clip(CircleShape)
                    .background(ringColor),
                contentAlignment = Alignment.Center
            ) {
                Box(
                    modifier = Modifier
                        .size(10.dp)
                        .clip(CircleShape)
                        .background(onlineDotColor)
                )
            }
        }
    }
}

@Composable
fun TelegramChatWallpaper(modifier: Modifier = Modifier) {
    val colors = HaikuTheme.colors
    val doodleColor = if (colors.isDark) {
        Color(0xFF213042).copy(alpha = 0.55f)
    } else {
        Color(0xFF7DA38B).copy(alpha = 0.16f)
    }

    Canvas(
        modifier = modifier
            .fillMaxSize()
            .background(
                Brush.verticalGradient(
                    listOf(colors.chatWallpaperTop, colors.chatWallpaperBottom)
                )
            )
    ) {
        val stepX = 88.dp.toPx()
        val stepY = 88.dp.toPx()
        var row = 0
        var y = 24.dp.toPx()
        while (y < size.height + stepY) {
            val offsetX = if (row % 2 == 0) 16.dp.toPx() else 60.dp.toPx()
            var x = offsetX
            var col = 0
            while (x < size.width + stepX) {
                when ((row + col) % 4) {
                    0 -> drawCircle(
                        color = doodleColor,
                        radius = 7.dp.toPx(),
                        center = Offset(x, y),
                        style = Stroke(width = 1.4.dp.toPx())
                    )
                    1 -> drawRoundRect(
                        color = doodleColor,
                        topLeft = Offset(x - 8.dp.toPx(), y - 6.dp.toPx()),
                        size = androidx.compose.ui.geometry.Size(16.dp.toPx(), 12.dp.toPx()),
                        cornerRadius = androidx.compose.ui.geometry.CornerRadius(4.dp.toPx()),
                        style = Stroke(width = 1.4.dp.toPx())
                    )
                    2 -> {
                        // Tiny haiku wave line
                        drawLine(
                            color = doodleColor,
                            start = Offset(x - 10.dp.toPx(), y + 2.dp.toPx()),
                            end = Offset(x + 10.dp.toPx(), y - 4.dp.toPx()),
                            strokeWidth = 1.3.dp.toPx()
                        )
                        drawCircle(
                            color = doodleColor,
                            radius = 2.5.dp.toPx(),
                            center = Offset(x + 10.dp.toPx(), y - 4.dp.toPx())
                        )
                    }
                    else -> drawCircle(
                        color = doodleColor,
                        radius = 2.2.dp.toPx(),
                        center = Offset(x, y)
                    )
                }
                x += stepX
                col++
            }
            y += stepY
            row++
        }
    }
}
