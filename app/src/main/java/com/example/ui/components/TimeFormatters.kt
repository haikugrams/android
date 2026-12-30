package com.example.ui.components

import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale

object TimeFormatters {
    private val ruLocale = Locale("ru", "RU")

    fun formatMessageTime(epochSeconds: Int): String {
        if (epochSeconds <= 0) return ""
        val fmt = SimpleDateFormat("HH:mm", ruLocale)
        return fmt.format(Date(epochSeconds * 1000L))
    }

    fun formatDateTimeMillis(millis: Long): String {
        if (millis <= 0L) return "—"
        val fmt = SimpleDateFormat("d MMM yyyy, HH:mm:ss", ruLocale)
        return fmt.format(Date(millis))
    }

    fun formatDateTimeSeconds(epochSeconds: Int): String {
        if (epochSeconds <= 0) return "—"
        return formatDateTimeMillis(epochSeconds * 1000L)
    }

    fun formatChatListDate(epochSeconds: Int): String {
        if (epochSeconds <= 0) return ""
        val now = Calendar.getInstance()
        val msgCal = Calendar.getInstance().apply { timeInMillis = epochSeconds * 1000L }

        return when {
            now.get(Calendar.YEAR) == msgCal.get(Calendar.YEAR) &&
                now.get(Calendar.DAY_OF_YEAR) == msgCal.get(Calendar.DAY_OF_YEAR) -> {
                SimpleDateFormat("HH:mm", ruLocale).format(msgCal.time)
            }
            now.get(Calendar.YEAR) == msgCal.get(Calendar.YEAR) &&
                now.get(Calendar.DAY_OF_YEAR) - msgCal.get(Calendar.DAY_OF_YEAR) < 7 -> {
                SimpleDateFormat("EEE", ruLocale).format(msgCal.time)
                    .replaceFirstChar { it.uppercaseChar() }
            }
            now.get(Calendar.YEAR) == msgCal.get(Calendar.YEAR) -> {
                SimpleDateFormat("d MMM", ruLocale).format(msgCal.time)
            }
            else -> {
                SimpleDateFormat("dd.MM.yy", ruLocale).format(msgCal.time)
            }
        }
    }

    fun formatDayHeader(epochSeconds: Int): String {
        if (epochSeconds <= 0) return ""
        val now = Calendar.getInstance()
        val msgCal = Calendar.getInstance().apply { timeInMillis = epochSeconds * 1000L }

        return when {
            now.get(Calendar.YEAR) == msgCal.get(Calendar.YEAR) &&
                now.get(Calendar.DAY_OF_YEAR) == msgCal.get(Calendar.DAY_OF_YEAR) -> "Сегодня"
            now.get(Calendar.YEAR) == msgCal.get(Calendar.YEAR) &&
                now.get(Calendar.DAY_OF_YEAR) - msgCal.get(Calendar.DAY_OF_YEAR) == 1 -> "Вчера"
            now.get(Calendar.YEAR) == msgCal.get(Calendar.YEAR) -> {
                SimpleDateFormat("d MMMM", ruLocale).format(msgCal.time)
            }
            else -> {
                SimpleDateFormat("d MMMM yyyy", ruLocale).format(msgCal.time)
            }
        }
    }

    fun dayKey(epochSeconds: Int): Int {
        val cal = Calendar.getInstance().apply { timeInMillis = epochSeconds * 1000L }
        return cal.get(Calendar.YEAR) * 1000 + cal.get(Calendar.DAY_OF_YEAR)
    }
}
