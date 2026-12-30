package com.example.data.local

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map

private val Context.haikuDataStore: DataStore<Preferences> by preferencesDataStore(name = "haikugram_prefs")

data class HaikuSettings(
    val darkTheme: Boolean = true,
    val saveDeletedMessages: Boolean = true,
    val saveEditHistory: Boolean = true,
    val showDeletedBadgeInList: Boolean = true,
    val ghostOpacityPercent: Int = 50,
    val telegramApiId: Int = 0,
    val telegramApiHash: String = ""
)

class HaikuPreferences(private val context: Context) {
    private object Keys {
        val DARK_THEME = booleanPreferencesKey("dark_theme")
        val SAVE_DELETED = booleanPreferencesKey("save_deleted")
        val SAVE_EDIT_HISTORY = booleanPreferencesKey("save_edit_history")
        val SHOW_DELETED_BADGE = booleanPreferencesKey("show_deleted_badge")
        val TELEGRAM_API_ID = intPreferencesKey("telegram_api_id")
        val TELEGRAM_API_HASH = stringPreferencesKey("telegram_api_hash")
    }

    val settingsFlow: Flow<HaikuSettings> = context.haikuDataStore.data.map { prefs ->
        HaikuSettings(
            darkTheme = prefs[Keys.DARK_THEME] ?: true,
            saveDeletedMessages = prefs[Keys.SAVE_DELETED] ?: true,
            saveEditHistory = prefs[Keys.SAVE_EDIT_HISTORY] ?: true,
            showDeletedBadgeInList = prefs[Keys.SHOW_DELETED_BADGE] ?: true,
            ghostOpacityPercent = 50,
            telegramApiId = prefs[Keys.TELEGRAM_API_ID] ?: 0,
            telegramApiHash = prefs[Keys.TELEGRAM_API_HASH].orEmpty()
        )
    }

    suspend fun setDarkTheme(enabled: Boolean) {
        context.haikuDataStore.edit { it[Keys.DARK_THEME] = enabled }
    }

    suspend fun setSaveDeleted(enabled: Boolean) {
        context.haikuDataStore.edit { it[Keys.SAVE_DELETED] = enabled }
    }

    suspend fun setSaveEditHistory(enabled: Boolean) {
        context.haikuDataStore.edit { it[Keys.SAVE_EDIT_HISTORY] = enabled }
    }

    suspend fun setShowDeletedBadge(enabled: Boolean) {
        context.haikuDataStore.edit { it[Keys.SHOW_DELETED_BADGE] = enabled }
    }

    suspend fun saveTelegramCredentials(apiId: Int, apiHash: String) {
        context.haikuDataStore.edit {
            it[Keys.TELEGRAM_API_ID] = apiId
            it[Keys.TELEGRAM_API_HASH] = apiHash.trim()
        }
    }

    suspend fun clearTelegramCredentials() {
        context.haikuDataStore.edit {
            it.remove(Keys.TELEGRAM_API_ID)
            it.remove(Keys.TELEGRAM_API_HASH)
        }
    }
}
