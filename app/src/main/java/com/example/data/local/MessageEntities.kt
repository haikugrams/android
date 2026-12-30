package com.example.data.local

import androidx.room.Entity
import androidx.room.Index

@Entity(
    tableName = "cached_messages",
    primaryKeys = ["chatId", "messageId"],
    indices = [
        Index(value = ["chatId", "date"]),
        Index(value = ["isDeleted", "deletedAt"])
    ]
)
data class CachedMessageEntity(
    val chatId: Long,
    val messageId: Long,
    val chatTitle: String,
    val senderId: Long,
    val senderName: String,
    val text: String,
    val mediaLabel: String? = null,
    val date: Int,
    val editDate: Int = 0,
    val isOutgoing: Boolean = false,
    val replyToMessageId: Long = 0L,
    val isDeleted: Boolean = false,
    val deletedAt: Long = 0L,
    val isEdited: Boolean = false,
    val isRead: Boolean = false
)

@Entity(
    tableName = "message_edit_history",
    primaryKeys = ["chatId", "messageId", "versionTimestamp"],
    indices = [Index(value = ["chatId", "messageId"])]
)
data class MessageEditHistoryEntity(
    val chatId: Long,
    val messageId: Long,
    val previousText: String,
    val versionTimestamp: Long
)
