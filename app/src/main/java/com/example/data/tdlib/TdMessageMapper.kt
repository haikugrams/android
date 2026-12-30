package com.example.data.tdlib

import com.example.data.local.CachedMessageEntity
import com.example.domain.model.ChatMessage
import org.drinkless.tdlib.TdApi

object TdMessageMapper {

    fun extractContentSummary(content: TdApi.MessageContent?): Pair<String, String?> {
        return when (content) {
            is TdApi.MessageText -> content.text.text to null
            is TdApi.MessagePhoto -> (content.caption?.text.orEmpty()) to "Фото"
            is TdApi.MessageVideo -> (content.caption?.text.orEmpty()) to "Видео"
            is TdApi.MessageAnimation -> (content.caption?.text.orEmpty()) to "GIF"
            is TdApi.MessageVoiceNote -> (content.caption?.text.orEmpty()) to "Голосовое сообщение"
            is TdApi.MessageVideoNote -> "" to "Видеосообщение"
            is TdApi.MessageAudio -> {
                val title = listOf(content.audio?.performer, content.audio?.title)
                    .filter { !it.isNullOrBlank() }
                    .joinToString(" — ")
                val caption = content.caption?.text.orEmpty()
                val text = caption.ifBlank { title }
                text to "Аудио"
            }
            is TdApi.MessageDocument -> {
                val fileName = content.document?.fileName.orEmpty()
                val caption = content.caption?.text.orEmpty()
                val text = caption.ifBlank { fileName }
                text to "Файл"
            }
            is TdApi.MessageSticker -> (content.sticker?.emoji.orEmpty()) to "Стикер"
            is TdApi.MessageLocation -> "" to "Геопозиция"
            is TdApi.MessageContact -> {
                val contactName = listOf(content.contact?.firstName, content.contact?.lastName)
                    .filter { !it.isNullOrBlank() }
                    .joinToString(" ")
                contactName to "Контакт"
            }
            is TdApi.MessagePoll -> (content.poll?.question?.text.orEmpty()) to "Опрос"
            is TdApi.MessageCall -> "" to "Звонок"
            else -> "" to "Сообщение"
        }
    }

    fun formatPreview(content: TdApi.MessageContent?): String {
        val (text, media) = extractContentSummary(content)
        return when {
            media != null && text.isNotBlank() -> "$media: $text"
            media != null -> media
            else -> text
        }
    }

    fun extractSenderId(sender: TdApi.MessageSender?): Long {
        return when (sender) {
            is TdApi.MessageSenderUser -> sender.userId
            is TdApi.MessageSenderChat -> sender.chatId
            else -> 0L
        }
    }

    fun extractReplyToMessageId(replyTo: TdApi.MessageReplyTo?): Long {
        return when (replyTo) {
            is TdApi.MessageReplyToMessage -> replyTo.messageId
            else -> 0L
        }
    }

    fun toCachedEntity(
        message: TdApi.Message,
        chatTitle: String,
        senderName: String,
        isRead: Boolean
    ): CachedMessageEntity {
        val (text, mediaLabel) = extractContentSummary(message.content)
        return CachedMessageEntity(
            chatId = message.chatId,
            messageId = message.id,
            chatTitle = chatTitle,
            senderId = extractSenderId(message.senderId),
            senderName = senderName,
            text = text,
            mediaLabel = mediaLabel,
            date = message.date,
            editDate = message.editDate,
            isOutgoing = message.isOutgoing,
            replyToMessageId = extractReplyToMessageId(message.replyTo),
            isDeleted = false,
            deletedAt = 0L,
            isEdited = message.editDate > 0,
            isRead = isRead
        )
    }

    fun toDomain(entity: CachedMessageEntity): ChatMessage {
        return ChatMessage(
            id = entity.messageId,
            chatId = entity.chatId,
            senderId = entity.senderId,
            senderName = entity.senderName,
            text = entity.text,
            mediaLabel = entity.mediaLabel,
            date = entity.date,
            editDate = entity.editDate,
            isOutgoing = entity.isOutgoing,
            isRead = entity.isRead,
            isEdited = entity.isEdited,
            isDeleted = entity.isDeleted,
            deletedAt = entity.deletedAt,
            replyToMessageId = entity.replyToMessageId
        )
    }
}
