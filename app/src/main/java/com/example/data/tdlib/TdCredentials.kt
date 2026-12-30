package com.example.data.tdlib

data class TdCredentials(
    val apiId: Int,
    val apiHash: String
) {
    val isValid: Boolean
        get() = apiId > 0 && apiHash.trim().length >= 16

    companion object {
        fun fromStored(apiId: Int, apiHash: String): TdCredentials {
            return TdCredentials(
                apiId = apiId,
                apiHash = apiHash.trim()
            )
        }

        fun validate(rawApiId: String, rawApiHash: String): String? {
            val id = rawApiId.trim().toIntOrNull()
            if (id == null || id <= 0) {
                return "API ID должен быть положительным числом"
            }
            val hash = rawApiHash.trim()
            if (hash.length < 16) {
                return "API Hash слишком короткий (обычно 32 символа)"
            }
            if (!hash.all { it.isLetterOrDigit() }) {
                return "API Hash должен содержать только буквы и цифры"
            }
            return null
        }
    }
}
