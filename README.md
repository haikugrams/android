## HaikuGram for Android

<img height="92" alt="1000100701" src="https://github.com/user-attachments/assets/b60b2eee-ca89-47ae-a908-d5551d6215a9" />

<br>
<br>

<img height="33" alt="Banner" src="https://github.com/user-attachments/assets/e4d10dbe-b34b-4fbd-ad7b-c31b4e84b1d8" />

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
- ID Display: Displays ID of user/group/channel

## How to build

1. Clone the repository using Git
```bash
git clone https://github.com/haikugrams/android
```
2. Edit `haikugram-fork/apply_haikugram_patch.py` script: this is the main script responsible for patching telegram.
3. Upload changes to the GitHub
4. Create your own secrets of actions `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` at the environment `tg`.
5. Run the `build-haikugram` workflow
6. Get your APK in the "Artifacts" section
   
## Important: About forks

The MIT license allows forking the project while preserving the license and text. Additionally for attribution, please use this banner in README.md.

<img height="78" alt="Haiku Attribution Banner" src="https://github.com/user-attachments/assets/2837dbfa-c910-4f1a-83bb-77e0e01131a9" />

