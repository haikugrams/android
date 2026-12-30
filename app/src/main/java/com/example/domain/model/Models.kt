package com.example.domain.model

sealed interface AuthUiState {
    data object Initializing : AuthUiState
    data object MissingApiCredentials : AuthUiState
    data class WaitPhoneNumber(val errorMessage: String? = null) : AuthUiState
    data class WaitCode(
        val phoneNumber: String,
        val codeLength: Int = 5,
        val errorMessage: String? = null
    ) : AuthUiState
    data class WaitPassword(
        val hint: String,
        val errorMessage: String? = null
    ) : AuthUiState
    data class WaitRegistration(
        val errorMessage: String? = null
    ) : AuthUiState
    data object Ready : AuthUiState
    data object LoggingOut : AuthUiState
    data class Error(val message: String) : AuthUiState
}

enum class ConnectionStatus(val labelRu: String) {
    CONNECTING("Соединение..."),
    WAITING_FOR_NETWORK("Ожидание сети..."),
    CONNECTING_TO_PROXY("Подключение к прокси..."),
    UPDATING("Обновление..."),
    READY("HaikuGram")
}

data class UserProfile(
    val id: Long = 0L,
    val firstName: String = "",
    val lastName: String = "",
    val username: String = "",
    val phoneNumber: String = "",
    val avatarPath: String? = null
) {
    val fullName: String
        get() = listOf(firstName, lastName).filter { it.isNotBlank() }.joinToString(" ").ifBlank {
            username.ifBlank { "Пользователь" }
        }

    val initials: String
        get() {
            val f = firstName.firstOrNull()?.uppercaseChar()?.toString().orEmpty()
            val l = lastName.firstOrNull()?.uppercaseChar()?.toString().orEmpty()
            return (f + l).ifBlank { "H" }
        }
}

data class ChatItem(
    val id: Long,
    val title: String,
    val lastMessagePreview: String,
    val lastMessageDate: Int,
    val lastMessageOutgoing: Boolean,
    val lastMessageRead: Boolean,
    val unreadCount: Int,
    val isPinned: Boolean,
    val isMuted: Boolean,
    val isOnline: Boolean,
    val isSavedMessages: Boolean,
    val isGroupOrChannel: Boolean,
    val avatarPath: String? = null,
    val order: Long = 0L,
    val deletedMessagesCount: Int = 0
) {
    val initials: String
        get() = title.trim()
            .split(" ")
            .filter { it.isNotBlank() }
            .take(2)
            .mapNotNull { it.firstOrNull()?.uppercaseChar() }
            .joinToString("")
            .ifBlank { "C" }
}

data class ChatMessage(
    val id: Long,
    val chatId: Long,
    val senderId: Long,
    val senderName: String,
    val text: String,
    val mediaLabel: String? = null,
    val date: Int,
    val editDate: Int = 0,
    val isOutgoing: Boolean,
    val isRead: Boolean = false,
    val isEdited: Boolean = false,
    val isDeleted: Boolean = false,
    val deletedAt: Long = 0L,
    val replyToMessageId: Long = 0L
)

enum class AppDestination {
    CHATS,
    CHAT_DETAIL,
    DELETED_ARCHIVE,
    SETTINGS
}
