package com.example.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.outlined.DeleteSweep
import androidx.compose.material.icons.outlined.History
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.Visibility
import androidx.compose.material.icons.rounded.DarkMode
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.example.data.local.HaikuSettings
import com.example.domain.model.ChatMessage
import com.example.domain.model.ConnectionStatus
import com.example.ui.components.MessageBubble
import com.example.ui.theme.HaikuTheme

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsScreen(
    settings: HaikuSettings,
    deletedCount: Int,
    connectionStatus: ConnectionStatus,
    onBack: () -> Unit,
    onToggleDarkTheme: () -> Unit,
    onSetSaveDeleted: (Boolean) -> Unit,
    onSetSaveEditHistory: (Boolean) -> Unit,
    onSetShowDeletedBadge: (Boolean) -> Unit,
    onClearDeletedArchive: () -> Unit,
    modifier: Modifier = Modifier
) {
    BackHandler(onBack = onBack)
    val colors = HaikuTheme.colors
    var confirmClear by remember { mutableStateOf(false) }

    Scaffold(
        modifier = modifier.fillMaxSize(),
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = colors.appBar,
                    titleContentColor = colors.appBarContent,
                    navigationIconContentColor = colors.appBarContent
                ),
                navigationIcon = {
                    IconButton(
                        onClick = onBack,
                        modifier = Modifier.testTag("settings_back_button")
                    ) {
                        Icon(Icons.AutoMirrored.Rounded.ArrowBack, contentDescription = "Назад")
                    }
                },
                title = {
                    Text(
                        text = "Настройки HaikuGram",
                        style = MaterialTheme.typography.titleLarge
                    )
                }
            )
        }
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .verticalScroll(rememberScrollState())
                .padding(vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            // Live preview card showing exact 50% opacity + trash icon in timebar
            Surface(
                color = colors.chatWallpaperTop.copy(alpha = if (colors.isDark) 0.92f else 0.72f),
                shape = RoundedCornerShape(16.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp)
            ) {
                Column(
                    modifier = Modifier.padding(vertical = 12.dp, horizontal = 8.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    Text(
                        text = "Предпросмотр удалённых сообщений (50% прозрачность)",
                        style = MaterialTheme.typography.labelMedium,
                        color = if (colors.isDark) Color(0xFFA0B3C5) else Color(0xFF3E5A49),
                        modifier = Modifier.padding(horizontal = 10.dp, vertical = 2.dp)
                    )
                    val nowSec = remember { (System.currentTimeMillis() / 1000L).toInt() }
                    MessageBubble(
                        message = ChatMessage(
                            id = -10L,
                            chatId = 0L,
                            senderId = 1L,
                            senderName = "",
                            text = "Я ещё здесь, хоть и удалён",
                            date = nowSec - 180,
                            isOutgoing = false,
                            isEdited = true,
                            isDeleted = true
                        ),
                        showSenderName = false,
                        onClick = {},
                        onLongClick = {}
                    )
                    MessageBubble(
                        message = ChatMessage(
                            id = -11L,
                            chatId = 0L,
                            senderId = 2L,
                            senderName = "",
                            text = "Обычное сообщение для сравнения",
                            date = nowSec,
                            isOutgoing = true,
                            isRead = true,
                            isDeleted = false
                        ),
                        showSenderName = false,
                        onClick = {},
                        onLongClick = {}
                    )
                }
            }

            SettingsSectionCard(title = "Анти-удаление (TDLib + Room)") {
                SettingsSwitchRow(
                    icon = Icons.Outlined.Visibility,
                    title = "Показывать удалённые сообщения",
                    subtitle = "Перехватывать события UpdateDeleteMessages и отображать их с 50% прозрачностью",
                    checked = settings.saveDeletedMessages,
                    onCheckedChange = onSetSaveDeleted
                )
                HorizontalDivider(color = colors.divider, modifier = Modifier.padding(start = 56.dp))
                SettingsSwitchRow(
                    icon = Icons.Outlined.History,
                    title = "Сохранять историю правок",
                    subtitle = "Запоминать старый текст при редактировании сообщения",
                    checked = settings.saveEditHistory,
                    onCheckedChange = onSetSaveEditHistory
                )
                HorizontalDivider(color = colors.divider, modifier = Modifier.padding(start = 56.dp))
                SettingsSwitchRow(
                    icon = Icons.Outlined.DeleteSweep,
                    title = "Счётчик удалённых в списке чатов",
                    subtitle = "Показывать иконку корзины с количеством перехваченных сообщений",
                    checked = settings.showDeletedBadgeInList,
                    onCheckedChange = onSetShowDeletedBadge
                )
            }

            SettingsSectionCard(title = "Оформление") {
                SettingsSwitchRow(
                    icon = Icons.Rounded.DarkMode,
                    title = "Ночная тема",
                    subtitle = "Тёмная палитра Telegram Night",
                    checked = settings.darkTheme,
                    onCheckedChange = { onToggleDarkTheme() }
                )
            }

            SettingsSectionCard(title = "Хранилище и ядро") {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable(enabled = deletedCount > 0) { confirmClear = true }
                        .padding(horizontal = 16.dp, vertical = 14.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Icon(
                        imageVector = Icons.Outlined.DeleteSweep,
                        contentDescription = null,
                        tint = if (deletedCount > 0) colors.deletedTint else MaterialTheme.colorScheme.onSurfaceVariant
                    )
                    Spacer(modifier = Modifier.width(16.dp))
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = "Очистить архив удалённых",
                            style = MaterialTheme.typography.bodyLarge,
                            color = if (deletedCount > 0) colors.deletedTint else MaterialTheme.colorScheme.onSurfaceVariant
                        )
                        Text(
                            text = "Сейчас сохранено сообщений: $deletedCount",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                }
                HorizontalDivider(color = colors.divider, modifier = Modifier.padding(start = 56.dp))
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 14.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Icon(
                        imageVector = Icons.Outlined.Info,
                        contentDescription = null,
                        tint = MaterialTheme.colorScheme.primary
                    )
                    Spacer(modifier = Modifier.width(16.dp))
                    Column {
                        Text(
                            text = "HaikuGram 1.0 • TDLib 1.8.72",
                            style = MaterialTheme.typography.bodyLarge,
                            fontWeight = FontWeight.Medium,
                            color = MaterialTheme.colorScheme.onSurface
                        )
                        Text(
                            text = "Статус: ${connectionStatus.labelRu}",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                }
            }
        }
    }

    if (confirmClear) {
        AlertDialog(
            onDismissRequest = { confirmClear = false },
            title = { Text("Очистить архив удалённых?") },
            text = { Text("Все $deletedCount перехваченных сообщений будут удалены с устройства.") },
            confirmButton = {
                TextButton(
                    onClick = {
                        confirmClear = false
                        onClearDeletedArchive()
                    }
                ) {
                    Text("Очистить", color = colors.deletedTint)
                }
            },
            dismissButton = {
                TextButton(onClick = { confirmClear = false }) {
                    Text("Отмена")
                }
            }
        )
    }
}

@Composable
private fun SettingsSectionCard(
    title: String,
    content: @Composable () -> Unit
) {
    Surface(
        color = MaterialTheme.colorScheme.surface,
        tonalElevation = 1.dp,
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(modifier = Modifier.padding(vertical = 8.dp)) {
            Text(
                text = title,
                style = MaterialTheme.typography.labelLarge,
                color = MaterialTheme.colorScheme.primary,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp)
            )
            content()
        }
    }
}

@Composable
private fun SettingsSwitchRow(
    icon: ImageVector,
    title: String,
    subtitle: String,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clickable { onCheckedChange(!checked) }
            .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Icon(
            imageVector = icon,
            contentDescription = null,
            tint = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.size(24.dp)
        )
        Spacer(modifier = Modifier.width(16.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = title,
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurface
            )
            Spacer(modifier = Modifier.height(2.dp))
            Text(
                text = subtitle,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
        Spacer(modifier = Modifier.width(10.dp))
        Switch(
            checked = checked,
            onCheckedChange = onCheckedChange
        )
    }
}
