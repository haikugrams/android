package com.example.ui

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import com.example.HaikuGramApp
import com.example.data.local.CachedMessageEntity
import com.example.data.local.HaikuPreferences
import com.example.data.local.HaikuSettings
import com.example.data.local.MessageEditHistoryEntity
import com.example.data.repository.MessageArchiveRepository
import com.example.data.tdlib.TdLibClientManager
import com.example.domain.model.AppDestination
import com.example.domain.model.AuthUiState
import com.example.domain.model.ChatItem
import com.example.domain.model.ChatMessage
import com.example.domain.model.ConnectionStatus
import com.example.domain.model.UserProfile
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

class HaikuGramViewModel(
    private val tdLibManager: TdLibClientManager,
    private val archiveRepository: MessageArchiveRepository,
    private val preferences: HaikuPreferences
) : ViewModel() {

    val authState: StateFlow<AuthUiState> = tdLibManager.authState
    val connectionStatus: StateFlow<ConnectionStatus> = tdLibManager.connectionStatus
    val currentUser: StateFlow<UserProfile> = tdLibManager.currentUser
    val activeChatId: StateFlow<Long?> = tdLibManager.activeChatId
    val activeMessages: StateFlow<List<ChatMessage>> = tdLibManager.activeMessages
    val isLoadingHistory: StateFlow<Boolean> = tdLibManager.isLoadingHistory
    val transientError: StateFlow<String?> = tdLibManager.transientError

    val settings: StateFlow<HaikuSettings> = preferences.settingsFlow.stateIn(
        scope = viewModelScope,
        started = SharingStarted.WhileSubscribed(5000),
        initialValue = HaikuSettings()
    )

    val allDeletedArchive: StateFlow<List<CachedMessageEntity>> =
        archiveRepository.observeAllDeleted().stateIn(
            scope = viewModelScope,
            started = SharingStarted.WhileSubscribed(5000),
            initialValue = emptyList()
        )

    private val _searchQuery = MutableStateFlow("")
    val searchQuery: StateFlow<String> = _searchQuery.asStateFlow()

    val filteredChats: StateFlow<List<ChatItem>> = combine(
        tdLibManager.chats,
        _searchQuery
    ) { chats, query ->
        if (query.isBlank()) chats
        else chats.filter {
            it.title.contains(query, ignoreCase = true) ||
                it.lastMessagePreview.contains(query, ignoreCase = true)
        }
    }.stateIn(
        scope = viewModelScope,
        started = SharingStarted.WhileSubscribed(5000),
        initialValue = emptyList()
    )

    private val _destination = MutableStateFlow(AppDestination.CHATS)
    val destination: StateFlow<AppDestination> = _destination.asStateFlow()

    private val _replyingTo = MutableStateFlow<ChatMessage?>(null)
    val replyingTo: StateFlow<ChatMessage?> = _replyingTo.asStateFlow()

    private val _editingMessage = MutableStateFlow<ChatMessage?>(null)
    val editingMessage: StateFlow<ChatMessage?> = _editingMessage.asStateFlow()

    init {
        tdLibManager.startIfNeeded()
    }

    fun retryStartTdLib() = tdLibManager.startIfNeeded()
    fun saveApiCredentials(apiId: String, apiHash: String): String? =
        tdLibManager.saveApiCredentials(apiId, apiHash)
    fun openCredentialsEditor() = tdLibManager.openCredentialsEditor()
    fun clearError() = tdLibManager.clearError()

    fun submitPhone(phone: String) = tdLibManager.submitPhoneNumber(phone)
    fun submitCode(code: String) = tdLibManager.submitAuthCode(code)
    fun submitPassword(password: String) = tdLibManager.submitPassword(password)
    fun submitRegistration(firstName: String, lastName: String) =
        tdLibManager.submitRegistration(firstName, lastName)
    fun logOut() = tdLibManager.logOut()

    fun setSearchQuery(query: String) {
        _searchQuery.value = query
    }

    fun refreshChats() = tdLibManager.loadChats()

    fun navigateTo(dest: AppDestination) {
        if (dest != AppDestination.CHAT_DETAIL) {
            _replyingTo.value = null
            _editingMessage.value = null
        }
        _destination.value = dest
    }

    fun openChat(chatId: Long) {
        _replyingTo.value = null
        _editingMessage.value = null
        tdLibManager.openChat(chatId)
        _destination.value = AppDestination.CHAT_DETAIL
    }

    fun openSavedMessages() {
        tdLibManager.openSavedMessages()
        _destination.value = AppDestination.CHAT_DETAIL
    }

    fun closeChat() {
        _replyingTo.value = null
        _editingMessage.value = null
        tdLibManager.closeChat()
        _destination.value = AppDestination.CHATS
    }

    fun loadMoreHistory(chatId: Long, oldestMessageId: Long) {
        tdLibManager.loadChatHistory(chatId, fromMessageId = oldestMessageId, limit = 40)
    }

    fun setReplyingTo(message: ChatMessage?) {
        _editingMessage.value = null
        _replyingTo.value = message
    }

    fun setEditingMessage(message: ChatMessage?) {
        _replyingTo.value = null
        _editingMessage.value = message
    }

    fun sendOrEditMessage(chatId: Long, text: String) {
        val editing = _editingMessage.value
        if (editing != null) {
            tdLibManager.editMessage(chatId, editing.id, text)
            _editingMessage.value = null
        } else {
            val replyId = _replyingTo.value?.id ?: 0L
            tdLibManager.sendTextMessage(chatId, text, replyToMessageId = replyId)
            _replyingTo.value = null
        }
    }

    fun deleteMessage(chatId: Long, messageId: Long, revoke: Boolean = true) {
        tdLibManager.deleteMessageForEveryone(chatId, messageId, revoke = revoke)
    }

    fun observeEditHistory(chatId: Long, messageId: Long): Flow<List<MessageEditHistoryEntity>> =
        archiveRepository.observeEditHistory(chatId, messageId)

    fun toggleDarkTheme() {
        viewModelScope.launch {
            preferences.setDarkTheme(!settings.value.darkTheme)
        }
    }

    fun setSaveDeletedMessages(enabled: Boolean) {
        viewModelScope.launch { preferences.setSaveDeleted(enabled) }
    }

    fun setSaveEditHistory(enabled: Boolean) {
        viewModelScope.launch { preferences.setSaveEditHistory(enabled) }
    }

    fun setShowDeletedBadge(enabled: Boolean) {
        viewModelScope.launch { preferences.setShowDeletedBadge(enabled) }
    }

    fun permanentlyDeleteArchived(chatId: Long, messageId: Long) {
        viewModelScope.launch { archiveRepository.permanentlyRemove(chatId, messageId) }
    }

    fun clearAllDeletedArchive() {
        viewModelScope.launch { archiveRepository.clearAllDeleted() }
    }

    companion object {
        fun factory(app: HaikuGramApp): ViewModelProvider.Factory = object : ViewModelProvider.Factory {
            @Suppress("UNCHECKED_CAST")
            override fun <T : ViewModel> create(modelClass: Class<T>): T {
                return HaikuGramViewModel(
                    tdLibManager = app.tdLibManager,
                    archiveRepository = app.archiveRepository,
                    preferences = app.preferences
                ) as T
            }
        }
    }
}
