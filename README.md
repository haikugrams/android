## HaikuGram for Android

<img height="92" alt="1000100701" src="https://github.com/user-attachments/assets/b60b2eee-ca89-47ae-a908-d5551d6215a9" />

***

**HaikuGram for Android** is an unofficial fork of Telegram Android. It does not use another fork as a base.

## Disclaimer

**By using HaikuGram, you put your account at risk of being blocked**: HaikuGram contains features that violate Telegram's TOS.

## Features List

- Formatting time (adding seconds)
- Copy+: Improved copying
- Hiding your phone number: for video recordings
- Anti-Delete Messages (❗TOS): Shows deleted messages by saving them to a local database stored on your smartphone
- Ghost Mode (❗TOS): Hides online
- Local Premium: Allows you to send custom emojis without premium. Visible only to you.

## How to build

1. Clone the repository using Git
```bash
git clone https://github.com/haikugrams/android
```
2. Edit `haikugram-fork/apply_haikugram_patch.py` script: this is the main script responsible for patching telegram.
3. Upload changes to the GitHub
4. Create your own secrets of actions `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` at the environment `tg`.
5. Run the `build-haikugram` workflow
