package com.example.ui.components

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.rounded.Done
import androidx.compose.material.icons.rounded.DoneAll
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.domain.model.ChatMessage
import com.example.ui.theme.HaikuTheme

@OptIn(ExperimentalFoundationApi::class)
@Composable
fun MessageBubble(
    message: ChatMessage,
    showSenderName: Boolean,
    replyPreview: String? = null,
    onClick: () -> Unit,
    onLongClick: () -> Unit,
    modifier: Modifier = Modifier
) {
    val colors = HaikuTheme.colors
    val isOut = message.isOutgoing
    val bubbleColor = if (isOut) colors.outgoingBubble else colors.incomingBubble
    val textColor = if (isOut) colors.outgoingText else colors.incomingText
    val metaColor = if (isOut) colors.outgoingMeta else colors.incomingMeta

    val bubbleShape = if (isOut) {
        RoundedCornerShape(topStart = 16.dp, topEnd = 16.dp, bottomStart = 16.dp, bottomEnd = 4.dp)
    } else {
        RoundedCornerShape(topStart = 16.dp, topEnd = 16.dp, bottomStart = 4.dp, bottomEnd = 16.dp)
    }

    Row(
        modifier = modifier
            .fillMaxWidth()
            .padding(horizontal = 10.dp, vertical = 2.5.dp),
        horizontalArrangement = if (isOut) Arrangement.End else Arrangement.Start
    ) {
        // Core HaikuGram feature: deleted messages render at EXACT 50% opacity
        // with a crisp trash can icon in the timebar!
        Surface(
            color = bubbleColor,
            shape = bubbleShape,
            shadowElevation = if (message.isDeleted) 0.dp else 1.dp,
            modifier = Modifier
                .widthIn(min = 84.dp, max = 300.dp)
                .graphicsLayer { alpha = if (message.isDeleted) 0.5f else 1f }
                .clip(bubbleShape)
                .combinedClickable(
                    onClick = onClick,
                    onLongClick = onLongClick
                )
                .testTag(if (message.isDeleted) "deleted_message_bubble_${message.id}" else "message_bubble_${message.id}")
        ) {
            Column(
                modifier = Modifier.padding(
                    start = 11.dp,
                    end = 10.dp,
                    top = 7.dp,
                    bottom = 6.dp
                )
            ) {
                if (showSenderName && !isOut && message.senderName.isNotBlank()) {
                    Text(
                        text = message.senderName,
                        style = MaterialTheme.typography.labelMedium,
                        fontWeight = FontWeight.SemiBold,
                        color = MaterialTheme.colorScheme.primary,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                    )
                    Spacer(modifier = Modifier.height(2.dp))
                }

                if (!replyPreview.isNullOrBlank()) {
                    Row(
                        modifier = Modifier
                            .padding(bottom = 5.dp)
                            .clip(RoundedCornerShape(6.dp))
                            .background(MaterialTheme.colorScheme.primary.copy(alpha = 0.12f))
                            .padding(horizontal = 8.dp, vertical = 4.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Box(
                            modifier = Modifier
                                .width(2.5.dp)
                                .height(20.dp)
                                .background(MaterialTheme.colorScheme.primary)
                        )
                        Spacer(modifier = Modifier.width(6.dp))
                        Text(
                            text = replyPreview,
                            style = MaterialTheme.typography.bodySmall,
                            color = textColor.copy(alpha = 0.85f),
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis
                        )
                    }
                }

                if (!message.mediaLabel.isNullOrBlank()) {
                    Text(
                        text = "[${message.mediaLabel}]",
                        style = MaterialTheme.typography.labelMedium,
                        fontWeight = FontWeight.Medium,
                        fontStyle = FontStyle.Italic,
                        color = MaterialTheme.colorScheme.primary
                    )
                    if (message.text.isNotBlank()) {
                        Spacer(modifier = Modifier.height(2.dp))
                    }
                }

                if (message.text.isNotBlank()) {
                    Text(
                        text = message.text,
                        style = MaterialTheme.typography.bodyLarge,
                        color = textColor
                    )
                }

                Spacer(modifier = Modifier.height(2.dp))

                // Timebar: trash icon (if deleted) + "изменено" (if edited) + HH:mm + checkmarks (if outgoing)
                Row(
                    modifier = Modifier.align(Alignment.End),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(3.dp)
                ) {
                    if (message.isDeleted) {
                        Icon(
                            imageVector = Icons.Outlined.Delete,
                            contentDescription = "Удалённое сообщение",
                            tint = metaColor,
                            modifier = Modifier
                                .size(13.dp)
                                .testTag("deleted_trash_icon_${message.id}")
                        )
                    }
                    if (message.isEdited) {
                        Text(
                            text = "изменено",
                            style = MaterialTheme.typography.labelSmall,
                            fontStyle = FontStyle.Italic,
                            fontSize = 10.5.sp,
                            color = metaColor
                        )
                    }
                    Text(
                        text = TimeFormatters.formatMessageTime(message.date),
                        style = MaterialTheme.typography.labelSmall,
                        fontSize = 11.sp,
                        color = metaColor
                    )
                    if (isOut) {
                        Icon(
                            imageVector = if (message.isRead) Icons.Rounded.DoneAll else Icons.Rounded.Done,
                            contentDescription = if (message.isRead) "Прочитано" else "Отправлено",
                            tint = metaColor,
                            modifier = Modifier.size(14.dp)
                        )
                    }
                }
            }
        }
    }
}

@Composable
fun DayHeaderChip(label: String, modifier: Modifier = Modifier) {
    val bg = if (HaikuTheme.colors.isDark) {
        Color(0xFF1A2532).copy(alpha = 0.85f)
    } else {
        Color(0xFF6B8A75).copy(alpha = 0.55f)
    }
    Box(
        modifier = modifier
            .fillMaxWidth()
            .padding(vertical = 8.dp),
        contentAlignment = Alignment.Center
    ) {
        Surface(
            color = bg,
            shape = RoundedCornerShape(12.dp)
        ) {
            Text(
                text = label,
                style = MaterialTheme.typography.labelMedium,
                color = Color.White,
                modifier = Modifier.padding(horizontal = 10.dp, vertical = 3.dp)
            )
        }
    }
}
