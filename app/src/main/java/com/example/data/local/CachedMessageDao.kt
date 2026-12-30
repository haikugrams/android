package com.example.data.local

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import kotlinx.coroutines.flow.Flow

data class ChatDeletedCount(
    val chatId: Long,
    val deletedCount: Int
)

@Dao
interface CachedMessageDao {

    @Query("SELECT * FROM cached_messages WHERE chatId = :chatId ORDER BY date ASC, messageId ASC")
    fun observeMessagesForChat(chatId: Long): Flow<List<CachedMessageEntity>>

    @Query("SELECT * FROM cached_messages WHERE chatId = :chatId AND isDeleted = 1 ORDER BY date ASC, messageId ASC")
    fun observeDeletedForChat(chatId: Long): Flow<List<CachedMessageEntity>>

    @Query("SELECT * FROM cached_messages WHERE isDeleted = 1 ORDER BY deletedAt DESC, messageId DESC")
    fun observeAllDeletedMessages(): Flow<List<CachedMessageEntity>>

    @Query("SELECT chatId, COUNT(*) as deletedCount FROM cached_messages WHERE isDeleted = 1 GROUP BY chatId")
    fun observeDeletedCountsByChat(): Flow<List<ChatDeletedCount>>

    @Query("SELECT * FROM cached_messages WHERE chatId = :chatId AND messageId = :messageId LIMIT 1")
    suspend fun getMessage(chatId: Long, messageId: Long): CachedMessageEntity?

    @Query("SELECT * FROM message_edit_history WHERE chatId = :chatId AND messageId = :messageId ORDER BY versionTimestamp DESC")
    fun observeEditHistory(chatId: Long, messageId: Long): Flow<List<MessageEditHistoryEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertMessage(entity: CachedMessageEntity)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertMessages(entities: List<CachedMessageEntity>)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertEditHistory(entry: MessageEditHistoryEntity)

    @Query(
        "UPDATE cached_messages SET isDeleted = 1, deletedAt = :deletedAt " +
            "WHERE chatId = :chatId AND messageId IN (:messageIds) AND isDeleted = 0"
    )
    suspend fun markMessagesDeleted(chatId: Long, messageIds: List<Long>, deletedAt: Long): Int

    @Query("DELETE FROM cached_messages WHERE chatId = :chatId AND messageId = :messageId")
    suspend fun permanentlyDeleteMessage(chatId: Long, messageId: Long)

    @Query("DELETE FROM cached_messages WHERE isDeleted = 1")
    suspend fun clearAllDeletedMessages()

    @Query("DELETE FROM message_edit_history")
    suspend fun clearAllEditHistory()

    @Query("DELETE FROM cached_messages")
    suspend fun clearAllCachedMessages()
}
