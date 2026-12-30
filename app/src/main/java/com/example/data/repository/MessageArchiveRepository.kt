package com.example.data.repository

import com.example.data.local.CachedMessageDao
import com.example.data.local.CachedMessageEntity
import com.example.data.local.MessageEditHistoryEntity
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map

class MessageArchiveRepository(private val dao: CachedMessageDao) {

    fun observeAllDeleted(): Flow<List<CachedMessageEntity>> = dao.observeAllDeletedMessages()

    fun observeDeletedForChat(chatId: Long): Flow<List<CachedMessageEntity>> =
        dao.observeDeletedForChat(chatId)

    fun observeDeletedCounts(): Flow<Map<Long, Int>> =
        dao.observeDeletedCountsByChat().map { list ->
            list.associate { it.chatId to it.deletedCount }
        }

    fun observeEditHistory(chatId: Long, messageId: Long): Flow<List<MessageEditHistoryEntity>> =
        dao.observeEditHistory(chatId, messageId)

    suspend fun cacheMessage(entity: CachedMessageEntity) {
        val existing = dao.getMessage(entity.chatId, entity.messageId)
        if (existing != null && existing.isDeleted) {
            return
        }
        dao.upsertMessage(
            entity.copy(
                isDeleted = existing?.isDeleted ?: entity.isDeleted,
                deletedAt = existing?.deletedAt ?: entity.deletedAt
            )
        )
    }

    suspend fun cacheMessagesBatch(entities: List<CachedMessageEntity>) {
        entities.forEach { cacheMessage(it) }
    }

    suspend fun recordEdit(
        chatId: Long,
        messageId: Long,
        newText: String,
        newMediaLabel: String?,
        editDate: Int,
        saveHistory: Boolean
    ) {
        val existing = dao.getMessage(chatId, messageId) ?: return
        if (saveHistory && existing.text.isNotBlank() && existing.text != newText) {
            dao.insertEditHistory(
                MessageEditHistoryEntity(
                    chatId = chatId,
                    messageId = messageId,
                    previousText = existing.text,
                    versionTimestamp = System.currentTimeMillis()
                )
            )
        }
        dao.upsertMessage(
            existing.copy(
                text = newText,
                mediaLabel = newMediaLabel ?: existing.mediaLabel,
                editDate = editDate,
                isEdited = true
            )
        )
    }

    suspend fun markDeleted(chatId: Long, messageIds: List<Long>) {
        if (messageIds.isEmpty()) return
        dao.markMessagesDeleted(
            chatId = chatId,
            messageIds = messageIds,
            deletedAt = System.currentTimeMillis()
        )
    }

    suspend fun permanentlyRemove(chatId: Long, messageId: Long) {
        dao.permanentlyDeleteMessage(chatId, messageId)
    }

    suspend fun clearAllDeleted() {
        dao.clearAllDeletedMessages()
    }

    suspend fun clearAllOnLogout() {
        dao.clearAllCachedMessages()
        dao.clearAllEditHistory()
    }
}
