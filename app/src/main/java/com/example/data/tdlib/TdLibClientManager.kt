package com.example.data.tdlib

import android.content.Context
import android.os.Build
import com.example.data.local.HaikuPreferences
import com.example.data.local.HaikuSettings
import com.example.data.repository.MessageArchiveRepository
import com.example.domain.model.AuthUiState
import com.example.domain.model.ChatItem
import com.example.domain.model.ChatMessage
import com.example.domain.model.ConnectionStatus
import com.example.domain.model.UserProfile
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import org.drinkless.tdlib.Client
import org.drinkless.tdlib.TdApi
import java.io.File
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap

class TdLibClientManager(
    private val context: Context,
    private val archiveRepository: MessageArchiveRepository,
    private val preferences: HaikuPreferences
) {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    private var client: Client? = null
    private var credentials: TdCredentials = TdCredentials(0, "")
    private var currentSettings: HaikuSettings = HaikuSettings()
    private var credentialsLoaded: Boolean = false
    private var myUserId: Long = 0L
    private var lastPhoneNumber: String = ""

    private val usersMap = ConcurrentHashMap<Long, TdApi.User>()
    private val rawChatsMap = ConcurrentHashMap<Long, TdApi.Chat>()
    private val liveMessagesByChat = ConcurrentHashMap<Long, ConcurrentHashMap<Long, ChatMessage>>()
    private val fileToChatIds = ConcurrentHashMap<Int, MutableSet<Long>>()
    private val fileToUserIds = ConcurrentHashMap<Int, MutableSet<Long>>()

    private val _authState = MutableStateFlow<AuthUiState>(AuthUiState.Initializing)
    val authState: StateFlow<AuthUiState> = _authState.asStateFlow()

    private val _connectionStatus = MutableStateFlow(ConnectionStatus.CONNECTING)
    val connectionStatus: StateFlow<ConnectionStatus> = _connectionStatus.asStateFlow()

    private val _currentUser = MutableStateFlow(UserProfile())
    val currentUser: StateFlow<UserProfile> = _currentUser.asStateFlow()

    private val _chatsVersion = MutableStateFlow(0L)
    private val _rawChatsFlow = MutableStateFlow<List<ChatItem>>(emptyList())

    val chats: StateFlow<List<ChatItem>> = combine(
        _rawChatsFlow,
        archiveRepository.observeDeletedCounts()
    ) { items, deletedCounts ->
        items.map { item ->
            item.copy(deletedMessagesCount = deletedCounts[item.id] ?: 0)
        }
    }.stateIn(scope, SharingStarted.Eagerly, emptyList())

    private val _activeChatId = MutableStateFlow<Long?>(null)
    val activeChatId: StateFlow<Long?> = _activeChatId.asStateFlow()

    private val _liveMessagesTrigger = MutableStateFlow(0L)

    private val _activeChatDeleted = MutableStateFlow<List<com.example.data.local.CachedMessageEntity>>(emptyList())
    private var activeDeletedCollectorJob: kotlinx.coroutines.Job? = null

    val activeMessages: StateFlow<List<ChatMessage>> = combine(
        _activeChatId,
        _liveMessagesTrigger,
        _activeChatDeleted
    ) { chatId, _, deletedEntities ->
        if (chatId == null) return@combine emptyList()
        val merged = LinkedHashMap<Long, ChatMessage>()

        liveMessagesByChat[chatId]?.values?.forEach { msg ->
            merged[msg.id] = msg
        }

        // Inject intercepted deleted messages from Room archive at their original position
        deletedEntities.forEach { entity ->
            if (!merged.containsKey(entity.messageId)) {
                merged[entity.messageId] = TdMessageMapper.toDomain(entity)
            } else {
                val existing = merged[entity.messageId]
                if (existing != null) {
                    merged[entity.messageId] = existing.copy(
                        isDeleted = true,
                        deletedAt = entity.deletedAt
                    )
                }
            }
        }

        merged.values.sortedWith(compareBy<ChatMessage> { it.date }.thenBy { it.id })
    }.stateIn(scope, SharingStarted.Eagerly, emptyList())

    private val _isLoadingHistory = MutableStateFlow(false)
    val isLoadingHistory: StateFlow<Boolean> = _isLoadingHistory.asStateFlow()

    private val _transientError = MutableStateFlow<String?>(null)
    val transientError: StateFlow<String?> = _transientError.asStateFlow()

    init {
        scope.launch {
            preferences.settingsFlow.collect { currentSettings = it }
        }
    }

    fun startIfNeeded() {
        if (client != null) return
        scope.launch {
            if (!credentialsLoaded) {
                val loaded = preferences.settingsFlow.first()
                currentSettings = loaded
                credentials = TdCredentials.fromStored(loaded.telegramApiId, loaded.telegramApiHash)
                credentialsLoaded = true
            }
            if (!credentials.isValid) {
                _authState.value = AuthUiState.MissingApiCredentials
                return@launch
            }
            startClientInternal()
        }
    }

    fun saveApiCredentials(rawApiId: String, rawApiHash: String): String? {
        val validationError = TdCredentials.validate(rawApiId, rawApiHash)
        if (validationError != null) return validationError

        val apiId = rawApiId.trim().toInt()
        val apiHash = rawApiHash.trim()
        credentials = TdCredentials(apiId, apiHash)
        credentialsLoaded = true
        _authState.value = AuthUiState.Initializing

        scope.launch {
            preferences.saveTelegramCredentials(apiId, apiHash)
            val existingClient = client
            if (existingClient != null) {
                client = null
                existingClient.send(TdApi.Close()) {}
            } else {
                startClientInternal()
            }
        }
        return null
    }

    fun openCredentialsEditor() {
        _authState.value = AuthUiState.MissingApiCredentials
    }

    private fun startClientInternal() {
        if (client != null) return
        if (!credentials.isValid) {
            _authState.value = AuthUiState.MissingApiCredentials
            return
        }
        try {
            Client.execute(TdApi.SetLogVerbosityLevel(1))
            client = Client.create(
                { obj -> handleUpdate(obj) },
                { ex -> _transientError.value = ex?.localizedMessage },
                { ex -> _transientError.value = ex?.localizedMessage }
            )
        } catch (t: Throwable) {
            _authState.value = AuthUiState.Error(
                "Не удалось инициализировать TDLib: ${t.localizedMessage ?: t::class.simpleName}"
            )
        }
    }

    fun clearError() {
        _transientError.value = null
    }

    private fun handleUpdate(obj: TdApi.Object) {
        when (obj) {
            is TdApi.UpdateAuthorizationState -> onAuthorizationStateUpdated(obj.authorizationState)
            is TdApi.UpdateConnectionState -> onConnectionStateUpdated(obj.state)
            is TdApi.UpdateUser -> {
                usersMap[obj.user.id] = obj.user
                if (obj.user.id == myUserId) {
                    updateCurrentUserProfile(obj.user)
                }
                obj.user.profilePhoto?.small?.let { file ->
                    fileToUserIds.getOrPut(file.id) { ConcurrentHashMap.newKeySet() }.add(obj.user.id)
                }
                rebuildChatsList()
            }
            is TdApi.UpdateUserStatus -> {
                usersMap[obj.userId]?.let { user ->
                    user.status = obj.status
                    rebuildChatsList()
                }
            }
            is TdApi.UpdateNewChat -> {
                rawChatsMap[obj.chat.id] = obj.chat
                trackChatPhoto(obj.chat)
                rebuildChatsList()
            }
            is TdApi.UpdateChatTitle -> {
                rawChatsMap[obj.chatId]?.let {
                    it.title = obj.title
                    rebuildChatsList()
                }
            }
            is TdApi.UpdateChatPhoto -> {
                rawChatsMap[obj.chatId]?.let {
                    it.photo = obj.photo
                    trackChatPhoto(it)
                    rebuildChatsList()
                }
            }
            is TdApi.UpdateChatLastMessage -> {
                rawChatsMap[obj.chatId]?.let { chat ->
                    chat.lastMessage = obj.lastMessage
                    if (obj.positions.isNotEmpty()) {
                        chat.positions = obj.positions
                    }
                    obj.lastMessage?.let { msg ->
                        cacheMessageAsync(msg, chat)
                    }
                    rebuildChatsList()
                }
            }
            is TdApi.UpdateChatPosition -> {
                rawChatsMap[obj.chatId]?.let { chat ->
                    val updated = chat.positions.filterNot {
                        it.list.constructor == obj.position.list.constructor
                    }.toMutableList()
                    if (obj.position.order != 0L) {
                        updated.add(obj.position)
                    }
                    chat.positions = updated.toTypedArray()
                    rebuildChatsList()
                }
            }
            is TdApi.UpdateChatReadInbox -> {
                rawChatsMap[obj.chatId]?.let {
                    it.unreadCount = obj.unreadCount
                    it.lastReadInboxMessageId = obj.lastReadInboxMessageId
                    rebuildChatsList()
                }
            }
            is TdApi.UpdateChatReadOutbox -> {
                rawChatsMap[obj.chatId]?.let { chat ->
                    chat.lastReadOutboxMessageId = obj.lastReadOutboxMessageId
                    liveMessagesByChat[obj.chatId]?.let { map ->
                        map.entries.forEach { (id, msg) ->
                            if (msg.isOutgoing && id <= obj.lastReadOutboxMessageId && !msg.isRead) {
                                map[id] = msg.copy(isRead = true)
                            }
                        }
                        if (_activeChatId.value == obj.chatId) {
                            _liveMessagesTrigger.update { it + 1 }
                        }
                    }
                    rebuildChatsList()
                }
            }
            is TdApi.UpdateChatNotificationSettings -> {
                rawChatsMap[obj.chatId]?.let {
                    it.notificationSettings = obj.notificationSettings
                    rebuildChatsList()
                }
            }
            is TdApi.UpdateNewMessage -> {
                val message = obj.message
                val chat = rawChatsMap[message.chatId]
                val domain = toLiveChatMessage(message, chat)
                liveMessagesByChat
                    .getOrPut(message.chatId) { ConcurrentHashMap() }[message.id] = domain
                if (_activeChatId.value == message.chatId) {
                    _liveMessagesTrigger.update { it + 1 }
                }
                cacheMessageAsync(message, chat)
            }
            is TdApi.UpdateMessageContent -> {
                val chatId = obj.chatId
                val messageId = obj.messageId
                val (newText, newMedia) = TdMessageMapper.extractContentSummary(obj.newContent)
                val nowSec = (System.currentTimeMillis() / 1000L).toInt()
                liveMessagesByChat[chatId]?.let { map ->
                    map[messageId]?.let { existing ->
                        if (!existing.isDeleted) {
                            map[messageId] = existing.copy(
                                text = newText,
                                mediaLabel = newMedia ?: existing.mediaLabel,
                                editDate = nowSec,
                                isEdited = true
                            )
                        }
                    }
                    if (_activeChatId.value == chatId) {
                        _liveMessagesTrigger.update { it + 1 }
                    }
                }
                scope.launch {
                    archiveRepository.recordEdit(
                        chatId = chatId,
                        messageId = messageId,
                        newText = newText,
                        newMediaLabel = newMedia,
                        editDate = nowSec,
                        saveHistory = currentSettings.saveEditHistory
                    )
                }
            }
            is TdApi.UpdateDeleteMessages -> {
                // Critical TDLib rule: fromCache=true means memory eviction, NOT actual deletion!
                if (obj.isPermanent && !obj.fromCache) {
                    val deletedIds = obj.messageIds.toList()
                    if (currentSettings.saveDeletedMessages) {
                        val now = System.currentTimeMillis()
                        liveMessagesByChat[obj.chatId]?.let { map ->
                            deletedIds.forEach { msgId ->
                                map[msgId]?.let { msg ->
                                    map[msgId] = msg.copy(isDeleted = true, deletedAt = now)
                                }
                            }
                            if (_activeChatId.value == obj.chatId) {
                                _liveMessagesTrigger.update { it + 1 }
                            }
                        }
                        scope.launch {
                            archiveRepository.markDeleted(obj.chatId, deletedIds)
                        }
                    } else {
                        liveMessagesByChat[obj.chatId]?.let { map ->
                            deletedIds.forEach { map.remove(it) }
                            if (_activeChatId.value == obj.chatId) {
                                _liveMessagesTrigger.update { it + 1 }
                            }
                        }
                    }
                }
            }
            is TdApi.UpdateFile -> {
                val file = obj.file
                val localPath = file.local?.path
                if (!localPath.isNullOrBlank() && file.local.isDownloadingCompleted) {
                    fileToUserIds[file.id]?.forEach { userId ->
                        if (userId == myUserId) {
                            _currentUser.update { it.copy(avatarPath = localPath) }
                        }
                    }
                    if (fileToChatIds.containsKey(file.id)) {
                        rebuildChatsList()
                    }
                }
            }
        }
    }

    private fun onAuthorizationStateUpdated(state: TdApi.AuthorizationState) {
        when (state) {
            is TdApi.AuthorizationStateWaitTdlibParameters -> {
                sendTdlibParameters()
            }
            is TdApi.AuthorizationStateWaitPhoneNumber -> {
                _authState.value = AuthUiState.WaitPhoneNumber()
            }
            is TdApi.AuthorizationStateWaitCode -> {
                val phone = state.codeInfo?.phoneNumber?.ifBlank { lastPhoneNumber } ?: lastPhoneNumber
                val length = when (val type = state.codeInfo?.type) {
                    is TdApi.AuthenticationCodeTypeTelegramMessage -> type.length
                    is TdApi.AuthenticationCodeTypeSms -> type.length
                    is TdApi.AuthenticationCodeTypeCall -> type.length
                    else -> 5
                }
                _authState.value = AuthUiState.WaitCode(phoneNumber = phone, codeLength = length)
            }
            is TdApi.AuthorizationStateWaitPassword -> {
                _authState.value = AuthUiState.WaitPassword(hint = state.passwordHint.orEmpty())
            }
            is TdApi.AuthorizationStateWaitRegistration -> {
                _authState.value = AuthUiState.WaitRegistration()
            }
            is TdApi.AuthorizationStateReady -> {
                _authState.value = AuthUiState.Ready
                fetchMe()
                loadChats()
            }
            is TdApi.AuthorizationStateLoggingOut -> {
                _authState.value = AuthUiState.LoggingOut
            }
            is TdApi.AuthorizationStateClosed -> {
                client = null
                rawChatsMap.clear()
                liveMessagesByChat.clear()
                _rawChatsFlow.value = emptyList()
                _activeChatId.value = null
                scope.launch {
                    archiveRepository.clearAllOnLogout()
                }
                startIfNeeded()
            }
            else -> Unit
        }
    }

    private fun onConnectionStateUpdated(state: TdApi.ConnectionState) {
        _connectionStatus.value = when (state) {
            is TdApi.ConnectionStateWaitingForNetwork -> ConnectionStatus.WAITING_FOR_NETWORK
            is TdApi.ConnectionStateConnectingToProxy -> ConnectionStatus.CONNECTING_TO_PROXY
            is TdApi.ConnectionStateConnecting -> ConnectionStatus.CONNECTING
            is TdApi.ConnectionStateUpdating -> ConnectionStatus.UPDATING
            is TdApi.ConnectionStateReady -> ConnectionStatus.READY
            else -> ConnectionStatus.CONNECTING
        }
    }

    private fun sendTdlibParameters() {
        val dbDir = File(context.filesDir, "tdlib_db").apply { mkdirs() }
        val filesDir = File(context.filesDir, "tdlib_files").apply { mkdirs() }

        val request = TdApi.SetTdlibParameters().apply {
            useTestDc = false
            databaseDirectory = dbDir.absolutePath
            filesDirectory = filesDir.absolutePath
            databaseEncryptionKey = ByteArray(0)
            useFileDatabase = true
            useChatInfoDatabase = true
            useMessageDatabase = true
            useSecretChats = true
            apiId = credentials.apiId
            apiHash = credentials.apiHash
            systemLanguageCode = Locale.getDefault().language.ifBlank { "ru" }
            deviceModel = "${Build.MANUFACTURER} ${Build.MODEL}"
            systemVersion = "Android ${Build.VERSION.RELEASE}"
            applicationVersion = "HaikuGram 1.0"
        }

        client?.send(request) { result ->
            if (result is TdApi.Error) {
                _authState.value = AuthUiState.Error(result.message)
            }
        }
    }

    fun submitPhoneNumber(phone: String) {
        val normalized = phone.trim()
        lastPhoneNumber = normalized
        val settings = TdApi.PhoneNumberAuthenticationSettings()
        client?.send(TdApi.SetAuthenticationPhoneNumber(normalized, settings)) { result ->
            if (result is TdApi.Error) {
                _authState.value = AuthUiState.WaitPhoneNumber(errorMessage = translateTdError(result.message))
            }
        }
    }

    fun submitAuthCode(code: String) {
        client?.send(TdApi.CheckAuthenticationCode(code.trim())) { result ->
            if (result is TdApi.Error) {
                val current = _authState.value
                if (current is AuthUiState.WaitCode) {
                    _authState.value = current.copy(errorMessage = translateTdError(result.message))
                }
            }
        }
    }

    fun submitPassword(password: String) {
        client?.send(TdApi.CheckAuthenticationPassword(password)) { result ->
            if (result is TdApi.Error) {
                val current = _authState.value
                if (current is AuthUiState.WaitPassword) {
                    _authState.value = current.copy(errorMessage = translateTdError(result.message))
                }
            }
        }
    }

    fun submitRegistration(firstName: String, lastName: String) {
        client?.send(TdApi.RegisterUser(firstName.trim(), lastName.trim(), false)) { result ->
            if (result is TdApi.Error) {
                _authState.value = AuthUiState.WaitRegistration(errorMessage = translateTdError(result.message))
            }
        }
    }

    fun logOut() {
        client?.send(TdApi.LogOut()) { result ->
            if (result is TdApi.Error) {
                _transientError.value = result.message
            }
        }
    }

    private fun fetchMe() {
        client?.send(TdApi.GetMe()) { result ->
            if (result is TdApi.User) {
                myUserId = result.id
                usersMap[result.id] = result
                updateCurrentUserProfile(result)
            }
        }
    }

    private fun updateCurrentUserProfile(user: TdApi.User) {
        val smallPhoto = user.profilePhoto?.small
        val path = smallPhoto?.local?.path?.takeIf {
            it.isNotBlank() && smallPhoto.local.isDownloadingCompleted
        }
        if (smallPhoto != null && path == null) {
            fileToUserIds.getOrPut(smallPhoto.id) { ConcurrentHashMap.newKeySet() }.add(user.id)
            client?.send(TdApi.DownloadFile(smallPhoto.id, 1, 0L, 0L, false)) {}
        }
        _currentUser.value = UserProfile(
            id = user.id,
            firstName = user.firstName.orEmpty(),
            lastName = user.lastName.orEmpty(),
            username = user.usernames?.activeUsernames?.firstOrNull().orEmpty(),
            phoneNumber = user.phoneNumber.orEmpty(),
            avatarPath = path
        )
    }

    fun loadChats(limit: Int = 60) {
        client?.send(TdApi.LoadChats(TdApi.ChatListMain(), limit)) { _ ->
            rebuildChatsList()
        }
    }

    fun openChat(chatId: Long) {
        _activeChatId.value = chatId
        activeDeletedCollectorJob?.cancel()
        activeDeletedCollectorJob = scope.launch {
            archiveRepository.observeDeletedForChat(chatId).collect { list ->
                _activeChatDeleted.value = list
            }
        }
        _liveMessagesTrigger.update { it + 1 }
        loadChatHistory(chatId = chatId, fromMessageId = 0L, limit = 50)
        markChatVisible(chatId)
    }

    fun closeChat() {
        _activeChatId.value = null
        activeDeletedCollectorJob?.cancel()
        _activeChatDeleted.value = emptyList()
    }

    fun openSavedMessages() {
        if (myUserId == 0L) return
        client?.send(TdApi.CreatePrivateChat(myUserId, false)) { result ->
            if (result is TdApi.Chat) {
                rawChatsMap[result.id] = result
                rebuildChatsList()
                openChat(result.id)
            }
        }
    }

    fun loadChatHistory(chatId: Long, fromMessageId: Long = 0L, limit: Int = 50) {
        _isLoadingHistory.value = true
        client?.send(TdApi.GetChatHistory(chatId, fromMessageId, 0, limit, false)) { result ->
            _isLoadingHistory.value = false
            if (result is TdApi.Messages) {
                val chat = rawChatsMap[chatId]
                val chatMap = liveMessagesByChat.getOrPut(chatId) { ConcurrentHashMap() }
                val entitiesToCache = mutableListOf<com.example.data.local.CachedMessageEntity>()

                result.messages.forEach { msg ->
                    val existing = chatMap[msg.id]
                    if (existing?.isDeleted != true) {
                        chatMap[msg.id] = toLiveChatMessage(msg, chat)
                    }
                    entitiesToCache.add(
                        TdMessageMapper.toCachedEntity(
                            message = msg,
                            chatTitle = chat?.title ?: "Чат",
                            senderName = resolveSenderName(msg.senderId),
                            isRead = chat != null && msg.isOutgoing && msg.id <= chat.lastReadOutboxMessageId
                        )
                    )
                }
                if (_activeChatId.value == chatId) {
                    _liveMessagesTrigger.update { it + 1 }
                }
                scope.launch {
                    archiveRepository.cacheMessagesBatch(entitiesToCache)
                }
            }
        }
    }

    fun sendTextMessage(chatId: Long, text: String, replyToMessageId: Long = 0L) {
        val trimmed = text.trim()
        if (trimmed.isEmpty()) return
        val content = TdApi.InputMessageText(
            TdApi.FormattedText(trimmed, emptyArray()),
            null,
            false
        )
        val replyTo = if (replyToMessageId != 0L) {
            TdApi.InputMessageReplyToMessage(replyToMessageId, null, 0, "")
        } else null

        val request = TdApi.SendMessage(
            chatId,
            null,
            replyTo,
            null,
            null,
            content
        )
        client?.send(request) { result ->
            if (result is TdApi.Error) {
                _transientError.value = result.message
            }
        }
    }

    fun editMessage(chatId: Long, messageId: Long, newText: String) {
        val trimmed = newText.trim()
        if (trimmed.isEmpty()) return
        val content = TdApi.InputMessageText(
            TdApi.FormattedText(trimmed, emptyArray()),
            null,
            false
        )
        client?.send(TdApi.EditMessageText(chatId, messageId, null, content)) { result ->
            if (result is TdApi.Error) {
                _transientError.value = result.message
            }
        }
    }

    fun deleteMessageForEveryone(chatId: Long, messageId: Long, revoke: Boolean = true) {
        client?.send(TdApi.DeleteMessages(chatId, longArrayOf(messageId), revoke)) { result ->
            if (result is TdApi.Error) {
                _transientError.value = result.message
            }
        }
    }

    private fun markChatVisible(chatId: Long) {
        val lastId = rawChatsMap[chatId]?.lastMessage?.id ?: return
        client?.send(TdApi.ViewMessages(chatId, longArrayOf(lastId), null, true)) {}
    }

    private fun trackChatPhoto(chat: TdApi.Chat) {
        val small = chat.photo?.small ?: return
        fileToChatIds.getOrPut(small.id) { ConcurrentHashMap.newKeySet() }.add(chat.id)
        if (!small.local.isDownloadingCompleted) {
            client?.send(TdApi.DownloadFile(small.id, 1, 0L, 0L, false)) {}
        }
    }

    private fun cacheMessageAsync(message: TdApi.Message, chat: TdApi.Chat?) {
        val entity = TdMessageMapper.toCachedEntity(
            message = message,
            chatTitle = chat?.title ?: "Чат",
            senderName = resolveSenderName(message.senderId),
            isRead = chat != null && message.isOutgoing && message.id <= chat.lastReadOutboxMessageId
        )
        scope.launch {
            archiveRepository.cacheMessage(entity)
        }
    }

    private fun toLiveChatMessage(message: TdApi.Message, chat: TdApi.Chat?): ChatMessage {
        val (text, media) = TdMessageMapper.extractContentSummary(message.content)
        val isRead = chat != null && message.isOutgoing && message.id <= chat.lastReadOutboxMessageId
        return ChatMessage(
            id = message.id,
            chatId = message.chatId,
            senderId = TdMessageMapper.extractSenderId(message.senderId),
            senderName = resolveSenderName(message.senderId),
            text = text,
            mediaLabel = media,
            date = message.date,
            editDate = message.editDate,
            isOutgoing = message.isOutgoing,
            isRead = isRead,
            isEdited = message.editDate > 0,
            isDeleted = false,
            deletedAt = 0L,
            replyToMessageId = TdMessageMapper.extractReplyToMessageId(message.replyTo)
        )
    }

    private fun resolveSenderName(sender: TdApi.MessageSender?): String {
        return when (sender) {
            is TdApi.MessageSenderUser -> {
                val user = usersMap[sender.userId]
                if (user != null) {
                    listOf(user.firstName, user.lastName)
                        .filter { !it.isNullOrBlank() }
                        .joinToString(" ")
                        .ifBlank { "Пользователь" }
                } else {
                    "Пользователь"
                }
            }
            is TdApi.MessageSenderChat -> rawChatsMap[sender.chatId]?.title ?: "Чат"
            else -> ""
        }
    }

    private fun rebuildChatsList() {
        val items = rawChatsMap.values.mapNotNull { chat ->
            val mainPos = chat.positions.firstOrNull {
                it.list is TdApi.ChatListMain
            }
            val order = mainPos?.order ?: 0L
            if (order == 0L) return@mapNotNull null

            val lastMsg = chat.lastMessage
            val isSaved = myUserId != 0L && chat.type is TdApi.ChatTypePrivate &&
                (chat.type as TdApi.ChatTypePrivate).userId == myUserId
            val isOnline = if (chat.type is TdApi.ChatTypePrivate && !isSaved) {
                val user = usersMap[(chat.type as TdApi.ChatTypePrivate).userId]
                user?.status is TdApi.UserStatusOnline
            } else false
            val isGroupOrChannel = chat.type is TdApi.ChatTypeBasicGroup || chat.type is TdApi.ChatTypeSupergroup
            val avatarPath = chat.photo?.small?.local?.takeIf { it.isDownloadingCompleted }?.path

            ChatItem(
                id = chat.id,
                title = if (isSaved) "Избранное" else chat.title.orEmpty(),
                lastMessagePreview = if (lastMsg != null) TdMessageMapper.formatPreview(lastMsg.content) else "",
                lastMessageDate = lastMsg?.date ?: 0,
                lastMessageOutgoing = lastMsg?.isOutgoing ?: false,
                lastMessageRead = lastMsg != null && lastMsg.isOutgoing && lastMsg.id <= chat.lastReadOutboxMessageId,
                unreadCount = chat.unreadCount,
                isPinned = mainPos?.isPinned ?: false,
                isMuted = (chat.notificationSettings?.muteFor ?: 0) > 0,
                isOnline = isOnline,
                isSavedMessages = isSaved,
                isGroupOrChannel = isGroupOrChannel,
                avatarPath = avatarPath,
                order = order
            )
        }.sortedByDescending { it.order }

        _rawChatsFlow.value = items
        _chatsVersion.update { it + 1 }
    }

    private fun translateTdError(raw: String): String {
        return when {
            raw.contains("PHONE_NUMBER_INVALID", ignoreCase = true) -> "Неверный формат номера телефона"
            raw.contains("PHONE_CODE_INVALID", ignoreCase = true) -> "Неверный код подтверждения"
            raw.contains("PHONE_CODE_EXPIRED", ignoreCase = true) -> "Срок действия кода истёк"
            raw.contains("PASSWORD_HASH_INVALID", ignoreCase = true) -> "Неверный облачный пароль"
            raw.contains("FLOOD_WAIT", ignoreCase = true) -> "Слишком много попыток. Подождите немного."
            else -> raw
        }
    }
}
