# HaikuGram — Автопатч настоящего Telegram-Android (с телефона)

В этой папке лежит готовый комплект для превращения **официального `TelegramMessenger/Telegram-Android`** в **HaikuGram** без ПК и кабеля — всё делает GitHub Actions прямо в облаке.

## Что меняет патч
- **Брендинг и пакет**: `AppName` → `HaikuGram`, `applicationId` → `org.haikugram.messenger` (ставится **рядом** с обычным Telegram без конфликтов) + подгоняет `google-services.json`.
- **SQLite-архив удалений**: добавляет лёгкую таблицу `haiku_deleted_messages(uid, mid, deleted_at)` в родную `cache4.db` — **не ломает** схему `messages_v2` и бинарный формат `TLRPC.Message`.
- **Перехват удалений**: в `MessagesStorage.java` при включённом тумблере удалённые сообщения не стираются из БД, а сохраняются с пометкой `haikuDeleted`.
- **Отрисовка в родном `ChatMessageCell`**:
  - весь пузырь удалённого сообщения рендерится с **50% прозрачностью** (`saveLayerAlpha(..., 128)` в безопасном `try/finally`),
  - прямо в таймбаре рядом с временем и «изменено» рисуется аккуратная **векторная иконка корзины** в текущем цвете темы.
- **Тумблер в настройках**: пункт в меню настроек (`SettingsActivity`) для включения/выключения перехвата на лету.

## Как собрать APK прямо с телефона (3 шага)

1. Открой `https://github.com/TelegramMessenger/Telegram-Android` и нажми **Fork** (создастся твоя копия репозитория).
2. В своём форке создай два файла (через кнопку **Add file → Create new file** в браузере телефона):
   - `.github/workflows/build-haikugram.yml` — вставь содержимое `haikugram-fork/build-haikugram-from-telegram.yml`
   - `haikugram-fork/apply_haikugram_patch.py` — вставь содержимое `haikugram-fork/apply_haikugram_patch.py`
3. Зайди во вкладку **Actions** → выбери **Build HaikuGram Fork (Telegram-Android)** → **Run workflow** (при желании укажи свои `api_id` и `api_hash` с `my.telegram.org`, либо добавь их заранее в **Settings → Secrets and variables → Actions** как `TELEGRAM_API_ID` и `TELEGRAM_API_HASH`).

После зелёной галочки спустись вниз страницы запуска в раздел **Artifacts** и скачай **`HaikuGram-TelegramFork-APK`**.

> Примечание: из-за смены `applicationId` push-уведомления Firebase Google Play не работают без твоего собственного `google-services.json`, но фоновые уведомления через собственный сервис Telegram работают.
