package com.example.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.automirrored.rounded.Reply
import androidx.compose.material.icons.automirrored.rounded.Send
import androidx.compose.material.icons.outlined.ContentCopy
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.History
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.example.data.local.MessageEditHistoryEntity
import com.example.domain.model.ChatItem
import com.example.domain.model.ChatMessage
import com.example.ui.components.DayHeaderChip
import com.example.ui.components.MessageBubble
import com.example.ui.components.TelegramAvatar
import com.example.ui.components.TelegramChatWallpaper
import com.example.ui.components.TimeFormatters
import com.example.ui.theme.HaikuTheme
import kotlinx.coroutines.flow.Flow

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ChatDetailScreen(
    chat: ChatItem?,
    messages: List<ChatMessage>,
    replyingTo: ChatMessage?,
    editingMessage: ChatMessage?,
    showBackArrow: Boolean,
    onBack: () -> Unit,
    onSendOrEdit: (String) -> Unit,
    onReply: (ChatMessage?) -> Unit,
    onEdit: (ChatMessage?) -> Unit,
    onDelete: (Long, Boolean) -> Unit,
    observeEditHistory: (Long, Long) -> Flow<List<MessageEditHistoryEntity>>,
    modifier: Modifier = Modifier
) {
    BackHandler(enabled = showBackArrow, onBack = onBack)

    val colors = HaikuTheme.colors
    val clipboard = LocalClipboardManager.current
    var draft by remember(editingMessage?.id) {
        mutableStateOf(editingMessage?.text.orEmpty())
    }
    var selectedMessage by remember { mutableStateOf<ChatMessage?>(null) }
    val listState = rememberLazyListState()

    val messagesById = remember(messages) { messages.associateBy { it.id } }

    LaunchedEffect(messages.size, chat?.id) {
        if (messages.isNotEmpty()) {
            listState.scrollToItem(messages.lastIndex)
        }
    }

    Scaffold(
        modifier = modifier.fillMaxSize(),
        contentWindowInsets = WindowInsets(0, 0, 0, 0),
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = colors.appBar,
                    titleContentColor = colors.appBarContent,
                    navigationIconContentColor = colors.appBarContent
                ),
                navigationIcon = {
                    if (showBackArrow) {
                        IconButton(
                            onClick = onBack,
                            modifier = Modifier.testTag("chat_back_button")
                        ) {
                            Icon(
                                imageVector = Icons.AutoMirrored.Rounded.ArrowBack,
                                contentDescription = "Назад"
                            )
                        }
                    }
                },
                title = {
                    if (chat != null) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            TelegramAvatar(
                                title = chat.title,
                                initials = chat.initials,
                                avatarPath = chat.avatarPath,
                                id = chat.id,
                                size = 40.dp,
                                isSavedMessages = chat.isSavedMessages
                            )
                            Spacer(modifier = Modifier.width(12.dp))
                            Column {
                                Text(
                                    text = chat.title,
                                    style = MaterialTheme.typography.titleMedium,
                                    color = colors.appBarContent,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis
                                )
                                val subtitle = when {
                                    chat.deletedMessagesCount > 0 -> "Удалённых в архиве: ${chat.deletedMessagesCount}"
                                    chat.isSavedMessages -> "Облачное хранилище"
                                    chat.isOnline -> "в сети"
                                    else -> "был(а) недавно"
                                }
                                Text(
                                    text = subtitle,
                                    style = MaterialTheme.typography.bodySmall,
                                    color = if (chat.isOnline && chat.deletedMessagesCount == 0) {
                                        Color(0xFF9AD9FF)
                                    } else {
                                        colors.appBarContent.copy(alpha = 0.72f)
                                    }
                                )
                            }
                        }
                    }
                }
            )
        }
    ) { innerPadding ->
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
        ) {
            TelegramChatWallpaper()

            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .navigationBarsPadding()
                    .imePadding()
            ) {
                if (messages.isEmpty()) {
                    Box(
                        modifier = Modifier
                            .weight(1f)
                            .fillMaxWidth(),
                        contentAlignment = Alignment.Center
                    ) {
                        Surface(
                            color = colors.appBar.copy(alpha = 0.72f),
                            shape = RoundedCornerShape(16.dp)
                        ) {
                            Text(
                                text = "Сообщений пока нет",
                                color = Color.White,
                                style = MaterialTheme.typography.bodyMedium,
                                modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp)
                            )
                        }
                    }
                } else {
                    LazyColumn(
                        state = listState,
                        modifier = Modifier
                            .weight(1f)
                            .fillMaxWidth(),
                        contentPadding = PaddingValues(vertical = 8.dp)
                    ) {
                        itemsIndexed(messages, key = { _, m -> m.id }) { index, msg ->
                            val prev = messages.getOrNull(index - 1)
                            val showDayHeader = prev == null ||
                                TimeFormatters.dayKey(prev.date) != TimeFormatters.dayKey(msg.date)
                            if (showDayHeader && msg.date > 0) {
                                DayHeaderChip(TimeFormatters.formatDayHeader(msg.date))
                            }

                            val replyText = if (msg.replyToMessageId != 0L) {
                                messagesById[msg.replyToMessageId]?.text?.takeIf { it.isNotBlank() }
                                    ?: messagesById[msg.replyToMessageId]?.mediaLabel
                            } else null

                            MessageBubble(
                                message = msg,
                                showSenderName = chat?.isGroupOrChannel == true &&
                                    (prev == null || prev.senderId != msg.senderId || showDayHeader),
                                replyPreview = replyText,
                                onClick = { selectedMessage = msg },
                                onLongClick = { selectedMessage = msg }
                            )
                        }
                    }
                }

                // Reply / Edit Banner
                AnimatedVisibility(visible = replyingTo != null || editingMessage != null) {
                    Surface(
                        color = colors.composerBg,
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Column {
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(horizontal = 12.dp, vertical = 6.dp),
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Icon(
                                    imageVector = if (editingMessage != null) Icons.Outlined.Edit else Icons.AutoMirrored.Rounded.Reply,
                                    contentDescription = null,
                                    tint = MaterialTheme.colorScheme.primary,
                                    modifier = Modifier.size(20.dp)
                                )
                                Spacer(modifier = Modifier.width(10.dp))
                                Column(modifier = Modifier.weight(1f)) {
                                    Text(
                                        text = if (editingMessage != null) "Редактирование" else "В ответ ${replyingTo?.senderName.orEmpty()}",
                                        style = MaterialTheme.typography.labelMedium,
                                        color = MaterialTheme.colorScheme.primary,
                                        fontWeight = FontWeight.SemiBold
                                    )
                                    Text(
                                        text = (editingMessage?.text ?: replyingTo?.text).orEmpty()
                                            .ifBlank { editingMessage?.mediaLabel ?: replyingTo?.mediaLabel.orEmpty() },
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis
                                    )
                                }
                                IconButton(
                                    onClick = {
                                        onReply(null)
                                        onEdit(null)
                                    }
                                ) {
                                    Icon(Icons.Rounded.Close, contentDescription = "Отмена")
                                }
                            }
                            HorizontalDivider(color = colors.divider, thickness = 0.6.dp)
                        }
                    }
                }

                // Composer bar
                Surface(
                    color = colors.composerBg,
                    tonalElevation = 2.dp,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 10.dp, vertical = 6.dp),
                        verticalAlignment = Alignment.Bottom
                    ) {
                        Box(
                            modifier = Modifier
                                .weight(1f)
                                .padding(vertical = 10.dp, horizontal = 8.dp)
                        ) {
                            if (draft.isEmpty()) {
                                Text(
                                    text = "Сообщение",
                                    style = MaterialTheme.typography.bodyLarge,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            }
                            BasicTextField(
                                value = draft,
                                onValueChange = { draft = it },
                                textStyle = MaterialTheme.typography.bodyLarge.copy(
                                    color = MaterialTheme.colorScheme.onSurface
                                ),
                                cursorBrush = SolidColor(MaterialTheme.colorScheme.primary),
                                maxLines = 5,
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .testTag("message_composer_input")
                            )
                        }
                        Spacer(modifier = Modifier.width(6.dp))
                        IconButton(
                            onClick = {
                                if (draft.isNotBlank()) {
                                    onSendOrEdit(draft)
                                    draft = ""
                                }
                            },
                            modifier = Modifier
                                .size(48.dp)
                                .clip(CircleShape)
                                .background(
                                    if (draft.isNotBlank()) MaterialTheme.colorScheme.primary
                                    else Color.Transparent
                                )
                                .testTag("send_message_button")
                        ) {
                            Icon(
                                imageVector = if (editingMessage != null) Icons.Rounded.Check else Icons.AutoMirrored.Rounded.Send,
                                contentDescription = if (editingMessage != null) "Сохранить" else "Отправить",
                                tint = if (draft.isNotBlank()) Color.White else MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                    }
                }
            }
        }
    }

    selectedMessage?.let { msg ->
        val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
        val editHistory by observeEditHistory(msg.chatId, msg.id).collectAsStateWithLifecycle(initialValue = emptyList())

        ModalBottomSheet(
            onDismissRequest = { selectedMessage = null },
            sheetState = sheetState,
            containerColor = MaterialTheme.colorScheme.surface
        ) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 20.dp)
                    .padding(bottom = 28.dp)
            ) {
                if (msg.isDeleted) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(
                            imageVector = Icons.Outlined.Delete,
                            contentDescription = null,
                            tint = colors.deletedTint
                        )
                        Spacer(modifier = Modifier.width(8.dp))
                        Text(
                            text = "Перехваченное удалённое сообщение",
                            style = MaterialTheme.typography.titleMedium,
                            color = colors.deletedTint
                        )
                    }
                    Spacer(modifier = Modifier.height(10.dp))
                    Text(
                        text = "Отправлено: ${TimeFormatters.formatDateTimeSeconds(msg.date)}",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                    Text(
                        text = "Удалено: ${TimeFormatters.formatDateTimeMillis(msg.deletedAt)}",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                    Spacer(modifier = Modifier.height(12.dp))
                    HorizontalDivider(color = colors.divider)
                    Spacer(modifier = Modifier.height(8.dp))
                }

                if (editHistory.isNotEmpty()) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(
                            imageVector = Icons.Outlined.History,
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.primary,
                            modifier = Modifier.size(18.dp)
                        )
                        Spacer(modifier = Modifier.width(6.dp))
                        Text(
                            text = "История изменений",
                            style = MaterialTheme.typography.labelLarge,
                            color = MaterialTheme.colorScheme.primary
                        )
                    }
                    Spacer(modifier = Modifier.height(6.dp))
                    editHistory.forEach { entry ->
                        Surface(
                            color = MaterialTheme.colorScheme.surfaceVariant,
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(vertical = 3.dp)
                        ) {
                            Column(modifier = Modifier.padding(10.dp)) {
                                Text(
                                    text = entry.previousText,
                                    style = MaterialTheme.typography.bodyMedium,
                                    color = MaterialTheme.colorScheme.onSurface
                                )
                                Text(
                                    text = TimeFormatters.formatDateTimeMillis(entry.versionTimestamp),
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            }
                        }
                    }
                    Spacer(modifier = Modifier.height(8.dp))
                    HorizontalDivider(color = colors.divider)
                }

                if (!msg.isDeleted) {
                    SheetActionRow(
                        icon = Icons.AutoMirrored.Rounded.Reply,
                        label = "Ответить",
                        onClick = {
                            onReply(msg)
                            selectedMessage = null
                        }
                    )
                }

                if (msg.text.isNotBlank()) {
                    SheetActionRow(
                        icon = Icons.Outlined.ContentCopy,
                        label = "Копировать текст",
                        onClick = {
                            clipboard.setText(AnnotatedString(msg.text))
                            selectedMessage = null
                        }
                    )
                }

                if (msg.isOutgoing && !msg.isDeleted && msg.mediaLabel == null) {
                    SheetActionRow(
                        icon = Icons.Outlined.Edit,
                        label = "Изменить",
                        onClick = {
                            onEdit(msg)
                            selectedMessage = null
                        }
                    )
                }

                if (!msg.isDeleted) {
                    SheetActionRow(
                        icon = Icons.Outlined.Delete,
                        label = "Удалить у всех (останется в HaikuGram)",
                        tint = colors.deletedTint,
                        onClick = {
                            onDelete(msg.id, true)
                            selectedMessage = null
                        }
                    )
                }
            }
        }
    }
}

@Composable
private fun SheetActionRow(
    icon: androidx.compose.ui.graphics.vector.ImageVector,
    label: String,
    tint: Color = MaterialTheme.colorScheme.onSurface,
    onClick: () -> Unit
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .height(50.dp)
            .clip(RoundedCornerShape(10.dp))
            .clickable(onClick = onClick)
            .padding(horizontal = 8.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Icon(imageVector = icon, contentDescription = null, tint = tint, modifier = Modifier.size(22.dp))
        Spacer(modifier = Modifier.width(14.dp))
        Text(
            text = label,
            style = MaterialTheme.typography.bodyLarge,
            color = tint,
            fontSize = 15.sp
        )
    }
}
