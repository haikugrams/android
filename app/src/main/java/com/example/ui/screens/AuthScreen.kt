package com.example.ui.screens

import androidx.compose.animation.AnimatedContent
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowForward
import androidx.compose.material.icons.outlined.Key
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.Phone
import androidx.compose.material.icons.outlined.Sms
import androidx.compose.material.icons.rounded.DarkMode
import androidx.compose.material.icons.rounded.LightMode
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Visibility
import androidx.compose.material.icons.rounded.VisibilityOff
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.R
import com.example.domain.model.AuthUiState
import com.example.domain.model.ChatMessage
import com.example.ui.components.MessageBubble
import com.example.ui.theme.HaikuTheme
import com.example.ui.theme.JetBrainsMonoFontFamily

@Composable
fun AuthScreen(
    authState: AuthUiState,
    isDarkTheme: Boolean,
    savedApiId: Int,
    savedApiHash: String,
    onToggleTheme: () -> Unit,
    onSaveCredentials: (String, String) -> String?,
    onEditCredentials: () -> Unit,
    onSubmitPhone: (String) -> Unit,
    onSubmitCode: (String) -> Unit,
    onSubmitPassword: (String) -> Unit,
    onSubmitRegistration: (String, String) -> Unit,
    onRetry: () -> Unit,
    modifier: Modifier = Modifier
) {
    val bgBrush = if (isDarkTheme) {
        Brush.verticalGradient(listOf(Color(0xFF17212B), Color(0xFF0E1621)))
    } else {
        Brush.verticalGradient(listOf(Color(0xFFFFFFFF), Color(0xFFEFF5FA)))
    }

    Box(
        modifier = modifier
            .fillMaxSize()
            .background(bgBrush)
            .windowInsetsPadding(WindowInsets.safeDrawing)
            .imePadding()
    ) {
        IconButton(
            onClick = onToggleTheme,
            modifier = Modifier
                .align(Alignment.TopEnd)
                .padding(8.dp)
                .testTag("auth_theme_toggle")
        ) {
            Icon(
                imageVector = if (isDarkTheme) Icons.Rounded.LightMode else Icons.Rounded.DarkMode,
                contentDescription = "Переключить тему",
                tint = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }

        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 24.dp, vertical = 20.dp)
                .widthIn(max = 460.dp)
                .align(Alignment.Center),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center
        ) {
            Surface(
                shape = RoundedCornerShape(28.dp),
                shadowElevation = 6.dp,
                color = Color(0xFF17212B),
                modifier = Modifier.size(148.dp)
            ) {
                Image(
                    painter = painterResource(R.drawable.haikugram_login_art_1797966856709),
                    contentDescription = "HaikuGram логотип",
                    contentScale = ContentScale.Crop,
                    modifier = Modifier.fillMaxSize()
                )
            }

            Spacer(modifier = Modifier.height(20.dp))

            Text(
                text = "HaikuGram",
                style = MaterialTheme.typography.headlineMedium,
                fontWeight = FontWeight.Bold,
                color = MaterialTheme.colorScheme.onBackground
            )

            Spacer(modifier = Modifier.height(6.dp))

            Text(
                text = "Telegram-клиент на TDLib с сохранением удалённых сообщений",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center
            )

            Spacer(modifier = Modifier.height(24.dp))

            AnimatedContent(targetState = authState, label = "auth_state") { state ->
                when (state) {
                    AuthUiState.Initializing, AuthUiState.LoggingOut -> {
                        Column(
                            horizontalAlignment = Alignment.CenterHorizontally,
                            modifier = Modifier.padding(vertical = 24.dp)
                        ) {
                            CircularProgressIndicator(
                                color = MaterialTheme.colorScheme.primary,
                                strokeWidth = 3.dp
                            )
                            Spacer(modifier = Modifier.height(14.dp))
                            Text(
                                text = if (state is AuthUiState.LoggingOut) "Выход из аккаунта..." else "Запуск TDLib...",
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                    }

                    AuthUiState.MissingApiCredentials -> {
                        ApiCredentialsFormCard(
                            initialApiId = if (savedApiId > 0) savedApiId.toString() else "",
                            initialApiHash = savedApiHash,
                            onSave = onSaveCredentials
                        )
                    }

                    is AuthUiState.WaitPhoneNumber -> {
                        PhoneStep(
                            errorMessage = state.errorMessage,
                            onSubmit = onSubmitPhone,
                            onEditCredentials = onEditCredentials
                        )
                    }

                    is AuthUiState.WaitCode -> {
                        CodeStep(
                            phoneNumber = state.phoneNumber,
                            codeLength = state.codeLength,
                            errorMessage = state.errorMessage,
                            onSubmit = onSubmitCode
                        )
                    }

                    is AuthUiState.WaitPassword -> {
                        PasswordStep(
                            hint = state.hint,
                            errorMessage = state.errorMessage,
                            onSubmit = onSubmitPassword
                        )
                    }

                    is AuthUiState.WaitRegistration -> {
                        RegistrationStep(
                            errorMessage = state.errorMessage,
                            onSubmit = onSubmitRegistration
                        )
                    }

                    is AuthUiState.Error -> {
                        ErrorStep(
                            message = state.message,
                            onRetry = onRetry,
                            onEditCredentials = onEditCredentials
                        )
                    }

                    AuthUiState.Ready -> Unit
                }
            }
        }
    }
}

@Composable
private fun ApiCredentialsFormCard(
    initialApiId: String,
    initialApiHash: String,
    onSave: (String, String) -> String?
) {
    val colors = HaikuTheme.colors
    var apiId by rememberSaveable { mutableStateOf(initialApiId) }
    var apiHash by rememberSaveable { mutableStateOf(initialApiHash) }
    var hashVisible by rememberSaveable { mutableStateOf(false) }
    var validationError by rememberSaveable { mutableStateOf<String?>(null) }

    Column(
        modifier = Modifier.fillMaxWidth(),
        verticalArrangement = Arrangement.spacedBy(14.dp)
    ) {
        Surface(
            color = MaterialTheme.colorScheme.surface,
            shape = RoundedCornerShape(18.dp),
            tonalElevation = 2.dp,
            modifier = Modifier.fillMaxWidth()
        ) {
            Column(modifier = Modifier.padding(18.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(
                        modifier = Modifier
                            .size(38.dp)
                            .clip(CircleShape)
                            .background(MaterialTheme.colorScheme.primaryContainer),
                        contentAlignment = Alignment.Center
                    ) {
                        Icon(
                            imageVector = Icons.Outlined.Key,
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.primary,
                            modifier = Modifier.size(20.dp)
                        )
                    }
                    Spacer(modifier = Modifier.width(12.dp))
                    Text(
                        text = "Ключи Telegram API",
                        style = MaterialTheme.typography.titleMedium,
                        color = MaterialTheme.colorScheme.onSurface
                    )
                }

                Spacer(modifier = Modifier.height(10.dp))

                Text(
                    text = "Введите свой API ID и API Hash с my.telegram.org (раздел «API development tools»). Ключи сохранятся только на этом устройстве.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )

                Spacer(modifier = Modifier.height(14.dp))

                OutlinedTextField(
                    value = apiId,
                    onValueChange = {
                        apiId = it.filter(Char::isDigit)
                        validationError = null
                    },
                    label = { Text("API ID") },
                    placeholder = { Text("12345678") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(
                        keyboardType = KeyboardType.Number,
                        imeAction = ImeAction.Next
                    ),
                    textStyle = MaterialTheme.typography.bodyLarge.copy(
                        fontFamily = JetBrainsMonoFontFamily
                    ),
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier
                        .fillMaxWidth()
                        .testTag("api_id_input")
                )

                Spacer(modifier = Modifier.height(10.dp))

                OutlinedTextField(
                    value = apiHash,
                    onValueChange = {
                        apiHash = it.trim()
                        validationError = null
                    },
                    label = { Text("API Hash") },
                    placeholder = { Text("0123456789abcdef...") },
                    singleLine = true,
                    trailingIcon = {
                        IconButton(onClick = { hashVisible = !hashVisible }) {
                            Icon(
                                imageVector = if (hashVisible) Icons.Rounded.VisibilityOff else Icons.Rounded.Visibility,
                                contentDescription = if (hashVisible) "Скрыть API Hash" else "Показать API Hash"
                            )
                        }
                    },
                    visualTransformation = if (hashVisible) VisualTransformation.None else PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(
                        keyboardType = KeyboardType.Ascii,
                        imeAction = ImeAction.Done
                    ),
                    keyboardActions = KeyboardActions(
                        onDone = { validationError = onSave(apiId, apiHash) }
                    ),
                    textStyle = MaterialTheme.typography.bodyMedium.copy(
                        fontFamily = JetBrainsMonoFontFamily
                    ),
                    isError = validationError != null,
                    supportingText = validationError?.let { { Text(it) } },
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier
                        .fillMaxWidth()
                        .testTag("api_hash_input")
                )

                Spacer(modifier = Modifier.height(14.dp))

                Button(
                    onClick = { validationError = onSave(apiId, apiHash) },
                    enabled = apiId.isNotBlank() && apiHash.isNotBlank(),
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(48.dp)
                        .testTag("save_api_credentials_button"),
                    shape = RoundedCornerShape(12.dp)
                ) {
                    Text("Сохранить и подключить", fontWeight = FontWeight.SemiBold)
                    Spacer(modifier = Modifier.width(8.dp))
                    Icon(
                        imageVector = Icons.AutoMirrored.Rounded.ArrowForward,
                        contentDescription = null,
                        modifier = Modifier.size(18.dp)
                    )
                }
            }
        }

        // Visual style preview of deleted message rendering
        Surface(
            color = colors.chatWallpaperTop.copy(alpha = if (colors.isDark) 0.9f else 0.7f),
            shape = RoundedCornerShape(18.dp),
            modifier = Modifier.fillMaxWidth()
        ) {
            Column(
                modifier = Modifier.padding(vertical = 12.dp, horizontal = 8.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp)
            ) {
                Text(
                    text = "Как выглядят сообщения в HaikuGram",
                    style = MaterialTheme.typography.labelMedium,
                    color = if (colors.isDark) Color(0xFF9FB0C2) else Color(0xFF3E5A49),
                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 2.dp)
                )
                HorizontalDivider(
                    color = Color.White.copy(alpha = 0.08f),
                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp)
                )
                val nowSec = remember { (System.currentTimeMillis() / 1000L).toInt() }
                MessageBubble(
                    message = ChatMessage(
                        id = -1L,
                        chatId = 0L,
                        senderId = 1L,
                        senderName = "",
                        text = "Обычное сообщение в чате",
                        date = nowSec - 120,
                        isOutgoing = false
                    ),
                    showSenderName = false,
                    onClick = {},
                    onLongClick = {}
                )
                MessageBubble(
                    message = ChatMessage(
                        id = -2L,
                        chatId = 0L,
                        senderId = 1L,
                        senderName = "",
                        text = "Это сообщение было удалено",
                        date = nowSec - 60,
                        isOutgoing = false,
                        isEdited = true,
                        isDeleted = true
                    ),
                    showSenderName = false,
                    onClick = {},
                    onLongClick = {}
                )
                MessageBubble(
                    message = ChatMessage(
                        id = -3L,
                        chatId = 0L,
                        senderId = 2L,
                        senderName = "",
                        text = "Исходящее удалённое сообщение",
                        date = nowSec,
                        isOutgoing = true,
                        isRead = true,
                        isDeleted = true
                    ),
                    showSenderName = false,
                    onClick = {},
                    onLongClick = {}
                )
            }
        }
    }
}

@Composable
private fun PhoneStep(
    errorMessage: String?,
    onSubmit: (String) -> Unit,
    onEditCredentials: () -> Unit
) {
    var phone by rememberSaveable { mutableStateOf("+") }
    Column(modifier = Modifier.fillMaxWidth()) {
        Text(
            text = "Вход в Telegram",
            style = MaterialTheme.typography.titleLarge,
            color = MaterialTheme.colorScheme.onBackground
        )
        Spacer(modifier = Modifier.height(6.dp))
        Text(
            text = "Введите номер телефона в международном формате",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
        Spacer(modifier = Modifier.height(16.dp))
        OutlinedTextField(
            value = phone,
            onValueChange = { phone = it },
            label = { Text("Номер телефона") },
            placeholder = { Text("+7 999 123 45 67") },
            leadingIcon = {
                Icon(imageVector = Icons.Outlined.Phone, contentDescription = null)
            },
            isError = errorMessage != null,
            supportingText = errorMessage?.let { { Text(it) } },
            singleLine = true,
            keyboardOptions = KeyboardOptions(
                keyboardType = KeyboardType.Phone,
                imeAction = ImeAction.Done
            ),
            keyboardActions = KeyboardActions(onDone = { onSubmit(phone) }),
            shape = RoundedCornerShape(14.dp),
            colors = OutlinedTextFieldDefaults.colors(
                focusedBorderColor = MaterialTheme.colorScheme.primary
            ),
            modifier = Modifier
                .fillMaxWidth()
                .testTag("phone_input")
        )
        Spacer(modifier = Modifier.height(16.dp))
        Button(
            onClick = { onSubmit(phone) },
            enabled = phone.length >= 6,
            shape = RoundedCornerShape(14.dp),
            colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.primary),
            modifier = Modifier
                .fillMaxWidth()
                .height(50.dp)
                .testTag("submit_phone_button")
        ) {
            Text("Продолжить", fontWeight = FontWeight.SemiBold)
            Spacer(modifier = Modifier.width(8.dp))
            Icon(
                imageVector = Icons.AutoMirrored.Rounded.ArrowForward,
                contentDescription = null,
                modifier = Modifier.size(18.dp)
            )
        }
        Spacer(modifier = Modifier.height(6.dp))
        TextButton(
            onClick = onEditCredentials,
            modifier = Modifier
                .align(Alignment.CenterHorizontally)
                .testTag("edit_credentials_button")
        ) {
            Icon(
                imageVector = Icons.Outlined.Key,
                contentDescription = null,
                modifier = Modifier.size(16.dp)
            )
            Spacer(modifier = Modifier.width(6.dp))
            Text("Изменить API ID / Hash")
        }
    }
}

@Composable
private fun CodeStep(
    phoneNumber: String,
    codeLength: Int,
    errorMessage: String?,
    onSubmit: (String) -> Unit
) {
    var code by rememberSaveable { mutableStateOf("") }
    Column(modifier = Modifier.fillMaxWidth()) {
        Text(
            text = "Код подтверждения",
            style = MaterialTheme.typography.titleLarge,
            color = MaterialTheme.colorScheme.onBackground
        )
        Spacer(modifier = Modifier.height(6.dp))
        Text(
            text = "Мы отправили код из $codeLength цифр для $phoneNumber",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
        Spacer(modifier = Modifier.height(16.dp))
        OutlinedTextField(
            value = code,
            onValueChange = { if (it.length <= 8) code = it.filter(Char::isDigit) },
            label = { Text("Код") },
            leadingIcon = {
                Icon(imageVector = Icons.Outlined.Sms, contentDescription = null)
            },
            isError = errorMessage != null,
            supportingText = errorMessage?.let { { Text(it) } },
            singleLine = true,
            keyboardOptions = KeyboardOptions(
                keyboardType = KeyboardType.Number,
                imeAction = ImeAction.Done
            ),
            keyboardActions = KeyboardActions(onDone = { onSubmit(code) }),
            shape = RoundedCornerShape(14.dp),
            modifier = Modifier
                .fillMaxWidth()
                .testTag("code_input")
        )
        Spacer(modifier = Modifier.height(16.dp))
        Button(
            onClick = { onSubmit(code) },
            enabled = code.length >= 4,
            shape = RoundedCornerShape(14.dp),
            modifier = Modifier
                .fillMaxWidth()
                .height(50.dp)
                .testTag("submit_code_button")
        ) {
            Text("Подтвердить", fontWeight = FontWeight.SemiBold)
        }
    }
}

@Composable
private fun PasswordStep(
    hint: String,
    errorMessage: String?,
    onSubmit: (String) -> Unit
) {
    var password by rememberSaveable { mutableStateOf("") }
    var visible by rememberSaveable { mutableStateOf(false) }

    Column(modifier = Modifier.fillMaxWidth()) {
        Text(
            text = "Облачный пароль",
            style = MaterialTheme.typography.titleLarge,
            color = MaterialTheme.colorScheme.onBackground
        )
        Spacer(modifier = Modifier.height(6.dp))
        Text(
            text = if (hint.isNotBlank()) "Подсказка: $hint" else "Введите пароль двухэтапной аутентификации",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
        Spacer(modifier = Modifier.height(16.dp))
        OutlinedTextField(
            value = password,
            onValueChange = { password = it },
            label = { Text("Пароль") },
            leadingIcon = {
                Icon(imageVector = Icons.Outlined.Lock, contentDescription = null)
            },
            trailingIcon = {
                IconButton(onClick = { visible = !visible }) {
                    Icon(
                        imageVector = if (visible) Icons.Rounded.VisibilityOff else Icons.Rounded.Visibility,
                        contentDescription = if (visible) "Скрыть пароль" else "Показать пароль"
                    )
                }
            },
            visualTransformation = if (visible) VisualTransformation.None else PasswordVisualTransformation(),
            isError = errorMessage != null,
            supportingText = errorMessage?.let { { Text(it) } },
            singleLine = true,
            keyboardOptions = KeyboardOptions(
                keyboardType = KeyboardType.Password,
                imeAction = ImeAction.Done
            ),
            keyboardActions = KeyboardActions(onDone = { onSubmit(password) }),
            shape = RoundedCornerShape(14.dp),
            modifier = Modifier
                .fillMaxWidth()
                .testTag("password_input")
        )
        Spacer(modifier = Modifier.height(16.dp))
        Button(
            onClick = { onSubmit(password) },
            enabled = password.isNotEmpty(),
            shape = RoundedCornerShape(14.dp),
            modifier = Modifier
                .fillMaxWidth()
                .height(50.dp)
                .testTag("submit_password_button")
        ) {
            Text("Войти", fontWeight = FontWeight.SemiBold)
        }
    }
}

@Composable
private fun RegistrationStep(errorMessage: String?, onSubmit: (String, String) -> Unit) {
    var firstName by rememberSaveable { mutableStateOf("") }
    var lastName by rememberSaveable { mutableStateOf("") }

    Column(modifier = Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text(
            text = "Ваш профиль",
            style = MaterialTheme.typography.titleLarge,
            color = MaterialTheme.colorScheme.onBackground
        )
        OutlinedTextField(
            value = firstName,
            onValueChange = { firstName = it },
            label = { Text("Имя") },
            singleLine = true,
            shape = RoundedCornerShape(14.dp),
            modifier = Modifier.fillMaxWidth()
        )
        OutlinedTextField(
            value = lastName,
            onValueChange = { lastName = it },
            label = { Text("Фамилия (необязательно)") },
            singleLine = true,
            isError = errorMessage != null,
            supportingText = errorMessage?.let { { Text(it) } },
            shape = RoundedCornerShape(14.dp),
            modifier = Modifier.fillMaxWidth()
        )
        Button(
            onClick = { onSubmit(firstName, lastName) },
            enabled = firstName.isNotBlank(),
            shape = RoundedCornerShape(14.dp),
            modifier = Modifier
                .fillMaxWidth()
                .height(50.dp)
        ) {
            Text("Завершить регистрацию", fontWeight = FontWeight.SemiBold)
        }
    }
}

@Composable
private fun ErrorStep(
    message: String,
    onRetry: () -> Unit,
    onEditCredentials: () -> Unit
) {
    Surface(
        color = MaterialTheme.colorScheme.error.copy(alpha = 0.12f),
        shape = RoundedCornerShape(16.dp),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(
            modifier = Modifier.padding(18.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            Text(
                text = "Ошибка TDLib",
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.error
            )
            Spacer(modifier = Modifier.height(6.dp))
            Text(
                text = message,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurface,
                textAlign = TextAlign.Center
            )
            Spacer(modifier = Modifier.height(14.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                TextButton(
                    onClick = onEditCredentials,
                    modifier = Modifier.height(48.dp)
                ) {
                    Text("Изменить ключи")
                }
                Button(
                    onClick = onRetry,
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier.height(48.dp)
                ) {
                    Text("Повторить")
                }
            }
        }
    }
}
