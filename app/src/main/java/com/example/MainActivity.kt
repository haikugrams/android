package com.example

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.example.domain.model.AppDestination
import com.example.domain.model.AuthUiState
import com.example.ui.HaikuGramViewModel
import com.example.ui.components.TelegramChatWallpaper
import com.example.ui.screens.AuthScreen
import com.example.ui.screens.ChatDetailScreen
import com.example.ui.screens.ChatListScreen
import com.example.ui.screens.DeletedArchiveScreen
import com.example.ui.screens.SettingsScreen
import com.example.ui.theme.HaikuGramTheme
import com.example.ui.theme.HaikuTheme

class MainActivity : ComponentActivity() {

    private val viewModel: HaikuGramViewModel by viewModels {
        HaikuGramViewModel.factory(application as HaikuGramApp)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val settings by viewModel.settings.collectAsStateWithLifecycle()
            HaikuGramTheme(darkTheme = settings.darkTheme) {
                HaikuGramRoot(viewModel = viewModel)
            }
        }
    }
}

@Composable
private fun HaikuGramRoot(viewModel: HaikuGramViewModel) {
    val authState by viewModel.authState.collectAsStateWithLifecycle()
    val connectionStatus by viewModel.connectionStatus.collectAsStateWithLifecycle()
    val currentUser by viewModel.currentUser.collectAsStateWithLifecycle()
    val chats by viewModel.filteredChats.collectAsStateWithLifecycle()
    val searchQuery by viewModel.searchQuery.collectAsStateWithLifecycle()
    val activeChatId by viewModel.activeChatId.collectAsStateWithLifecycle()
    val activeMessages by viewModel.activeMessages.collectAsStateWithLifecycle()
    val destination by viewModel.destination.collectAsStateWithLifecycle()
    val settings by viewModel.settings.collectAsStateWithLifecycle()
    val deletedArchive by viewModel.allDeletedArchive.collectAsStateWithLifecycle()
    val replyingTo by viewModel.replyingTo.collectAsStateWithLifecycle()
    val editingMessage by viewModel.editingMessage.collectAsStateWithLifecycle()
    val transientError by viewModel.transientError.collectAsStateWithLifecycle()

    val snackbarHostState = remember { SnackbarHostState() }

    LaunchedEffect(transientError) {
        val error = transientError
        if (!error.isNullOrBlank()) {
            snackbarHostState.showSnackbar(error)
            viewModel.clearError()
        }
    }

    Box(modifier = Modifier.fillMaxSize()) {
        if (authState !is AuthUiState.Ready) {
            AuthScreen(
                authState = authState,
                isDarkTheme = settings.darkTheme,
                savedApiId = settings.telegramApiId,
                savedApiHash = settings.telegramApiHash,
                onToggleTheme = viewModel::toggleDarkTheme,
                onSaveCredentials = viewModel::saveApiCredentials,
                onEditCredentials = viewModel::openCredentialsEditor,
                onSubmitPhone = viewModel::submitPhone,
                onSubmitCode = viewModel::submitCode,
                onSubmitPassword = viewModel::submitPassword,
                onSubmitRegistration = viewModel::submitRegistration,
                onRetry = viewModel::retryStartTdLib
            )
        } else {
            val activeChat = remember(chats, activeChatId) {
                chats.firstOrNull { it.id == activeChatId }
            }

            when (destination) {
                AppDestination.DELETED_ARCHIVE -> {
                    DeletedArchiveScreen(
                        deletedMessages = deletedArchive,
                        onBack = { viewModel.navigateTo(AppDestination.CHATS) },
                        onOpenChat = { chatId -> viewModel.openChat(chatId) },
                        onDeleteOneForever = viewModel::permanentlyDeleteArchived,
                        onClearAll = viewModel::clearAllDeletedArchive
                    )
                }

                AppDestination.SETTINGS -> {
                    SettingsScreen(
                        settings = settings,
                        deletedCount = deletedArchive.size,
                        connectionStatus = connectionStatus,
                        onBack = { viewModel.navigateTo(AppDestination.CHATS) },
                        onToggleDarkTheme = viewModel::toggleDarkTheme,
                        onSetSaveDeleted = viewModel::setSaveDeletedMessages,
                        onSetSaveEditHistory = viewModel::setSaveEditHistory,
                        onSetShowDeletedBadge = viewModel::setShowDeletedBadge,
                        onClearDeletedArchive = viewModel::clearAllDeletedArchive
                    )
                }

                AppDestination.CHATS, AppDestination.CHAT_DETAIL -> {
                    BoxWithConstraints(modifier = Modifier.fillMaxSize()) {
                        val isExpanded = maxWidth >= 700.dp

                        if (isExpanded) {
                            // Adaptive tablet/foldable List-Detail layout
                            Row(modifier = Modifier.fillMaxSize()) {
                                ChatListScreen(
                                    chats = chats,
                                    selectedChatId = activeChatId,
                                    currentUser = currentUser,
                                    connectionStatus = connectionStatus,
                                    searchQuery = searchQuery,
                                    deletedArchiveCount = deletedArchive.size,
                                    showDeletedBadge = settings.showDeletedBadgeInList,
                                    isDarkTheme = settings.darkTheme,
                                    onSearchQueryChange = viewModel::setSearchQuery,
                                    onChatClick = viewModel::openChat,
                                    onOpenSavedMessages = viewModel::openSavedMessages,
                                    onOpenDeletedArchive = { viewModel.navigateTo(AppDestination.DELETED_ARCHIVE) },
                                    onOpenSettings = { viewModel.navigateTo(AppDestination.SETTINGS) },
                                    onToggleTheme = viewModel::toggleDarkTheme,
                                    onRefresh = viewModel::refreshChats,
                                    onLogOut = viewModel::logOut,
                                    modifier = Modifier.width(340.dp).fillMaxHeight()
                                )
                                VerticalDivider(color = HaikuTheme.colors.divider, thickness = 1.dp)
                                if (activeChat != null) {
                                    ChatDetailScreen(
                                        chat = activeChat,
                                        messages = activeMessages,
                                        replyingTo = replyingTo,
                                        editingMessage = editingMessage,
                                        showBackArrow = false,
                                        onBack = viewModel::closeChat,
                                        onSendOrEdit = { text -> viewModel.sendOrEditMessage(activeChat.id, text) },
                                        onReply = viewModel::setReplyingTo,
                                        onEdit = viewModel::setEditingMessage,
                                        onDelete = { msgId, revoke -> viewModel.deleteMessage(activeChat.id, msgId, revoke) },
                                        observeEditHistory = viewModel::observeEditHistory,
                                        modifier = Modifier.weight(1f).fillMaxHeight()
                                    )
                                } else {
                                    Box(
                                        modifier = Modifier.weight(1f).fillMaxHeight(),
                                        contentAlignment = Alignment.Center
                                    ) {
                                        TelegramChatWallpaper()
                                        Surface(
                                            color = HaikuTheme.colors.appBar.copy(alpha = 0.78f),
                                            shape = MaterialTheme.shapes.large
                                        ) {
                                            Text(
                                                text = "Выберите чат, чтобы начать переписку",
                                                color = androidx.compose.ui.graphics.Color.White,
                                                style = MaterialTheme.typography.bodyMedium,
                                                modifier = Modifier.padding(horizontal = 18.dp, vertical = 10.dp)
                                            )
                                        }
                                    }
                                }
                            }
                        } else {
                            if (destination == AppDestination.CHAT_DETAIL && activeChat != null) {
                                ChatDetailScreen(
                                    chat = activeChat,
                                    messages = activeMessages,
                                    replyingTo = replyingTo,
                                    editingMessage = editingMessage,
                                    showBackArrow = true,
                                    onBack = viewModel::closeChat,
                                    onSendOrEdit = { text -> viewModel.sendOrEditMessage(activeChat.id, text) },
                                    onReply = viewModel::setReplyingTo,
                                    onEdit = viewModel::setEditingMessage,
                                    onDelete = { msgId, revoke -> viewModel.deleteMessage(activeChat.id, msgId, revoke) },
                                    observeEditHistory = viewModel::observeEditHistory
                                )
                            } else {
                                ChatListScreen(
                                    chats = chats,
                                    selectedChatId = activeChatId,
                                    currentUser = currentUser,
                                    connectionStatus = connectionStatus,
                                    searchQuery = searchQuery,
                                    deletedArchiveCount = deletedArchive.size,
                                    showDeletedBadge = settings.showDeletedBadgeInList,
                                    isDarkTheme = settings.darkTheme,
                                    onSearchQueryChange = viewModel::setSearchQuery,
                                    onChatClick = viewModel::openChat,
                                    onOpenSavedMessages = viewModel::openSavedMessages,
                                    onOpenDeletedArchive = { viewModel.navigateTo(AppDestination.DELETED_ARCHIVE) },
                                    onOpenSettings = { viewModel.navigateTo(AppDestination.SETTINGS) },
                                    onToggleTheme = viewModel::toggleDarkTheme,
                                    onRefresh = viewModel::refreshChats,
                                    onLogOut = viewModel::logOut
                                )
                            }
                        }
                    }
                }
            }
        }

        SnackbarHost(
            hostState = snackbarHostState,
            modifier = Modifier.align(Alignment.BottomCenter)
        )
    }
}
