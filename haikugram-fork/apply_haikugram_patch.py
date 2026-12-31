#!/usr/bin/env python3
"""
HaikuGram context-aware patcher for official TelegramMessenger/Telegram-Android.

Usage:
    python3 apply_haikugram_patch.py <path-to-telegram-android-root> \
        [--package org.haikugram.messenger] \
        [--app-name haiku] \
        [--single-abi arm64-v8a] \
        [--api-id 12345] \
        [--api-hash abcdef...]

What it patches:
  1. Drops HaikuGramConfig.java (prefs, SQLite deleted messages + local custom emoji,
     Ghost Mode request filter, Canvas 5-7-5 logo drawable & trash icon).
  2. Drops HaikuSettingsActivity.java ("Настройки Haiku" screen with centered 5-7-5 logo,
     "HaikuGram ver. <version>", and toggles for Anti-Delete, Ghost Mode, Local Premium).
  3. Replaces launcher icons with the dark 5-7-5 haiku vector logo (cyan 7-syllable line).
  4. Replaces "Telegram" -> "haiku" across all values*/strings.xml (preserving URLs,
     domains, @mentions, emails, and XML placeholders).
  5. Changes applicationId -> org.haikugram.messenger + updates google-services.json.
  6. Restricts ABI config to a single architecture (--single-abi arm64-v8a) and adds -g0.
  7. Injects custom API_ID / API_HASH into BuildVars.java (if provided).
  8. Anti-Delete: adds `haikuDeleted` flag in MessageObject.java, persists deleted IDs
     in cache4.db via MessagesStorage.java, renders at 50% opacity + trash icon in timebar.
  9. Ghost Mode: forces offline status and suppresses typing/read requests in ConnectionsManager.java.
 10. Local Premium: unlocks custom emoji selection in UserConfig.java and stores outgoing
     TL_messageEntityCustomEmoji locally in SQLite so the sender keeps seeing them.
 11. SettingsActivity.java: adds "Настройки Haiku" as its own top section opening HaikuSettingsActivity.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import os
import re
import struct
import sys
import zlib
from pathlib import Path
from typing import Optional, Tuple
from xml.sax.saxutils import escape as xml_escape


# ---------------------------------------------------------------------------
# Vector 5-7-5 Haiku Logo XMLs (dark background, white 5/5, cyan 7 middle)
# ---------------------------------------------------------------------------
HAIKU_LOGO_BG_XML = r'''<?xml version="1.0" encoding="utf-8"?>
<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="108dp"
    android:height="108dp"
    android:viewportWidth="108"
    android:viewportHeight="108">
    <path
        android:fillColor="#0D1117"
        android:pathData="M0,0h108v108h-108z" />
</vector>
'''

HAIKU_LOGO_FG_XML = r'''<?xml version="1.0" encoding="utf-8"?>
<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="108dp"
    android:height="108dp"
    android:viewportWidth="108"
    android:viewportHeight="108">
    <!-- 5 syllables (white) -->
    <path
        android:fillColor="#FFFFFF"
        android:pathData="M42.5,36 L65.5,36 A3.5,3.5 0 0,1 65.5,43 L42.5,43 A3.5,3.5 0 0,1 42.5,36 Z" />
    <!-- 7 syllables (cyan / light blue) -->
    <path
        android:fillColor="#29B6F6"
        android:pathData="M35.5,50.5 L72.5,50.5 A3.5,3.5 0 0,1 72.5,57.5 L35.5,57.5 A3.5,3.5 0 0,1 35.5,50.5 Z" />
    <!-- 5 syllables (white) -->
    <path
        android:fillColor="#FFFFFF"
        android:pathData="M42.5,65 L65.5,65 A3.5,3.5 0 0,1 65.5,72 L42.5,72 A3.5,3.5 0 0,1 42.5,65 Z" />
</vector>
'''

HAIKU_LOGO_MONO_XML = r'''<?xml version="1.0" encoding="utf-8"?>
<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="108dp"
    android:height="108dp"
    android:viewportWidth="108"
    android:viewportHeight="108">
    <path
        android:fillColor="#FFFFFF"
        android:pathData="M42.5,36 L65.5,36 A3.5,3.5 0 0,1 65.5,43 L42.5,43 A3.5,3.5 0 0,1 42.5,36 Z" />
    <path
        android:fillColor="#FFFFFF"
        android:pathData="M35.5,50.5 L72.5,50.5 A3.5,3.5 0 0,1 72.5,57.5 L35.5,57.5 A3.5,3.5 0 0,1 35.5,50.5 Z" />
    <path
        android:fillColor="#FFFFFF"
        android:pathData="M42.5,65 L65.5,65 A3.5,3.5 0 0,1 65.5,72 L42.5,72 A3.5,3.5 0 0,1 42.5,65 Z" />
</vector>
'''

HAIKU_ADAPTIVE_ICON_XML = r'''<?xml version="1.0" encoding="utf-8"?>
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
    <background android:drawable="@drawable/ic_haiku_logo_bg" />
    <foreground android:drawable="@drawable/ic_haiku_logo_fg" />
    <monochrome android:drawable="@drawable/ic_haiku_logo_monochrome" />
</adaptive-icon>
'''

HAIKU_SETTINGS_ICON_XML = r'''<?xml version="1.0" encoding="utf-8"?>
<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="24dp"
    android:height="24dp"
    android:viewportWidth="24"
    android:viewportHeight="24">
    <path
        android:fillColor="#FFFFFF"
        android:pathData="M6.5,5.5 L17.5,5.5 A1.5,1.5 0 0,1 17.5,8.5 L6.5,8.5 A1.5,1.5 0 0,1 6.5,5.5 Z" />
    <path
        android:fillColor="#29B6F6"
        android:pathData="M3.5,10.5 L20.5,10.5 A1.5,1.5 0 0,1 20.5,13.5 L3.5,13.5 A1.5,1.5 0 0,1 3.5,10.5 Z" />
    <path
        android:fillColor="#FFFFFF"
        android:pathData="M6.5,15.5 L17.5,15.5 A1.5,1.5 0 0,1 17.5,18.5 L6.5,18.5 A1.5,1.5 0 0,1 6.5,15.5 Z" />
</vector>
'''

HAIKU_LOGO_FULL_XML = r'''<?xml version="1.0" encoding="utf-8"?>
<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="108dp"
    android:height="108dp"
    android:viewportWidth="108"
    android:viewportHeight="108">
    <path
        android:fillColor="#0D1117"
        android:pathData="M24,0 L84,0 A24,24 0 0,1 108,24 L108,84 A24,24 0 0,1 84,108 L24,108 A24,24 0 0,1 0,84 L0,24 A24,24 0 0,1 24,0 Z" />
    <path
        android:fillColor="#FFFFFF"
        android:pathData="M36,28 L72,28 A5.5,5.5 0 0,1 72,39 L36,39 A5.5,5.5 0 0,1 36,28 Z" />
    <path
        android:fillColor="#29B6F6"
        android:pathData="M25,48.5 L83,48.5 A5.5,5.5 0 0,1 83,59.5 L25,59.5 A5.5,5.5 0 0,1 25,48.5 Z" />
    <path
        android:fillColor="#FFFFFF"
        android:pathData="M36,69 L72,69 A5.5,5.5 0 0,1 72,80 L36,80 A5.5,5.5 0 0,1 36,69 Z" />
</vector>
'''

HAIKU_SPLASH_ICON_XML = r'''<?xml version="1.0" encoding="utf-8"?>
<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="108dp"
    android:height="108dp"
    android:viewportWidth="108"
    android:viewportHeight="108">
    <!-- Circular dark badge fitted inside Android 12+ splash safe zone -->
    <path
        android:fillColor="#0D1117"
        android:pathData="M54,18 A36,36 0 1,0 54,90 A36,36 0 1,0 54,18 Z" />
    <path
        android:fillColor="#FFFFFF"
        android:pathData="M42.5,38.5 L65.5,38.5 A3.2,3.2 0 0,1 65.5,44.9 L42.5,44.9 A3.2,3.2 0 0,1 42.5,38.5 Z" />
    <path
        android:fillColor="#29B6F6"
        android:pathData="M35.5,50.8 L72.5,50.8 A3.2,3.2 0 0,1 72.5,57.2 L35.5,57.2 A3.2,3.2 0 0,1 35.5,50.8 Z" />
    <path
        android:fillColor="#FFFFFF"
        android:pathData="M42.5,63.1 L65.5,63.1 A3.2,3.2 0 0,1 65.5,69.5 L42.5,69.5 A3.2,3.2 0 0,1 42.5,63.1 Z" />
</vector>
'''


# ---------------------------------------------------------------------------
# Self-contained Java helper injected into org.telegram.messenger
# ---------------------------------------------------------------------------
HAIKUGRAM_CONFIG_JAVA = r'''package org.telegram.messenger;

import android.app.Dialog;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.text.Editable;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.util.LongSparseArray;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewTreeObserver;
import android.view.Window;
import android.view.WindowManager;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;
import org.telegram.SQLite.SQLiteCursor;
import org.telegram.SQLite.SQLiteDatabase;
import org.telegram.SQLite.SQLitePreparedStatement;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.TLObject;
import org.telegram.tgnet.TLRPC;

import java.lang.ref.WeakReference;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.WeakHashMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * HaikuGram configuration, runtime branding, SQLite storage (anti-delete + local custom emoji),
 * Ghost Mode request interceptor, and Canvas 5-7-5 logo / badge / trash-icon renderer.
 * Injected automatically by apply_haikugram_patch.py.
 */
public final class HaikuGramConfig {

    public static final String APP_BRAND = "__HAIKU_APP_BRAND__";

    private static final String PREFS_NAME = "haikugram_prefs";
    private static final String KEY_KEEP_DELETED = "keep_deleted_messages";
    private static final String KEY_GHOST_MODE = "ghost_mode";
    private static final String KEY_LOCAL_PREMIUM = "local_premium";
    private static final String KEY_ID_DISPLAY_MODE = "id_display_mode";
    private static final String KEY_SHOW_SECONDS = "show_seconds_in_clock";
    private static final String KEY_HIDE_PHONE = "hide_phone_number";
    private static final String KEY_COPY_PLUS = "copy_plus";
    private static final String KEY_QUICK_REPLIES_ENABLED = "quick_replies_enabled";
    private static final String KEY_QUICK_REPLIES_LIST = "quick_replies_list";
    private static final String KEY_QUICK_REPLIES_MODE = "quick_replies_mode";
    private static final String KEY_TRANSLATE_BUTTON = "translate_button_enabled";
    private static final String KEY_TRANSLATE_WHOLE_CHAT = "translate_whole_chat";
    private static final String KEY_TRANSLATE_PROVIDER = "translate_provider";
    private static final String KEY_TRANSLATE_TARGET_LANG = "translate_target_lang";
    private static final String KEY_TRANSLATE_SKIP_LANGS = "translate_skip_langs";
    private static final String KEY_ZALGO_FILTER = "zalgo_filter";

    public static final String TRANSLATE_PROVIDER_GOOGLE = "google";
    public static final String TRANSLATE_PROVIDER_YANDEX = "yandex";
    public static final String TRANSLATE_PROVIDER_MICROSOFT = "microsoft";
    public static final String TRANSLATE_LANG_APP = "app";

    public static final int ID_MODE_HIDE = 0;
    public static final int ID_MODE_TELEGRAM_API = 1;
    public static final int ID_MODE_BOT_API = 2;

    public static final int QR_MODE_BUTTON = 0;
    public static final int QR_MODE_SLASH = 1;
    public static final int QR_MODE_BOTH = 2;

    public static final String MASKED_PHONE = "+*** *** ****";
    public static final String URL_GITHUB = "https://github.com/haikugrams/android";
    public static final String URL_TG_CHANNEL_DEEP = "tg://resolve?domain=haikugram_fork";
    public static final String URL_TG_CHANNEL_WEB = "https://t.me/haikugram_fork";

    private static final String TABLE_DELETED = "haiku_deleted_messages";
    private static final String TABLE_LOCAL_EMOJI = "haiku_local_emoji";

    private static final Pattern PRESERVE_PATTERN = Pattern.compile(
        "(https?://\\S+|t\\.me/\\S+|telegram\\.(?:org|me)\\S*|[\\w.+-]+@[\\w.-]+\\.\\w+|@[A-Za-z0-9_]+)"
    );
    private static final Pattern BRAND_PATTERN = Pattern.compile(
        "(?<![A-Za-z0-9_.@/-])(?:Telegram|TELEGRAM|Телеграм|телеграм)(?![A-Za-z0-9_.@/-])"
    );

    private static volatile boolean prefsLoaded = false;
    private static volatile boolean keepDeletedMessages = true;
    private static volatile boolean ghostMode = false;
    private static volatile boolean localPremium = false;
    private static volatile int idDisplayMode = ID_MODE_TELEGRAM_API;
    private static volatile boolean showSecondsInClock = false;
    private static volatile boolean hidePhoneNumber = true;
    private static volatile boolean copyPlusEnabled = true;
    private static volatile boolean quickRepliesEnabled = false;
    private static volatile int quickRepliesMode = QR_MODE_BOTH;
    private static volatile boolean translateButtonEnabled = true;
    private static volatile boolean translateWholeChatEnabled = false;
    private static volatile String translateProvider = TRANSLATE_PROVIDER_GOOGLE;
    private static volatile String translateTargetLang = TRANSLATE_LANG_APP;
    private static volatile Set<String> translateSkipLangs = null;
    private static volatile boolean zalgoFilterEnabled = false;

    private static final Object LOCK = new Object();
    @SuppressWarnings("unchecked")
    private static final LongSparseArray<Set<Integer>>[] DELETED_CACHE = new LongSparseArray[UserConfig.MAX_ACCOUNT_COUNT + 4];
    @SuppressWarnings("unchecked")
    private static final LongSparseArray<HashMap<Integer, String>>[] EMOJI_CACHE = new LongSparseArray[UserConfig.MAX_ACCOUNT_COUNT + 4];
    private static final HashMap<String, String> PENDING_EMOJI = new HashMap<>();
    private static final boolean[] TABLE_READY = new boolean[UserConfig.MAX_ACCOUNT_COUNT + 4];

    private HaikuGramConfig() {
    }

    private static SharedPreferences getPrefs() {
        Context ctx = ApplicationLoader.applicationContext;
        if (ctx == null) {
            return null;
        }
        return ctx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
    }

    private static void ensurePrefsLoaded() {
        if (!prefsLoaded) {
            synchronized (LOCK) {
                if (!prefsLoaded) {
                    SharedPreferences prefs = getPrefs();
                    if (prefs != null) {
                        keepDeletedMessages = prefs.getBoolean(KEY_KEEP_DELETED, true);
                        ghostMode = prefs.getBoolean(KEY_GHOST_MODE, false);
                        localPremium = prefs.getBoolean(KEY_LOCAL_PREMIUM, false);
                        idDisplayMode = prefs.getInt(KEY_ID_DISPLAY_MODE, ID_MODE_TELEGRAM_API);
                        showSecondsInClock = prefs.getBoolean(KEY_SHOW_SECONDS, false);
                        hidePhoneNumber = prefs.getBoolean(KEY_HIDE_PHONE, true);
                        copyPlusEnabled = prefs.getBoolean(KEY_COPY_PLUS, true);
                        quickRepliesEnabled = prefs.getBoolean(KEY_QUICK_REPLIES_ENABLED, false);
                        quickRepliesMode = prefs.getInt(KEY_QUICK_REPLIES_MODE, QR_MODE_BOTH);
                        translateButtonEnabled = prefs.getBoolean(KEY_TRANSLATE_BUTTON, true);
                        translateWholeChatEnabled = prefs.getBoolean(KEY_TRANSLATE_WHOLE_CHAT, false);
                        translateProvider = prefs.getString(KEY_TRANSLATE_PROVIDER, TRANSLATE_PROVIDER_GOOGLE);
                        translateTargetLang = prefs.getString(KEY_TRANSLATE_TARGET_LANG, TRANSLATE_LANG_APP);
                        String rawSkip = prefs.getString(KEY_TRANSLATE_SKIP_LANGS, "ru");
                        translateSkipLangs = parseSkipLangs(rawSkip);
                        zalgoFilterEnabled = prefs.getBoolean(KEY_ZALGO_FILTER, false);
                        prefsLoaded = true;
                    }
                }
            }
        }
    }

    public static String getVersionString() {
        try {
            Context ctx = ApplicationLoader.applicationContext;
            if (ctx != null) {
                PackageInfo info = ctx.getPackageManager().getPackageInfo(ctx.getPackageName(), 0);
                if (info != null && info.versionName != null && !info.versionName.trim().isEmpty()) {
                    return info.versionName.trim();
                }
            }
        } catch (Throwable ignore) {
        }
        try {
            Class<?> bv = Class.forName("org.telegram.messenger.BuildVars");
            Field f = bv.getField("BUILD_VERSION_STRING");
            Object val = f.get(null);
            if (val instanceof String && !((String) val).trim().isEmpty()) {
                return ((String) val).trim();
            }
        } catch (Throwable ignore) {
        }
        return "1.0.0";
    }

    public static String getPackageNameSafe() {
        try {
            Context ctx = ApplicationLoader.applicationContext;
            if (ctx != null) {
                return ctx.getPackageName();
            }
        } catch (Throwable ignore) {
        }
        return "org.haikugram.messenger";
    }

    /**
     * Runtime branding helper: replaces standalone Telegram/Телеграм in localized strings
     * (including server-synced language packs) while preserving URLs, emails, and @mentions.
     */
    public static String brandText(String text) {
        if (text == null || text.isEmpty()) {
            return text;
        }
        if (text.indexOf("Telegram") < 0
                && text.indexOf("TELEGRAM") < 0
                && text.indexOf("Телеграм") < 0
                && text.indexOf("телеграм") < 0) {
            return text;
        }
        try {
            Matcher pm = PRESERVE_PATTERN.matcher(text);
            StringBuilder sb = new StringBuilder(text.length());
            int last = 0;
            while (pm.find()) {
                if (pm.start() > last) {
                    sb.append(BRAND_PATTERN.matcher(text.substring(last, pm.start())).replaceAll(APP_BRAND));
                }
                sb.append(pm.group());
                last = pm.end();
            }
            if (last < text.length()) {
                sb.append(BRAND_PATTERN.matcher(text.substring(last)).replaceAll(APP_BRAND));
            }
            return sb.toString();
        } catch (Throwable ignore) {
            return text;
        }
    }

    private static final Map<View, Boolean> HEADER_BRAND_HOOKED =
        Collections.synchronizedMap(new WeakHashMap<View, Boolean>());
    private static final Map<View, Long> HEADER_BRAND_LAST_MS =
        Collections.synchronizedMap(new WeakHashMap<View, Long>());

    private static String stripInvisibleForBrand(String s) {
        if (s == null || s.isEmpty()) {
            return "";
        }
        StringBuilder sb = new StringBuilder(s.length());
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c == '\u200B' || c == '\u200C' || c == '\u200D' || c == '\uFEFF' || c == '\uFFFC' || c == '\u00A0') {
                continue;
            }
            sb.append(c);
        }
        return sb.toString().trim();
    }

    private static boolean isExactTelegramBrand(CharSequence text) {
        if (text == null || text.length() == 0) {
            return false;
        }
        String trimmed = stripInvisibleForBrand(text.toString());
        return "Telegram".equalsIgnoreCase(trimmed)
                || "Телеграм".equalsIgnoreCase(trimmed)
                || "Telegram Beta".equalsIgnoreCase(trimmed)
                || "Телеграм Бета".equalsIgnoreCase(trimmed);
    }

    public static CharSequence brandCharSequence(CharSequence text) {
        if (text == null || text.length() == 0) {
            return text;
        }
        if (isExactTelegramBrand(text)) {
            return APP_BRAND;
        }
        String s = text.toString();
        String branded = brandText(s);
        return s.equals(branded) ? text : branded;
    }

    public static void ensureHeaderBranded(final View root) {
        if (root == null) {
            return;
        }
        applyHeaderBrandPass(root, false);
        if (!Boolean.TRUE.equals(HEADER_BRAND_HOOKED.get(root))) {
            HEADER_BRAND_HOOKED.put(root, Boolean.TRUE);
            try {
                final WeakReference<View> ref = new WeakReference<>(root);
                root.getViewTreeObserver().addOnGlobalLayoutListener(() -> {
                    View v = ref.get();
                    if (v != null) {
                        applyHeaderBrandPass(v, false);
                    }
                });
                root.getViewTreeObserver().addOnPreDrawListener(() -> {
                    View v = ref.get();
                    if (v != null) {
                        long now = System.currentTimeMillis();
                        Long prev = HEADER_BRAND_LAST_MS.get(v);
                        if (prev == null || now - prev >= 250L) {
                            HEADER_BRAND_LAST_MS.put(v, now);
                            applyHeaderBrandPass(v, false);
                        }
                    }
                    return true;
                });
            } catch (Throwable ignore) {
            }
        }
    }

    /**
     * Also checks non-RecyclerView header containers inside DialogsActivity.fragmentView
     * in case Telegram 13.5+ renders the top "Telegram" label outside ActionBar.
     * Replaces ONLY exact "Telegram"/"Телеграм" matches so chat previews are never altered.
     */
    public static void ensureFragmentTopHeaderBranded(final View fragmentView) {
        if (fragmentView == null) {
            return;
        }
        applyHeaderBrandPass(fragmentView, true);
        if (!Boolean.TRUE.equals(HEADER_BRAND_HOOKED.get(fragmentView))) {
            HEADER_BRAND_HOOKED.put(fragmentView, Boolean.TRUE);
            try {
                final WeakReference<View> ref = new WeakReference<>(fragmentView);
                fragmentView.getViewTreeObserver().addOnGlobalLayoutListener(() -> {
                    View v = ref.get();
                    if (v != null) {
                        applyHeaderBrandPass(v, true);
                    }
                });
            } catch (Throwable ignore) {
            }
        }
    }

    private static void applyHeaderBrandPass(View root, boolean exactOnlySkipRecycler) {
        if (root == null) {
            return;
        }
        if (exactOnlySkipRecycler && isRecyclerLike(root)) {
            return;
        }
        if (root instanceof TextView) {
            TextView tv = (TextView) root;
            CharSequence cur = tv.getText();
            if (cur != null) {
                CharSequence next = exactOnlySkipRecycler
                    ? (isExactTelegramBrand(cur) ? APP_BRAND : cur)
                    : brandCharSequence(cur);
                if (next != cur && !TextUtils.equals(cur, next)) {
                    tv.setText(next);
                }
            }
            return;
        }
        String cn = root.getClass().getSimpleName();
        boolean isTextLike = cn.contains("SimpleTextView")
                || cn.contains("AnimatedTextView")
                || cn.contains("TitleView")
                || (!exactOnlySkipRecycler && (cn.contains("Title") || cn.contains("Text")));
        if (isTextLike) {
            try {
                Method gt = root.getClass().getMethod("getText");
                Object curObj = gt.invoke(root);
                if (curObj instanceof CharSequence) {
                    CharSequence cur = (CharSequence) curObj;
                    CharSequence next = exactOnlySkipRecycler
                        ? (isExactTelegramBrand(cur) ? APP_BRAND : cur)
                        : brandCharSequence(cur);
                    if (next != cur && !TextUtils.equals(cur, next)) {
                        try {
                            Method st = root.getClass().getMethod("setText", CharSequence.class);
                            st.invoke(root, next);
                        } catch (Throwable ignore) {
                            Method st2 = root.getClass().getMethod("setText", CharSequence.class, boolean.class);
                            st2.invoke(root, next, Boolean.FALSE);
                        }
                    }
                }
            } catch (Throwable ignore) {
            }
        }
        if (root instanceof ViewGroup) {
            ViewGroup vg = (ViewGroup) root;
            for (int i = 0; i < vg.getChildCount(); i++) {
                applyHeaderBrandPass(vg.getChildAt(i), exactOnlySkipRecycler);
            }
        }
    }

    public static int getActiveFeatureCount() {
        int count = 0;
        if (isKeepDeletedEnabled()) count++;
        if (isGhostModeEnabled()) count++;
        if (isLocalPremiumEnabled()) count++;
        return count;
    }

    // ---- Anti-delete toggle ----
    public static boolean isKeepDeletedEnabled() {
        ensurePrefsLoaded();
        return keepDeletedMessages;
    }

    public static void setKeepDeletedEnabled(boolean enabled) {
        synchronized (LOCK) {
            keepDeletedMessages = enabled;
            prefsLoaded = true;
            SharedPreferences prefs = getPrefs();
            if (prefs != null) {
                prefs.edit().putBoolean(KEY_KEEP_DELETED, enabled).apply();
            }
        }
    }

    public static boolean toggleKeepDeleted() {
        boolean next = !isKeepDeletedEnabled();
        setKeepDeletedEnabled(next);
        return next;
    }

    // ---- Ghost Mode toggle ----
    public static boolean isGhostModeEnabled() {
        ensurePrefsLoaded();
        return ghostMode;
    }

    public static void setGhostModeEnabled(boolean enabled) {
        synchronized (LOCK) {
            ghostMode = enabled;
            prefsLoaded = true;
            SharedPreferences prefs = getPrefs();
            if (prefs != null) {
                prefs.edit().putBoolean(KEY_GHOST_MODE, enabled).apply();
            }
        }
        if (enabled) {
            forceOfflineAllAccounts();
        }
    }

    public static void forceOfflineAllAccounts() {
        try {
            Class<?> statusClass = Class.forName("org.telegram.tgnet.TLRPC$TL_account_updateStatus");
            Field offlineField = statusClass.getField("offline");
            Method sendMethod = null;
            for (Method m : ConnectionsManager.class.getMethods()) {
                if (!"sendRequest".equals(m.getName())) {
                    continue;
                }
                Class<?>[] p = m.getParameterTypes();
                if (p.length == 2 && p[0].isAssignableFrom(statusClass) && p[1].isInterface()) {
                    sendMethod = m;
                    if (p[1].getName().contains("RequestDelegate")) {
                        break;
                    }
                }
            }
            if (sendMethod == null) {
                FileLog.e("HaikuGram: no compatible ConnectionsManager.sendRequest(req, cb) found");
                return;
            }
            Class<?> cbType = sendMethod.getParameterTypes()[1];
            Object noOpCallback = java.lang.reflect.Proxy.newProxyInstance(
                cbType.getClassLoader(),
                new Class<?>[]{cbType},
                (proxy, method, args) -> {
                    String mn = method.getName();
                    if ("hashCode".equals(mn)) {
                        return System.identityHashCode(proxy);
                    }
                    if ("equals".equals(mn)) {
                        return args != null && args.length == 1 && proxy == args[0];
                    }
                    if ("toString".equals(mn)) {
                        return "HaikuNoOpCallback";
                    }
                    return null;
                }
            );
            int max = UserConfig.MAX_ACCOUNT_COUNT;
            for (int acc = 0; acc < max; acc++) {
                if (UserConfig.getInstance(acc).isClientActivated()) {
                    Object req = statusClass.getDeclaredConstructor().newInstance();
                    offlineField.setBoolean(req, true);
                    sendMethod.invoke(ConnectionsManager.getInstance(acc), req, noOpCallback);
                }
            }
        } catch (Throwable e) {
            FileLog.e(e);
        }
    }

    /**
     * Returns true if the request should be dropped silently in Ghost Mode.
     * Mutates TL_account_updateStatus to offline=true instead of dropping it.
     * Uses class simple-name matching to avoid compile-time coupling to upstream TLRPC subclasses.
     */
    public static boolean shouldDropGhostRequest(TLObject object) {
        if (!isGhostModeEnabled() || object == null) {
            return false;
        }
        String name = object.getClass().getSimpleName();
        if ("TL_account_updateStatus".equals(name)) {
            try {
                Field offlineField = object.getClass().getField("offline");
                offlineField.setBoolean(object, true);
            } catch (Throwable ignore) {
            }
            return false;
        }
        return "TL_messages_setTyping".equals(name)
                || "TL_messages_readHistory".equals(name)
                || "TL_channels_readHistory".equals(name)
                || "TL_messages_readMessageContents".equals(name)
                || "TL_messages_readEncryptedHistory".equals(name)
                || "TL_messages_readDiscussion".equals(name);
    }

    public static boolean shouldSendBoolTrueOnDrop(TLObject object) {
        if (object == null) {
            return false;
        }
        String name = object.getClass().getSimpleName();
        return "TL_messages_setTyping".equals(name)
                || "TL_channels_readHistory".equals(name)
                || "TL_messages_readHistory".equals(name);
    }

    private static volatile boolean boolTrueResolved;
    private static volatile Class<?> boolTrueClass;

    public static TLObject createBoolTrue() {
        try {
            Class<?> cls = boolTrueClass;
            if (!boolTrueResolved) {
                synchronized (LOCK) {
                    if (!boolTrueResolved) {
                        String[] candidates = new String[]{
                            "org.telegram.tgnet.TLRPC$TL_boolTrue",
                            "org.telegram.tgnet.tl.TL_boolTrue",
                            "org.telegram.tgnet.TL_boolTrue",
                            "org.telegram.tgnet.TLRPC$boolTrue"
                        };
                        for (String name : candidates) {
                            try {
                                Class<?> c = Class.forName(name);
                                if (TLObject.class.isAssignableFrom(c)) {
                                    boolTrueClass = c;
                                    break;
                                }
                            } catch (Throwable ignore) {
                            }
                        }
                        boolTrueResolved = true;
                    }
                    cls = boolTrueClass;
                }
            }
            if (cls != null) {
                Object inst = cls.getDeclaredConstructor().newInstance();
                if (inst instanceof TLObject) {
                    return (TLObject) inst;
                }
            }
        } catch (Throwable ignore) {
        }
        return null;
    }

    // ---- Local Premium toggle (custom emojis visible to sender) ----
    public static boolean isLocalPremiumEnabled() {
        ensurePrefsLoaded();
        return localPremium;
    }

    public static void setLocalPremiumEnabled(boolean enabled) {
        synchronized (LOCK) {
            localPremium = enabled;
            prefsLoaded = true;
            SharedPreferences prefs = getPrefs();
            if (prefs != null) {
                prefs.edit().putBoolean(KEY_LOCAL_PREMIUM, enabled).apply();
            }
        }
    }

    // ---- ID Display Mode (Hide / Telegram API / Bot API) ----
    public static int getIdDisplayMode() {
        ensurePrefsLoaded();
        int m = idDisplayMode;
        if (m < ID_MODE_HIDE || m > ID_MODE_BOT_API) {
            return ID_MODE_TELEGRAM_API;
        }
        return m;
    }

    public static void setIdDisplayMode(int mode) {
        int safeMode = (mode < ID_MODE_HIDE || mode > ID_MODE_BOT_API) ? ID_MODE_TELEGRAM_API : mode;
        synchronized (LOCK) {
            idDisplayMode = safeMode;
            prefsLoaded = true;
            SharedPreferences prefs = getPrefs();
            if (prefs != null) {
                prefs.edit().putInt(KEY_ID_DISPLAY_MODE, safeMode).apply();
            }
        }
    }

    public static String getIdDisplayModeLabel() {
        int mode = getIdDisplayMode();
        if (mode == ID_MODE_HIDE) return "Скрыть";
        if (mode == ID_MODE_BOT_API) return "Bot API";
        return "Telegram API";
    }

    public static String getProfileIdLabel() {
        return getIdDisplayMode() == ID_MODE_BOT_API ? "Bot API ID" : "ID";
    }

    /**
     * Format entity ID according to Telegram API or Bot API rules:
     * - User / bot: positive raw id
     * - Basic group (isChat && !isChannelOrMegagroup): -id in Bot API
     * - Supergroup / channel (isChannelOrMegagroup): -100<id> in Bot API
     */
    public static String formatEntityId(long rawId, boolean isChat, boolean isChannelOrMegagroup) {
        long absId = Math.abs(rawId);
        if (absId == 0L) {
            return "";
        }
        if (getIdDisplayMode() == ID_MODE_BOT_API && isChat) {
            if (isChannelOrMegagroup) {
                return "-100" + absId;
            }
            return "-" + absId;
        }
        return String.valueOf(absId);
    }

    public static String formatProfileId(long userId, long chatId, Object chatObj) {
        if (userId != 0L) {
            return formatEntityId(userId, false, false);
        }
        if (chatId != 0L) {
            boolean isChannel = isChannelOrMegagroupObject(chatObj);
            return formatEntityId(chatId, true, isChannel);
        }
        return "";
    }

    private static boolean isChannelOrMegagroupObject(Object chatObj) {
        if (chatObj == null) {
            return false;
        }
        try {
            String simple = chatObj.getClass().getSimpleName();
            if (simple.toLowerCase(java.util.Locale.US).contains("channel")) {
                return true;
            }
            try {
                Field bf = chatObj.getClass().getField("broadcast");
                if (bf.getBoolean(chatObj)) return true;
            } catch (Throwable ignore) {
            }
            try {
                Field mf = chatObj.getClass().getField("megagroup");
                if (mf.getBoolean(chatObj)) return true;
            } catch (Throwable ignore) {
            }
        } catch (Throwable ignore) {
        }
        return false;
    }

    public static void copyProfileId(Context context, long userId, long chatId, Object chatObj) {
        String formatted = formatProfileId(userId, chatId, chatObj);
        if (formatted.isEmpty() || context == null) {
            return;
        }
        try {
            android.content.ClipboardManager cm = (android.content.ClipboardManager) context.getSystemService(Context.CLIPBOARD_SERVICE);
            if (cm != null) {
                cm.setPrimaryClip(android.content.ClipData.newPlainText("ID", formatted));
            }
            android.widget.Toast.makeText(context, "ID скопирован: " + formatted, android.widget.Toast.LENGTH_SHORT).show();
        } catch (Throwable ignore) {
        }
    }

    /**
     * Safely binds an ID row onto TextDetailCell, TextDetailSettingsCell, or any cell exposing setTextAndValue.
     */
    public static boolean bindTextDetailCellSafe(Object itemView, String value, String label, boolean divider) {
        if (itemView == null) {
            return false;
        }
        String safeVal = value != null ? value : "";
        String safeLbl = label != null ? label : "ID";
        try {
            java.lang.reflect.Method m = itemView.getClass().getMethod("setTextAndValue", CharSequence.class, CharSequence.class, boolean.class);
            m.invoke(itemView, safeVal, safeLbl, Boolean.valueOf(divider));
            return true;
        } catch (Throwable ignore) {
        }
        try {
            java.lang.reflect.Method m = itemView.getClass().getMethod("setTextAndValue", String.class, String.class, boolean.class);
            m.invoke(itemView, safeVal, safeLbl, Boolean.valueOf(divider));
            return true;
        } catch (Throwable ignore) {
        }
        try {
            java.lang.reflect.Method m = itemView.getClass().getMethod("setTextAndValue", CharSequence.class, CharSequence.class);
            m.invoke(itemView, safeVal, safeLbl);
            return true;
        } catch (Throwable ignore) {
        }
        return false;
    }

    // ---- ProfileActivity ID runtime Info-card injector (NO floating pill; runs ONLY if native haikuIdRow did not bind) ----
    private static final String HAIKU_INLINE_ID_TAG = "haiku_inline_id_row";
    private static final Map<Object, Boolean> PROFILE_ID_BOUND =
        Collections.synchronizedMap(new WeakHashMap<Object, Boolean>());
    private static final Map<Object, WeakReference<View>> PROFILE_ID_NATIVE_VIEWS =
        Collections.synchronizedMap(new WeakHashMap<Object, WeakReference<View>>());
    private static final Map<View, View> PROFILE_ID_INLINE_ROWS =
        Collections.synchronizedMap(new WeakHashMap<View, View>());
    private static final Map<View, Boolean> PROFILE_ID_LAYOUT_HOOKED =
        Collections.synchronizedMap(new WeakHashMap<View, Boolean>());

    public static void markProfileIdRowBound(Object profileActivity) {
        markProfileIdRowBound(profileActivity, null);
    }

    public static void markProfileIdRowBound(Object profileActivity, View nativeItemView) {
        if (profileActivity == null) {
            return;
        }
        PROFILE_ID_BOUND.put(profileActivity, Boolean.TRUE);
        if (nativeItemView != null) {
            PROFILE_ID_NATIVE_VIEWS.put(profileActivity, new WeakReference<>(nativeItemView));
        }
        if (isProfileIdNativeViewVisible(profileActivity)) {
            try {
                Field ff = findFieldInHierarchy(profileActivity.getClass(), "fragmentView");
                if (ff != null) {
                    Object fv = ff.get(profileActivity);
                    if (fv instanceof View) {
                        removeInlineProfileIdRow((View) fv);
                    }
                }
            } catch (Throwable ignore) {
            }
        }
    }

    private static boolean isProfileIdNativeViewVisible(Object profileActivity) {
        if (profileActivity == null) {
            return false;
        }
        WeakReference<View> ref = PROFILE_ID_NATIVE_VIEWS.get(profileActivity);
        if (ref == null) {
            // Bound via UniversalAdapter or legacy 1-arg call: trust it
            return Boolean.TRUE.equals(PROFILE_ID_BOUND.get(profileActivity));
        }
        View v = ref.get();
        if (v == null || v.getParent() == null) {
            return false;
        }
        return v.getVisibility() == View.VISIBLE && v.getAlpha() > 0.05f && v.getHeight() > 0;
    }

    private static void removeInlineProfileIdRow(View fragmentView) {
        if (fragmentView == null) {
            return;
        }
        View existing = PROFILE_ID_INLINE_ROWS.remove(fragmentView);
        if (existing != null && existing.getParent() instanceof ViewGroup) {
            ((ViewGroup) existing.getParent()).removeView(existing);
        }
    }

    private static Field findFieldInHierarchy(Class<?> start, String name) {
        Class<?> cls = start;
        while (cls != null && cls != Object.class) {
            try {
                Field f = cls.getDeclaredField(name);
                f.setAccessible(true);
                return f;
            } catch (Throwable ignore) {
            }
            cls = cls.getSuperclass();
        }
        return null;
    }

    private static long readLongField(Object target, String... names) {
        if (target == null) {
            return 0L;
        }
        for (String name : names) {
            try {
                Field f = findFieldInHierarchy(target.getClass(), name);
                if (f != null) {
                    Object v = f.get(target);
                    if (v instanceof Number) {
                        long val = ((Number) v).longValue();
                        if (val != 0L) {
                            return val;
                        }
                    }
                }
            } catch (Throwable ignore) {
            }
        }
        return 0L;
    }

    private static Object readObjectField(Object target, String... names) {
        if (target == null) {
            return null;
        }
        for (String name : names) {
            try {
                Field f = findFieldInHierarchy(target.getClass(), name);
                if (f != null) {
                    Object v = f.get(target);
                    if (v != null) {
                        return v;
                    }
                }
            } catch (Throwable ignore) {
            }
        }
        return null;
    }

    private static long[] resolveProfileEntityIds(Object profileActivity, Object[] chatOut) {
        long uid = readLongField(profileActivity, "userId", "currentUserId");
        long cid = readLongField(profileActivity, "chatId", "currentChatId");
        Object chatObj = readObjectField(profileActivity, "currentChat");
        if (uid == 0L) {
            Object userObj = readObjectField(profileActivity, "currentUser");
            if (userObj != null) {
                uid = readLongField(userObj, "id");
            }
        }
        if (cid == 0L && chatObj != null) {
            cid = readLongField(chatObj, "id");
        }
        if (uid == 0L && cid == 0L) {
            long did = readLongField(profileActivity, "dialogId", "dialog_id");
            if (did > 0L) {
                uid = did;
            } else if (did < 0L) {
                cid = -did;
            }
        }
        if (uid == 0L && cid == 0L && profileActivity != null) {
            try {
                Method gm = profileActivity.getClass().getMethod("getArguments");
                Object argsObj = gm.invoke(profileActivity);
                if (argsObj instanceof android.os.Bundle) {
                    android.os.Bundle b = (android.os.Bundle) argsObj;
                    uid = b.getLong("user_id", 0L);
                    cid = b.getLong("chat_id", 0L);
                    if (uid == 0L && cid == 0L) {
                        long did = b.getLong("dialog_id", 0L);
                        if (did > 0L) {
                            uid = did;
                        } else if (did < 0L) {
                            cid = -did;
                        }
                    }
                }
            } catch (Throwable ignore) {
            }
        }
        if (chatObj == null && cid != 0L && profileActivity != null) {
            try {
                Method gmc = profileActivity.getClass().getMethod("getMessagesController");
                Object mc = gmc.invoke(profileActivity);
                if (mc != null) {
                    Method gc = mc.getClass().getMethod("getChat", Long.class);
                    chatObj = gc.invoke(mc, Long.valueOf(cid));
                }
            } catch (Throwable ignore) {
            }
        }
        if (chatOut != null && chatOut.length > 0) {
            chatOut[0] = chatObj;
        }
        return new long[]{uid, cid};
    }

    public static void attachProfileIdFallback(final View fragmentView, final Object profileActivity) {
        if (fragmentView == null || profileActivity == null) {
            return;
        }
        if (!Boolean.TRUE.equals(PROFILE_ID_LAYOUT_HOOKED.get(fragmentView))) {
            PROFILE_ID_LAYOUT_HOOKED.put(fragmentView, Boolean.TRUE);
            try {
                final WeakReference<View> fvRef = new WeakReference<>(fragmentView);
                final WeakReference<Object> paRef = new WeakReference<>(profileActivity);
                fragmentView.getViewTreeObserver().addOnGlobalLayoutListener(() -> {
                    View fv = fvRef.get();
                    Object pa = paRef.get();
                    if (fv != null && pa != null) {
                        refreshProfileIdFallback(fv, pa);
                    }
                });
            } catch (Throwable ignore) {
            }
        }
        refreshProfileIdFallback(fragmentView, profileActivity);
        try {
            fragmentView.postDelayed(() -> refreshProfileIdFallback(fragmentView, profileActivity), 150L);
            fragmentView.postDelayed(() -> refreshProfileIdFallback(fragmentView, profileActivity), 450L);
            fragmentView.postDelayed(() -> refreshProfileIdFallback(fragmentView, profileActivity), 900L);
        } catch (Throwable ignore) {
        }
    }

    private static String extractHeaderTextLower(View v) {
        if (v == null) {
            return null;
        }
        CharSequence cs = null;
        if (v instanceof TextView) {
            cs = ((TextView) v).getText();
        } else {
            String cn = v.getClass().getSimpleName();
            if (cn.contains("SimpleTextView") || cn.contains("HeaderCell") || cn.contains("AnimatedTextView")) {
                try {
                    Method m = v.getClass().getMethod("getText");
                    Object r = m.invoke(v);
                    if (r instanceof CharSequence) {
                        cs = (CharSequence) r;
                    }
                } catch (Throwable ignore) {
                }
                if (cs == null) {
                    try {
                        Method m2 = v.getClass().getMethod("getTextView");
                        Object tv = m2.invoke(v);
                        if (tv instanceof TextView) {
                            cs = ((TextView) tv).getText();
                        } else if (tv != null) {
                            Method gt = tv.getClass().getMethod("getText");
                            Object r2 = gt.invoke(tv);
                            if (r2 instanceof CharSequence) {
                                cs = (CharSequence) r2;
                            }
                        }
                    } catch (Throwable ignore) {
                    }
                }
            }
        }
        if (cs == null) {
            return null;
        }
        return cs.toString().trim().toLowerCase(Locale.ROOT);
    }

    private static boolean isInfoHeaderLabel(String lower) {
        return "информация".equals(lower) || "info".equals(lower) || "данные".equals(lower) || "information".equals(lower);
    }

    private static View findInfoAnchorInTree(View root) {
        if (root == null) {
            return null;
        }
        String lower = extractHeaderTextLower(root);
        if (lower != null && isInfoHeaderLabel(lower)) {
            return root;
        }
        if (root instanceof ViewGroup) {
            ViewGroup vg = (ViewGroup) root;
            for (int i = 0; i < vg.getChildCount(); i++) {
                View found = findInfoAnchorInTree(vg.getChildAt(i));
                if (found != null) {
                    return found;
                }
            }
        }
        return null;
    }

    private static boolean isRecyclerLike(View v) {
        if (v == null) {
            return false;
        }
        Class<?> c = v.getClass();
        while (c != null && c != Object.class) {
            String n = c.getName();
            if (n.contains("RecyclerView") || n.contains("RecyclerListView")) {
                return true;
            }
            c = c.getSuperclass();
        }
        return false;
    }

    private static int resolveThemeColorSafe(String keyName, int fallback) {
        try {
            Class<?> themeCls = Class.forName("org.telegram.ui.ActionBar.Theme");
            Field keyField = themeCls.getField(keyName);
            int key = keyField.getInt(null);
            Method getColor = themeCls.getMethod("getColor", int.class);
            return (Integer) getColor.invoke(null, key);
        } catch (Throwable ignore) {
        }
        return fallback;
    }

    private static LinearLayout buildInlineProfileIdRow(Context ctx, String value, String label, View.OnClickListener onClick) {
        int primaryColor = resolveThemeColorSafe("key_windowBackgroundWhiteBlackText", 0xFFFFFFFF);
        int secondaryColor = resolveThemeColorSafe("key_windowBackgroundWhiteGrayText2", 0xFF8E97A0);
        int dividerColor = resolveThemeColorSafe("key_divider", 0x1FFFFFFF);

        LinearLayout row = new LinearLayout(ctx);
        row.setTag(HAIKU_INLINE_ID_TAG);
        row.setOrientation(LinearLayout.VERTICAL);
        row.setClickable(true);
        row.setFocusable(true);
        row.setMinimumHeight(qrDp(ctx, 60));
        row.setContentDescription("Скопировать ID");
        try {
            TypedValue tv = new TypedValue();
            if (ctx.getTheme().resolveAttribute(android.R.attr.selectableItemBackground, tv, true)) {
                row.setBackgroundResource(tv.resourceId);
            }
        } catch (Throwable ignore) {
        }

        LinearLayout inner = new LinearLayout(ctx);
        inner.setOrientation(LinearLayout.VERTICAL);
        inner.setGravity(Gravity.CENTER_VERTICAL);
        inner.setPadding(qrDp(ctx, 21), qrDp(ctx, 10), qrDp(ctx, 21), qrDp(ctx, 10));

        TextView valTv = new TextView(ctx);
        valTv.setTag("haiku_id_val");
        valTv.setText(value);
        valTv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 16f);
        valTv.setTextColor(primaryColor);
        valTv.setSingleLine(true);
        valTv.setEllipsize(TextUtils.TruncateAt.END);
        inner.addView(valTv, new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        TextView lblTv = new TextView(ctx);
        lblTv.setTag("haiku_id_lbl");
        lblTv.setText(label);
        lblTv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13f);
        lblTv.setTextColor(secondaryColor);
        lblTv.setSingleLine(true);
        LinearLayout.LayoutParams llp = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        llp.topMargin = qrDp(ctx, 2);
        inner.addView(lblTv, llp);

        row.addView(inner, new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        View divider = new View(ctx);
        divider.setBackgroundColor(dividerColor);
        LinearLayout.LayoutParams dlp = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, Math.max(1, qrDp(ctx, 0.5f))
        );
        dlp.leftMargin = qrDp(ctx, 21);
        row.addView(divider, dlp);

        row.setOnClickListener(onClick);
        return row;
    }

    public static void refreshProfileIdFallback(View fragmentView, final Object profileActivity) {
        if (fragmentView == null || profileActivity == null) {
            return;
        }
        if (getIdDisplayMode() == ID_MODE_HIDE || isProfileIdNativeViewVisible(profileActivity)) {
            removeInlineProfileIdRow(fragmentView);
            return;
        }
        final Object[] chatHolder = new Object[1];
        final long[] ids = resolveProfileEntityIds(profileActivity, chatHolder);
        String formatted = formatProfileId(ids[0], ids[1], chatHolder[0]);
        if (formatted == null || formatted.isEmpty()) {
            removeInlineProfileIdRow(fragmentView);
            return;
        }
        String lbl = getProfileIdLabel();
        View.OnClickListener clickListener = v -> copyProfileId(v.getContext(), ids[0], ids[1], chatHolder[0]);

        View existing = PROFILE_ID_INLINE_ROWS.get(fragmentView);
        if (existing != null && existing.getParent() instanceof ViewGroup) {
            TextView valTv = existing.findViewWithTag("haiku_id_val");
            TextView lblTv = existing.findViewWithTag("haiku_id_lbl");
            if (valTv != null) valTv.setText(formatted);
            if (lblTv != null) lblTv.setText(lbl);
            if (valTv == null && lblTv == null && existing instanceof TextView) {
                ((TextView) existing).setText(lbl + ": " + formatted);
            }
            existing.setOnClickListener(clickListener);
            existing.setVisibility(View.VISIBLE);
            return;
        }

        View infoAnchor = findInfoAnchorInTree(fragmentView);
        if (infoAnchor == null) {
            return;
        }

        // Strategy 1: vertical LinearLayout card enclosing the "Информация" header -> full native two-line row
        View childUnderCard = infoAnchor;
        LinearLayout targetCard = null;
        ViewGroup headerCellItem = null;
        while (childUnderCard.getParent() instanceof ViewGroup) {
            ViewGroup parent = (ViewGroup) childUnderCard.getParent();
            if (isRecyclerLike(parent)) {
                if (childUnderCard instanceof ViewGroup) {
                    headerCellItem = (ViewGroup) childUnderCard;
                }
                break;
            }
            if (parent == fragmentView) {
                break;
            }
            if (parent instanceof LinearLayout && ((LinearLayout) parent).getOrientation() == LinearLayout.VERTICAL) {
                targetCard = (LinearLayout) parent;
                break;
            }
            childUnderCard = parent;
        }
        if (targetCard != null) {
            if (targetCard.findViewWithTag(HAIKU_INLINE_ID_TAG) != null) {
                View found = targetCard.findViewWithTag(HAIKU_INLINE_ID_TAG);
                PROFILE_ID_INLINE_ROWS.put(fragmentView, found);
                return;
            }
            int idx = targetCard.indexOfChild(childUnderCard);
            int insertAt = idx >= 0 ? Math.min(idx + 1, targetCard.getChildCount()) : targetCard.getChildCount();
            LinearLayout idRow = buildInlineProfileIdRow(targetCard.getContext(), formatted, lbl, clickListener);
            targetCard.addView(idRow, insertAt, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ));
            PROFILE_ID_INLINE_ROWS.put(fragmentView, idRow);
            return;
        }

        // Strategy 2: flat RecyclerView (HeaderCell is a direct child) -> right-aligned copyable chip inside the "Информация" header itself
        if (headerCellItem instanceof FrameLayout) {
            FrameLayout hc = (FrameLayout) headerCellItem;
            View dup = hc.findViewWithTag(HAIKU_INLINE_ID_TAG);
            if (dup != null) {
                PROFILE_ID_INLINE_ROWS.put(fragmentView, dup);
                return;
            }
            Context hctx = hc.getContext();
            int accent = resolveThemeColorSafe("key_windowBackgroundWhiteBlueHeader", 0xFF3E9AF5);
            TextView chip = new TextView(hctx);
            chip.setTag(HAIKU_INLINE_ID_TAG);
            chip.setText(lbl + ": " + formatted);
            chip.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.5f);
            chip.setTypeface(Typeface.DEFAULT_BOLD);
            chip.setTextColor(accent);
            chip.setSingleLine(true);
            chip.setEllipsize(TextUtils.TruncateAt.END);
            chip.setGravity(Gravity.CENTER_VERTICAL);
            chip.setPadding(qrDp(hctx, 10), qrDp(hctx, 4), qrDp(hctx, 10), qrDp(hctx, 4));
            GradientDrawable cbg = new GradientDrawable();
            cbg.setColor(0x223E9AF5);
            cbg.setCornerRadius(qrDp(hctx, 10));
            chip.setBackground(cbg);
            chip.setClickable(true);
            chip.setFocusable(true);
            chip.setContentDescription("Скопировать ID");
            chip.setOnClickListener(clickListener);
            FrameLayout.LayoutParams clp = new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.END | Gravity.CENTER_VERTICAL
            );
            clp.rightMargin = qrDp(hctx, 16);
            hc.addView(chip, clp);
            PROFILE_ID_INLINE_ROWS.put(fragmentView, chip);
        }
    }

    // ---- Quick Replies (Быстрые ответы) ----
    public static final class QuickReply {
        public String title;
        public String text;

        public QuickReply(String title, String text) {
            this.title = title != null ? title.trim() : "";
            this.text = text != null ? text.trim() : "";
        }
    }

    public static boolean isQuickRepliesEnabled() {
        ensurePrefsLoaded();
        return quickRepliesEnabled;
    }

    public static void setQuickRepliesEnabled(boolean enabled) {
        synchronized (LOCK) {
            quickRepliesEnabled = enabled;
            prefsLoaded = true;
            SharedPreferences prefs = getPrefs();
            if (prefs != null) {
                prefs.edit().putBoolean(KEY_QUICK_REPLIES_ENABLED, enabled).apply();
            }
        }
    }

    public static ArrayList<QuickReply> getQuickReplies() {
        ArrayList<QuickReply> out = new ArrayList<>();
        SharedPreferences prefs = getPrefs();
        if (prefs == null) {
            return out;
        }
        String raw = prefs.getString(KEY_QUICK_REPLIES_LIST, "");
        if (raw == null || raw.isEmpty()) {
            return out;
        }
        try {
            JSONArray arr = new JSONArray(raw);
            for (int i = 0; i < arr.length(); i++) {
                JSONObject obj = arr.getJSONObject(i);
                if (obj == null) continue;
                String t = obj.optString("t", "");
                String m = obj.optString("m", "");
                if (!m.trim().isEmpty()) {
                    out.add(new QuickReply(t, m));
                }
            }
        } catch (Throwable ignore) {
        }
        return out;
    }

    public static void saveQuickReplies(List<QuickReply> items) {
        SharedPreferences prefs = getPrefs();
        if (prefs == null) {
            return;
        }
        JSONArray arr = new JSONArray();
        if (items != null) {
            for (int i = 0; i < items.size(); i++) {
                QuickReply qr = items.get(i);
                if (qr == null || qr.text == null || qr.text.trim().isEmpty()) {
                    continue;
                }
                try {
                    JSONObject obj = new JSONObject();
                    obj.put("t", qr.title != null ? qr.title.trim() : "");
                    obj.put("m", qr.text.trim());
                    arr.put(obj);
                } catch (Throwable ignore) {
                }
            }
        }
        prefs.edit().putString(KEY_QUICK_REPLIES_LIST, arr.toString()).apply();
    }

    public static void addQuickReply(String title, String text) {
        if (text == null || text.trim().isEmpty()) {
            return;
        }
        ArrayList<QuickReply> list = getQuickReplies();
        list.add(new QuickReply(title, text));
        saveQuickReplies(list);
    }

    public static void updateQuickReply(int index, String title, String text) {
        if (text == null || text.trim().isEmpty()) {
            return;
        }
        ArrayList<QuickReply> list = getQuickReplies();
        if (index >= 0 && index < list.size()) {
            list.set(index, new QuickReply(title, text));
            saveQuickReplies(list);
        }
    }

    public static void removeQuickReply(int index) {
        ArrayList<QuickReply> list = getQuickReplies();
        if (index >= 0 && index < list.size()) {
            list.remove(index);
            saveQuickReplies(list);
        }
    }

    public static int getQuickRepliesMode() {
        ensurePrefsLoaded();
        int m = quickRepliesMode;
        if (m != QR_MODE_BUTTON && m != QR_MODE_SLASH && m != QR_MODE_BOTH) {
            return QR_MODE_BOTH;
        }
        return m;
    }

    public static void setQuickRepliesMode(int mode) {
        int safe = (mode == QR_MODE_BUTTON || mode == QR_MODE_SLASH || mode == QR_MODE_BOTH) ? mode : QR_MODE_BOTH;
        synchronized (LOCK) {
            quickRepliesMode = safe;
            prefsLoaded = true;
            SharedPreferences prefs = getPrefs();
            if (prefs != null) {
                prefs.edit().putInt(KEY_QUICK_REPLIES_MODE, safe).apply();
            }
        }
    }

    public static String getQuickRepliesModeLabel() {
        int m = getQuickRepliesMode();
        if (m == QR_MODE_BUTTON) {
            return "Кнопка";
        } else if (m == QR_MODE_SLASH) {
            return "По /";
        }
        return "Оба способа";
    }

    public static boolean isQuickRepliesButtonActive() {
        if (!isQuickRepliesEnabled()) {
            return false;
        }
        int m = getQuickRepliesMode();
        return m == QR_MODE_BUTTON || m == QR_MODE_BOTH;
    }

    public static boolean isQuickRepliesSlashActive() {
        if (!isQuickRepliesEnabled()) {
            return false;
        }
        int m = getQuickRepliesMode();
        return m == QR_MODE_SLASH || m == QR_MODE_BOTH;
    }

    /**
     * Extract slash-trigger query from chat input ("/" or "//" prefix, single line, max 40 chars).
     * Returns null when the input should not show quick-reply suggestions.
     */
    public static String extractSlashQuery(CharSequence raw) {
        if (raw == null) {
            return null;
        }
        String s = raw.toString();
        if (s.isEmpty() || s.charAt(0) != '/' || s.length() > 40) {
            return null;
        }
        if (s.indexOf('\n') >= 0 || s.indexOf('\r') >= 0) {
            return null;
        }
        int start = 1;
        if (s.length() >= 2 && s.charAt(1) == '/') {
            start = 2;
        }
        return s.substring(start).trim();
    }

    public static ArrayList<QuickReply> filterQuickReplies(String query) {
        ArrayList<QuickReply> all = getQuickReplies();
        if (query == null || query.trim().isEmpty()) {
            return all;
        }
        String q = query.trim().toLowerCase(Locale.ROOT);
        ArrayList<QuickReply> out = new ArrayList<>();
        for (int i = 0; i < all.size(); i++) {
            QuickReply qr = all.get(i);
            String t = qr.title != null ? qr.title.toLowerCase(Locale.ROOT) : "";
            String m = qr.text != null ? qr.text.toLowerCase(Locale.ROOT) : "";
            if (t.contains(q) || m.contains(q)) {
                out.add(qr);
            }
        }
        return out;
    }

    // ---- ChatActivity Quick Replies (inline lightning button + native MentionsAdapter sections) ----
    public static final int HAIKU_QR_HEADER_VT = 99201;
    public static final int HAIKU_QR_ITEM_VT = 99202;
    public static final String HAIKU_QR_HEADER_TEXT = "БЫСТРЫЕ ОТВЕТЫ HAIKU";
    public static final String HAIKU_BOT_HEADER_TEXT = "СЛЭШ-КОМАНДЫ БОТОВ";
    // Flipped to true by apply_haikugram_patch.py when MentionsAdapter.java is patched natively
    public static boolean NATIVE_MENTIONS_PATCHED = false;

    private static final Map<View, QuickReplyOverlayState> QR_OVERLAYS =
        Collections.synchronizedMap(new WeakHashMap<View, QuickReplyOverlayState>());
    private static final Map<EditText, Boolean> QR_WATCHERS =
        Collections.synchronizedMap(new WeakHashMap<EditText, Boolean>());
    private static final Map<View, HaikuQrRowViews> QR_ROW_VIEWS =
        Collections.synchronizedMap(new WeakHashMap<View, HaikuQrRowViews>());
    private static WeakReference<QuickReplyOverlayState> ACTIVE_CHAT_STATE = null;

    public static int computeHaikuQrPrefix(int qrCount, int botCount) {
        if (qrCount <= 0) {
            return 0;
        }
        return 1 + qrCount + (botCount > 0 ? 1 : 0);
    }

    public static boolean isHaikuHeaderPos(int pos, int qrCount, int botCount) {
        if (qrCount <= 0) {
            return false;
        }
        return pos == 0 || (botCount > 0 && pos == qrCount + 1);
    }

    public static String getHaikuHeaderTitle(int pos) {
        return pos == 0 ? HAIKU_QR_HEADER_TEXT : HAIKU_BOT_HEADER_TEXT;
    }

    private static final class HaikuQrRowViews {
        final TextView titleView;
        final TextView subView;
        final FrameLayout insertBtn;

        HaikuQrRowViews(TextView titleView, TextView subView, FrameLayout insertBtn) {
            this.titleView = titleView;
            this.subView = subView;
            this.insertBtn = insertBtn;
        }
    }

    public static View createHaikuMentionsHeaderView(Context ctx) {
        LinearLayout box = new LinearLayout(ctx);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setMinimumHeight(qrDp(ctx, 30));
        box.setPadding(qrDp(ctx, 14), qrDp(ctx, 8), qrDp(ctx, 14), qrDp(ctx, 4));
        box.setClickable(false);
        box.setFocusable(false);
        box.setLayoutParams(new ViewGroup.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        TextView tv = new TextView(ctx);
        tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.5f);
        tv.setTypeface(Typeface.DEFAULT_BOLD);
        tv.setTextColor(0xFF5CA9F6);
        tv.setLetterSpacing(0.05f);
        tv.setSingleLine(true);
        tv.setEllipsize(TextUtils.TruncateAt.END);
        box.addView(tv, new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));
        return box;
    }

    public static void bindHaikuMentionsHeaderView(View itemView, String title) {
        if (itemView instanceof ViewGroup && ((ViewGroup) itemView).getChildCount() > 0) {
            View child = ((ViewGroup) itemView).getChildAt(0);
            if (child instanceof TextView) {
                ((TextView) child).setText(title != null ? title : "");
            }
        }
    }

    public static View createHaikuMentionsRowView(Context ctx) {
        LinearLayout row = new LinearLayout(ctx);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setMinimumHeight(qrDp(ctx, 48));
        row.setPadding(qrDp(ctx, 12), qrDp(ctx, 6), qrDp(ctx, 4), qrDp(ctx, 6));
        row.setLayoutParams(new ViewGroup.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        // Compact lightning badge aligned with circular bot avatars
        FrameLayout badge = new FrameLayout(ctx);
        GradientDrawable badgeBg = new GradientDrawable();
        badgeBg.setShape(GradientDrawable.OVAL);
        badgeBg.setColor(0x283E9AF5);
        badge.setBackground(badgeBg);
        ImageView boltIv = new ImageView(ctx);
        boltIv.setImageDrawable(createLightningDrawable(0xFF3E9AF5));
        boltIv.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        badge.addView(boltIv, new FrameLayout.LayoutParams(qrDp(ctx, 16), qrDp(ctx, 16), Gravity.CENTER));
        LinearLayout.LayoutParams badgeLp = new LinearLayout.LayoutParams(qrDp(ctx, 30), qrDp(ctx, 30));
        badgeLp.rightMargin = qrDp(ctx, 12);
        row.addView(badge, badgeLp);

        LinearLayout texts = new LinearLayout(ctx);
        texts.setOrientation(LinearLayout.VERTICAL);

        TextView t1 = new TextView(ctx);
        t1.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 14.5f);
        t1.setTypeface(Typeface.DEFAULT_BOLD);
        t1.setTextColor(Color.WHITE);
        t1.setMaxLines(1);
        t1.setEllipsize(TextUtils.TruncateAt.END);
        texts.addView(t1, new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        TextView t2 = new TextView(ctx);
        t2.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.5f);
        t2.setTextColor(0xFF8E97A1);
        t2.setMaxLines(1);
        t2.setEllipsize(TextUtils.TruncateAt.END);
        texts.addView(t2, new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        row.addView(texts, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

        FrameLayout insertBtn = new FrameLayout(ctx);
        insertBtn.setClickable(true);
        insertBtn.setFocusable(true);
        insertBtn.setContentDescription("Вставить в поле ввода");
        ImageView arrowIv = new ImageView(ctx);
        arrowIv.setImageDrawable(createInsertArrowDrawable(0xFF8E97A1));
        arrowIv.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        insertBtn.addView(arrowIv, new FrameLayout.LayoutParams(qrDp(ctx, 18), qrDp(ctx, 18), Gravity.CENTER));
        row.addView(insertBtn, new LinearLayout.LayoutParams(qrDp(ctx, 48), qrDp(ctx, 48)));

        QR_ROW_VIEWS.put(row, new HaikuQrRowViews(t1, t2, insertBtn));
        return row;
    }

    public static void bindHaikuMentionsRowView(View itemView, final QuickReply qr, final QuickReplyCallback onPick) {
        HaikuQrRowViews holder = QR_ROW_VIEWS.get(itemView);
        if (holder == null || qr == null) {
            return;
        }
        boolean hasTitle = qr.title != null && !qr.title.isEmpty();
        holder.titleView.setText(hasTitle ? qr.title : qr.text);
        if (hasTitle) {
            holder.subView.setText(qr.text);
            holder.subView.setVisibility(View.VISIBLE);
        } else {
            holder.subView.setVisibility(View.GONE);
        }
        holder.insertBtn.setOnClickListener(v -> {
            if (onPick != null) {
                onPick.onPick(qr.text, false);
            }
        });
    }

    public static boolean pickActiveQuickReply(String text, boolean sendNow) {
        QuickReplyOverlayState st = ACTIVE_CHAT_STATE != null ? ACTIVE_CHAT_STATE.get() : null;
        if (st == null) {
            return false;
        }
        st.suppressWatch = true;
        try {
            boolean ok = dispatchQuickReplyInChat(st.chatRef.get(), st.enterRef.get(), st.editRef.get(), text, sendNow);
            hideSlashPopup(st);
            return ok;
        } finally {
            st.suppressWatch = false;
        }
    }

    public static void hideNativeMentionsPanel(Object chatActivity) {
        if (chatActivity == null) {
            return;
        }
        Class<?> cls = chatActivity.getClass();
        while (cls != null && cls != Object.class) {
            try {
                Field f = cls.getDeclaredField("mentionsAdapter");
                f.setAccessible(true);
                Object adapter = f.get(chatActivity);
                if (adapter != null) {
                    try {
                        Method clearM = adapter.getClass().getMethod("clear", boolean.class);
                        clearM.invoke(adapter, true);
                    } catch (Throwable ignore) {
                    }
                }
            } catch (Throwable ignore) {
            }
            try {
                Field mf = cls.getDeclaredField("mentionListView");
                mf.setAccessible(true);
                Object listObj = mf.get(chatActivity);
                if (listObj instanceof View) {
                    View p = (View) listObj;
                    if (p.getParent() instanceof View) {
                        View container = (View) p.getParent();
                        if (container.getClass().getSimpleName().contains("Mention")) {
                            container.setVisibility(View.GONE);
                        }
                    }
                }
            } catch (Throwable ignore) {
            }
            cls = cls.getSuperclass();
        }
    }

    private static int qrDp(Context ctx, float dp) {
        float density = 3.0f;
        try {
            if (ctx != null && ctx.getResources() != null && ctx.getResources().getDisplayMetrics() != null) {
                density = ctx.getResources().getDisplayMetrics().density;
            }
        } catch (Throwable ignore) {
        }
        return Math.round(dp * density);
    }

    private static final class QuickReplyOverlayState {
        final WeakReference<FrameLayout> contentRef;
        final WeakReference<Object> chatRef;
        WeakReference<View> enterRef;
        WeakReference<EditText> editRef;
        View inlineBtn;
        boolean inlineBtnOverlay = false;
        int origEditPadRight = 0;
        boolean editPadSaved = false;
        boolean editPadApplied = false;
        final LinearLayout slashPopup;
        final LinearLayout slashList;
        final ScrollView slashScroll;
        String lastQuery = null;
        int lastPopupBottom = -1;
        boolean watcherAttached = false;
        boolean suppressWatch = false;
        int slashCheckSeq = 0;

        QuickReplyOverlayState(FrameLayout content, Object chat, View enter,
                               View inlineBtn, LinearLayout slashPopup,
                               ScrollView slashScroll, LinearLayout slashList) {
            this.contentRef = new WeakReference<>(content);
            this.chatRef = new WeakReference<>(chat);
            this.enterRef = new WeakReference<>(enter);
            this.editRef = new WeakReference<>(null);
            this.inlineBtn = inlineBtn;
            this.slashPopup = slashPopup;
            this.slashScroll = slashScroll;
            this.slashList = slashList;
        }
    }

    private static View findEnterView(View root) {
        if (root == null) {
            return null;
        }
        String cn = root.getClass().getSimpleName();
        if (cn.contains("ChatActivityEnterView")) {
            return root;
        }
        if (root instanceof ViewGroup) {
            ViewGroup vg = (ViewGroup) root;
            for (int i = 0; i < vg.getChildCount(); i++) {
                View found = findEnterView(vg.getChildAt(i));
                if (found != null) {
                    return found;
                }
            }
        }
        return null;
    }

    private static EditText findEditText(View root) {
        if (root == null) {
            return null;
        }
        if (root instanceof EditText) {
            return (EditText) root;
        }
        if (root instanceof ViewGroup) {
            ViewGroup vg = (ViewGroup) root;
            for (int i = 0; i < vg.getChildCount(); i++) {
                EditText found = findEditText(vg.getChildAt(i));
                if (found != null) {
                    return found;
                }
            }
        }
        return null;
    }

    private static View findSendButton(View root) {
        if (root == null) {
            return null;
        }
        // 1) Try well-known field names directly on ChatActivityEnterView
        Class<?> cls = root.getClass();
        while (cls != null && cls != Object.class) {
            for (String fname : new String[]{"sendButton", "sendButtonContainer"}) {
                try {
                    Field f = cls.getDeclaredField(fname);
                    f.setAccessible(true);
                    Object v = f.get(root);
                    if (v instanceof View) {
                        View view = (View) v;
                        if (view.getVisibility() == View.VISIBLE && view.isClickable()) {
                            return view;
                        }
                    }
                } catch (Throwable ignore) {
                }
            }
            cls = cls.getSuperclass();
        }
        return null;
    }

    private static View getReflectViewField(Object target, String... names) {
        if (target == null) {
            return null;
        }
        Class<?> cls = target.getClass();
        while (cls != null && cls != Object.class) {
            for (String fname : names) {
                try {
                    Field f = cls.getDeclaredField(fname);
                    f.setAccessible(true);
                    Object v = f.get(target);
                    if (v instanceof View) {
                        return (View) v;
                    }
                } catch (Throwable ignore) {
                }
            }
            cls = cls.getSuperclass();
        }
        return null;
    }

    private static boolean isVisiblyOpenPopup(View v) {
        if (v == null || v.getVisibility() != View.VISIBLE) {
            return false;
        }
        Context ctx = v.getContext();
        int minH = ctx != null ? qrDp(ctx, 28) : 28;
        int minW = ctx != null ? qrDp(ctx, 48) : 48;
        if (v.getHeight() < minH || v.getWidth() < minW) {
            return false;
        }
        if (v.getAlpha() < 0.1f) {
            return false;
        }
        int slack = ctx != null ? qrDp(ctx, 4) : 4;
        if (v.getTranslationY() >= v.getHeight() - slack) {
            return false;
        }
        return true;
    }

    private static View findMentionsContainer(View root) {
        if (root == null) {
            return null;
        }
        String cn = root.getClass().getSimpleName();
        boolean isMentionsName = (cn.contains("Mention") || cn.contains("Command"))
            && (cn.contains("Container") || cn.contains("Panel") || cn.contains("Popup") || cn.contains("View") || cn.contains("List"));
        if (isMentionsName && isVisiblyOpenPopup(root)) {
            return root;
        }
        if (root instanceof ViewGroup) {
            ViewGroup vg = (ViewGroup) root;
            for (int i = 0; i < vg.getChildCount(); i++) {
                View found = findMentionsContainer(vg.getChildAt(i));
                if (found != null) {
                    return found;
                }
            }
        }
        return null;
    }

    private static View findNativeMentionsFieldView(Object chatActivity) {
        if (chatActivity == null) {
            return null;
        }
        String[] fieldNames = new String[]{
            "mentionContainer",
            "mentionsContainer",
            "mentionsContainerView",
            "mentionListView",
            "commandsContainer",
            "botCommandsMenuContainer"
        };
        for (String name : fieldNames) {
            Object v = readObjectField(chatActivity, name);
            if (v instanceof View && isVisiblyOpenPopup((View) v)) {
                return (View) v;
            }
        }
        return null;
    }

    private static int resolvePanelIconColor() {
        try {
            Class<?> themeCls = Class.forName("org.telegram.ui.ActionBar.Theme");
            Field keyField = themeCls.getField("key_chat_messagePanelIcons");
            int key = keyField.getInt(null);
            Method getColor = themeCls.getMethod("getColor", int.class);
            int c = (Integer) getColor.invoke(null, key);
            if (c != 0) {
                return c;
            }
        } catch (Throwable ignore) {
        }
        return 0xFFA8B0B9;
    }

    private static boolean isActuallyVisibleOnScreen(View v) {
        if (v == null || v.getVisibility() != View.VISIBLE || v.getWidth() <= 0 || v.getHeight() <= 0) {
            return false;
        }
        if (v.getAlpha() < 0.25f || Math.abs(v.getScaleX()) < 0.25f || Math.abs(v.getScaleY()) < 0.25f) {
            return false;
        }
        return true;
    }

    private static boolean isNativeMentionsContainerVisible(View root, Object chatActivity) {
        if (findNativeMentionsFieldView(chatActivity) != null) {
            return true;
        }
        return findMentionsContainer(root) != null;
    }

    private static boolean isNativeMentionsActive(QuickReplyOverlayState state) {
        if (state == null) {
            return false;
        }
        return isNativeMentionsContainerVisible(state.contentRef.get(), state.chatRef.get());
    }

    private static boolean tryTriggerNativeMentionsQr(Object chatActivity, CharSequence text) {
        if (chatActivity == null || text == null) {
            return false;
        }
        Object adapter = readObjectField(chatActivity, "mentionsAdapter");
        if (adapter == null) {
            return false;
        }
        try {
            Method m = adapter.getClass().getMethod("haikuForceShowQuickReplies", CharSequence.class);
            Object res = m.invoke(adapter, text);
            return Boolean.TRUE.equals(res);
        } catch (Throwable ignore) {
        }
        return false;
    }

    private static void syncEditRightPadding(QuickReplyOverlayState state, boolean addPad) {
        EditText et = state.editRef.get();
        if (et == null) {
            return;
        }
        Context ctx = et.getContext();
        if (!state.editPadSaved) {
            state.origEditPadRight = et.getPaddingRight();
            state.editPadSaved = true;
        }
        if (!state.inlineBtnOverlay) {
            return;
        }
        int targetRight = addPad ? (state.origEditPadRight + qrDp(ctx, 36)) : state.origEditPadRight;
        if (et.getPaddingRight() != targetRight) {
            et.setPadding(et.getPaddingLeft(), et.getPaddingTop(), targetRight, et.getPaddingBottom());
        }
        state.editPadApplied = addPad;
    }

    /**
     * Insert a flat native-looking inline lightning icon inside ChatActivityEnterView's input bar.
     * Strategy 1: direct insertion into a wide horizontal LinearLayout holding editView/attachView.
     * Strategy 2 (Telegram 13.4.6 FrameLayout / Liquid Glass): add directly onto contentView and
     * continuously snap (x, y) inside the input pill right beside the visible attach/send control.
     */
    private static void ensureInlineLightningButton(final QuickReplyOverlayState state) {
        if (state.inlineBtn != null) {
            updateInlineLightningPosition(state);
            return;
        }
        final FrameLayout contentView = state.contentRef.get();
        final View enterView = state.enterRef.get();
        if (contentView == null || enterView == null) {
            return;
        }
        final Context ctx = contentView.getContext();
        if (ctx == null) {
            return;
        }

        View attachView = getReflectViewField(enterView, "attachButton", "attachLayout", "attachBtn");
        View editView = getReflectViewField(enterView, "messageEditText");
        if (editView == null) {
            editView = findEditText(enterView);
        }
        View sendView = getReflectViewField(enterView, "sendButtonContainer", "sendButton");
        if (editView instanceof EditText && state.editRef.get() == null) {
            state.editRef = new WeakReference<>((EditText) editView);
        }

        final int minWideWidth = enterView.getWidth() > 0 ? (enterView.getWidth() * 45) / 100 : 0;
        LinearLayout targetRow = null;
        int insertIndex = -1;

        // Strategy 1: ONLY use a horizontal LinearLayout if it actually spans the input bar (NOT a tiny attachLayout wrapper!)
        View[] anchors = new View[]{editView, attachView, sendView};
        for (int a = 0; a < anchors.length && targetRow == null; a++) {
            View anchor = anchors[a];
            if (anchor == null) continue;
            View child = anchor;
            Object parentObj = child.getParent();
            while (parentObj instanceof ViewGroup) {
                ViewGroup pg = (ViewGroup) parentObj;
                if (pg instanceof LinearLayout && ((LinearLayout) pg).getOrientation() == LinearLayout.HORIZONTAL) {
                    boolean isWideEnough = (minWideWidth <= 0) || (pg.getWidth() >= minWideWidth);
                    boolean containsEditOrMultiple = (editView != null && (pg == editView.getParent() || pg.indexOfChild(editView) >= 0)) || pg.getChildCount() >= 3;
                    if (isWideEnough && containsEditOrMultiple) {
                        int idx = pg.indexOfChild(child);
                        if (idx >= 0) {
                            targetRow = (LinearLayout) pg;
                            insertIndex = (anchor == editView) ? Math.min(pg.getChildCount(), idx + 1) : idx;
                            break;
                        }
                    }
                }
                if (pg == enterView) {
                    break;
                }
                child = pg;
                parentObj = pg.getParent();
            }
        }

        final FrameLayout inlineBtn = new FrameLayout(ctx);
        inlineBtn.setClickable(true);
        inlineBtn.setFocusable(true);
        inlineBtn.setContentDescription("Быстрые ответы");

        ImageView boltIv = new ImageView(ctx);
        boltIv.setImageDrawable(createLightningDrawable(resolvePanelIconColor()));
        boltIv.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        inlineBtn.addView(boltIv, new FrameLayout.LayoutParams(qrDp(ctx, 21), qrDp(ctx, 21), Gravity.CENTER));

        inlineBtn.setOnClickListener(v -> {
            View ev = state.enterRef.get();
            if (ev == null) {
                ev = findEnterView(contentView);
                state.enterRef = new WeakReference<>(ev);
            }
            EditText et = state.editRef.get();
            if (et == null && ev != null) {
                et = findEditText(ev);
                state.editRef = new WeakReference<>(et);
            }
            final View finalEv = ev;
            final EditText finalEt = et;
            showQuickRepliesPickerDialog(ctx, (text, sendNow) -> {
                state.suppressWatch = true;
                try {
                    dispatchQuickReplyInChat(state.chatRef.get(), finalEv, finalEt, text, sendNow);
                } finally {
                    state.suppressWatch = false;
                }
                hideSlashPopup(state);
            });
        });

        boolean active = isQuickRepliesButtonActive();
        inlineBtn.setVisibility(active ? View.VISIBLE : View.GONE);

        if (targetRow != null) {
            LinearLayout.LayoutParams btnLp = new LinearLayout.LayoutParams(qrDp(ctx, 36), qrDp(ctx, 44));
            btnLp.gravity = Gravity.BOTTOM;
            try {
                targetRow.addView(inlineBtn, insertIndex, btnLp);
                state.inlineBtn = inlineBtn;
                state.inlineBtnOverlay = false;
                return;
            } catch (Throwable ignore) {
            }
        }

        // Strategy 2: Bulletproof overlay snapped directly inside the pill row on FrameLayout / Liquid Glass inputs
        FrameLayout.LayoutParams ovLp = new FrameLayout.LayoutParams(qrDp(ctx, 36), qrDp(ctx, 44), Gravity.TOP | Gravity.LEFT);
        if (android.os.Build.VERSION.SDK_INT >= 21) {
            inlineBtn.setElevation(qrDp(ctx, 12));
        }
        try {
            contentView.addView(inlineBtn, ovLp);
            inlineBtn.bringToFront();
            state.inlineBtn = inlineBtn;
            state.inlineBtnOverlay = true;
            syncEditRightPadding(state, active);
            updateInlineLightningPosition(state);
        } catch (Throwable ignore) {
        }
    }

    private static void updateInlineLightningPosition(QuickReplyOverlayState state) {
        View btn = state.inlineBtn;
        if (btn == null) {
            return;
        }
        boolean active = isQuickRepliesButtonActive();
        int targetVis = active ? View.VISIBLE : View.GONE;
        if (btn.getVisibility() != targetVis) {
            btn.setVisibility(targetVis);
        }
        if (!state.inlineBtnOverlay) {
            return;
        }
        syncEditRightPadding(state, active);
        if (!active) {
            return;
        }
        FrameLayout cv = state.contentRef.get();
        View ev = state.enterRef.get();
        if (cv == null || ev == null || cv.getWidth() <= 0 || cv.getHeight() <= 0 || ev.getVisibility() != View.VISIBLE || ev.getHeight() <= 0) {
            return;
        }
        Context ctx = cv.getContext();
        int bw = btn.getLayoutParams() != null && btn.getLayoutParams().width > 0 ? btn.getLayoutParams().width : qrDp(ctx, 36);
        int bh = btn.getLayoutParams() != null && btn.getLayoutParams().height > 0 ? btn.getLayoutParams().height : qrDp(ctx, 44);

        int[] cLoc = new int[2];
        int[] eLoc = new int[2];
        cv.getLocationInWindow(cLoc);
        ev.getLocationInWindow(eLoc);

        int evLeft = eLoc[0] - cLoc[0];
        int evTop = eLoc[1] - cLoc[1];
        int evRight = evLeft + ev.getWidth();
        int evBottom = evTop + ev.getHeight();

        View editView = state.editRef.get();
        if (editView == null) {
            editView = getReflectViewField(ev, "messageEditText");
            if (editView == null) {
                editView = findEditText(ev);
            }
            if (editView instanceof EditText) {
                state.editRef = new WeakReference<>((EditText) editView);
            }
        }
        View attachView = getReflectViewField(ev, "attachButton", "attachLayout", "attachBtn");
        View sendView = getReflectViewField(ev, "sendButtonContainer", "sendButton");
        View recView = getReflectViewField(ev, "recordAudioButton", "audioVideoButtonContainer", "videoSendButton");

        // Compute vertical anchor from bottom of the actual input bar (editView > sendView > enterView)
        int anchorCenterY = evBottom - qrDp(ctx, 26);
        if (isActuallyVisibleOnScreen(editView)) {
            int[] edLoc = new int[2];
            editView.getLocationInWindow(edLoc);
            int edBottom = (edLoc[1] - cLoc[1]) + editView.getHeight();
            int edTop = edLoc[1] - cLoc[1];
            anchorCenterY = Math.max(edTop + bh / 2, edBottom - Math.min(editView.getHeight() / 2, qrDp(ctx, 23)));
        } else if (isActuallyVisibleOnScreen(sendView)) {
            int[] sLoc = new int[2];
            sendView.getLocationInWindow(sLoc);
            anchorCenterY = (sLoc[1] - cLoc[1]) + sendView.getHeight() / 2;
        }

        // Snap immediately to the LEFT of the leftmost actually-visible right-side button
        int rightBoundary = -1;
        View[] rightCandidates = new View[]{attachView, sendView, recView};
        int halfThreshold = evLeft + (ev.getWidth() * 45) / 100;
        for (View rc : rightCandidates) {
            if (!isActuallyVisibleOnScreen(rc)) {
                continue;
            }
            int[] rLoc = new int[2];
            rc.getLocationInWindow(rLoc);
            int rLeft = rLoc[0] - cLoc[0];
            if (rLeft > halfThreshold && rLeft < evRight) {
                if (rightBoundary == -1 || rLeft < rightBoundary) {
                    rightBoundary = rLeft;
                }
            }
        }

        int targetX;
        if (rightBoundary > 0) {
            targetX = rightBoundary - bw - qrDp(ctx, 2);
        } else if (isActuallyVisibleOnScreen(editView)) {
            int[] edLoc = new int[2];
            editView.getLocationInWindow(edLoc);
            targetX = (edLoc[0] - cLoc[0]) + editView.getWidth() - bw - qrDp(ctx, 2);
        } else {
            targetX = evRight - bw - qrDp(ctx, 60);
        }

        int minX = evLeft + qrDp(ctx, 48);
        int maxX = Math.max(minX, evRight - bw - qrDp(ctx, 48));
        if (targetX < minX) targetX = minX;
        if (targetX > maxX) targetX = maxX;

        int targetY = anchorCenterY - bh / 2;
        if (targetY < evTop) targetY = evTop;
        if (targetY > evBottom - bh && ev.getHeight() >= bh) targetY = evBottom - bh;

        btn.setX(targetX);
        btn.setY(targetY);
        btn.bringToFront();
    }

    public static void attachQuickRepliesOverlay(View fragmentView, final Object chatActivity, View enterViewArg) {
        if (!(fragmentView instanceof FrameLayout)) {
            return;
        }
        final FrameLayout contentView = (FrameLayout) fragmentView;
        if (QR_OVERLAYS.containsKey(contentView)) {
            refreshQuickRepliesOverlay(contentView);
            return;
        }
        final Context ctx = contentView.getContext();
        if (ctx == null) {
            return;
        }

        View enterView = enterViewArg != null ? enterViewArg : findEnterView(contentView);

        // Fallback slash suggestions card (used if native MentionsAdapter was NOT patched OR didn't open in a DM without bots)
        final LinearLayout slashPopup = new LinearLayout(ctx);
        slashPopup.setOrientation(LinearLayout.VERTICAL);
        GradientDrawable popBg = new GradientDrawable();
        popBg.setColor(0xF51B2026);
        popBg.setCornerRadius(qrDp(ctx, 18));
        popBg.setStroke(Math.max(1, qrDp(ctx, 0.8f)), 0x33FFFFFF);
        slashPopup.setBackground(popBg);
        if (android.os.Build.VERSION.SDK_INT >= 21) {
            slashPopup.setElevation(qrDp(ctx, 8));
        }
        slashPopup.setPadding(0, qrDp(ctx, 4), 0, qrDp(ctx, 4));
        slashPopup.setVisibility(View.GONE);

        final ScrollView slashScroll = new ScrollView(ctx);
        slashScroll.setVerticalScrollBarEnabled(false);
        final LinearLayout slashList = new LinearLayout(ctx);
        slashList.setOrientation(LinearLayout.VERTICAL);
        slashScroll.addView(slashList, new FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));
        slashPopup.addView(slashScroll, new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        FrameLayout.LayoutParams popLp = new FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM
        );
        popLp.leftMargin = qrDp(ctx, 10);
        popLp.rightMargin = qrDp(ctx, 10);
        popLp.bottomMargin = qrDp(ctx, 64);
        contentView.addView(slashPopup, popLp);

        final QuickReplyOverlayState state = new QuickReplyOverlayState(
            contentView, chatActivity, enterView, null, slashPopup, slashScroll, slashList
        );
        QR_OVERLAYS.put(contentView, state);
        ACTIVE_CHAT_STATE = new WeakReference<>(state);

        ensureInlineLightningButton(state);
        ensureSlashWatcher(state);
        updateQuickReplyOverlayLayout(state);
        refreshQuickRepliesOverlay(contentView);

        ViewTreeObserver vto = contentView.getViewTreeObserver();
        if (vto != null) {
            vto.addOnGlobalLayoutListener(() -> {
                FrameLayout cv = state.contentRef.get();
                if (cv == null) {
                    return;
                }
                if (state.enterRef.get() == null) {
                    View found = findEnterView(cv);
                    if (found != null) {
                        state.enterRef = new WeakReference<>(found);
                    }
                }
                ensureInlineLightningButton(state);
                ensureSlashWatcher(state);
                updateInlineLightningPosition(state);
                updateQuickReplyOverlayLayout(state);
                if (!isQuickRepliesSlashActive() && state.slashPopup.getVisibility() != View.GONE) {
                    hideSlashPopup(state);
                }
            });
        }
    }

    private static void ensureSlashWatcher(final QuickReplyOverlayState state) {
        if (state.watcherAttached) {
            return;
        }
        View ev = state.enterRef.get();
        if (ev == null) {
            return;
        }
        final EditText et = findEditText(ev);
        if (et == null) {
            return;
        }
        state.editRef = new WeakReference<>(et);
        if (Boolean.TRUE.equals(QR_WATCHERS.get(et))) {
            state.watcherAttached = true;
            return;
        }
        QR_WATCHERS.put(et, Boolean.TRUE);
        state.watcherAttached = true;
        et.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {
            }

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {
            }

            @Override
            public void afterTextChanged(final Editable s) {
                if (state.suppressWatch) {
                    return;
                }
                // Re-snap lightning bolt smoothly after Telegram animates attach/send buttons
                try {
                    et.post(() -> updateInlineLightningPosition(state));
                    et.postDelayed(() -> updateInlineLightningPosition(state), 180L);
                } catch (Throwable ignore) {
                }

                if (!isQuickRepliesSlashActive()) {
                    hideSlashPopup(state);
                    return;
                }
                final String query = extractSlashQuery(s);
                if (query == null) {
                    state.slashCheckSeq++;
                    hideSlashPopup(state);
                    return;
                }
                if (!NATIVE_MENTIONS_PATCHED) {
                    updateSlashPopup(state, query);
                    return;
                }
                // Native MentionsAdapter handles bot chats AND DMs; safety check handles chats where ChatActivity didn't invoke searchUsernameOrHashtag
                final int seq = ++state.slashCheckSeq;
                final String snapshot = s.toString();
                final ArrayList<QuickReply> matches = filterQuickReplies(query);
                if (matches.isEmpty()) {
                    hideSlashPopup(state);
                    return;
                }
                try {
                    et.postDelayed(() -> {
                        if (seq != state.slashCheckSeq || state.suppressWatch || !isQuickRepliesSlashActive()) {
                            return;
                        }
                        if (isNativeMentionsActive(state)) {
                            hideSlashPopup(state);
                            return;
                        }
                        boolean invoked = tryTriggerNativeMentionsQr(state.chatRef.get(), snapshot);
                        et.postDelayed(() -> {
                            if (seq != state.slashCheckSeq || state.suppressWatch || !isQuickRepliesSlashActive()) {
                                return;
                            }
                            if (isNativeMentionsActive(state)) {
                                hideSlashPopup(state);
                            } else {
                                updateQuickReplyOverlayLayout(state);
                                updateSlashPopup(state, query);
                            }
                        }, invoked ? 90L : 20L);
                        // Extra safety pass: if a bot slash panel finishes animating open slightly later, hide fallback popup
                        et.postDelayed(() -> {
                            if (seq == state.slashCheckSeq && isNativeMentionsActive(state)) {
                                hideSlashPopup(state);
                            }
                        }, 300L);
                    }, 90L);
                } catch (Throwable ignore) {
                }
            }
        });
    }

    private static void updateQuickReplyOverlayLayout(QuickReplyOverlayState state) {
        FrameLayout cv = state.contentRef.get();
        if (cv == null || cv.getHeight() <= 0) {
            return;
        }
        Context ctx = cv.getContext();
        View ev = state.enterRef.get();
        int fromBottom = qrDp(ctx, 64);
        if (ev != null && ev.getHeight() > 0 && ev.getVisibility() == View.VISIBLE) {
            int[] cLoc = new int[2];
            int[] eLoc = new int[2];
            cv.getLocationInWindow(cLoc);
            ev.getLocationInWindow(eLoc);
            int relTop = eLoc[1] - cLoc[1];
            if (relTop > 0 && relTop < cv.getHeight()) {
                fromBottom = cv.getHeight() - relTop + qrDp(ctx, 6);
            } else {
                fromBottom = ev.getHeight() + qrDp(ctx, 6);
            }
        }
        // Fallback safety: if native mentions container is visible, stack above it rather than overlapping commands
        View mc = findMentionsContainer(cv);
        if (mc != null) {
            int[] cLoc = new int[2];
            int[] mLoc = new int[2];
            cv.getLocationInWindow(cLoc);
            mc.getLocationInWindow(mLoc);
            int mRelTop = mLoc[1] - cLoc[1];
            if (mRelTop > 0 && mRelTop < cv.getHeight()) {
                fromBottom = Math.max(fromBottom, cv.getHeight() - mRelTop + qrDp(ctx, 6));
            }
        }
        int minB = qrDp(ctx, 56);
        int maxB = Math.max(minB, cv.getHeight() - qrDp(ctx, 140));
        if (fromBottom < minB) fromBottom = minB;
        if (fromBottom > maxB) fromBottom = maxB;

        if (state.lastPopupBottom != fromBottom) {
            state.lastPopupBottom = fromBottom;
            ViewGroup.LayoutParams raw = state.slashPopup.getLayoutParams();
            if (raw instanceof FrameLayout.LayoutParams) {
                FrameLayout.LayoutParams flp = (FrameLayout.LayoutParams) raw;
                flp.bottomMargin = fromBottom;
                state.slashPopup.setLayoutParams(flp);
            }
        }
    }

    public static void refreshQuickRepliesOverlay(View fragmentView) {
        if (fragmentView == null) {
            return;
        }
        QuickReplyOverlayState state = QR_OVERLAYS.get(fragmentView);
        if (state == null) {
            return;
        }
        ACTIVE_CHAT_STATE = new WeakReference<>(state);
        if (state.enterRef.get() == null && fragmentView instanceof FrameLayout) {
            View found = findEnterView(fragmentView);
            if (found != null) {
                state.enterRef = new WeakReference<>(found);
            }
        }
        ensureInlineLightningButton(state);
        ensureSlashWatcher(state);
        updateInlineLightningPosition(state);
        state.lastPopupBottom = -1;
        updateQuickReplyOverlayLayout(state);
        if (!isQuickRepliesSlashActive()) {
            hideSlashPopup(state);
        } else {
            EditText et = state.editRef.get();
            String q = et != null ? extractSlashQuery(et.getText()) : null;
            if (q == null) {
                hideSlashPopup(state);
            } else if (!NATIVE_MENTIONS_PATCHED) {
                updateSlashPopup(state, q);
            } else if (isNativeMentionsActive(state)) {
                hideSlashPopup(state);
            }
        }
    }

    private static void hideSlashPopup(QuickReplyOverlayState state) {
        state.lastQuery = null;
        if (state.slashPopup.getVisibility() != View.GONE) {
            state.slashPopup.setVisibility(View.GONE);
        }
    }

    private static void updateSlashPopup(final QuickReplyOverlayState state, String query) {
        if (NATIVE_MENTIONS_PATCHED && isNativeMentionsActive(state)) {
            hideSlashPopup(state);
            return;
        }
        FrameLayout cv = state.contentRef.get();
        if (cv == null) {
            return;
        }
        final Context ctx = cv.getContext();
        ArrayList<QuickReply> matches = filterQuickReplies(query);
        if (matches.isEmpty()) {
            hideSlashPopup(state);
            return;
        }
        state.lastQuery = query;
        state.slashList.removeAllViews();

        int maxRows = Math.min(matches.size(), 5);
        for (int i = 0; i < matches.size(); i++) {
            final QuickReply qr = matches.get(i);
            if (i > 0) {
                View div = new View(ctx);
                div.setBackgroundColor(0x1FFFFFFF);
                LinearLayout.LayoutParams dlp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 1);
                dlp.leftMargin = qrDp(ctx, 14);
                dlp.rightMargin = qrDp(ctx, 14);
                state.slashList.addView(div, dlp);
            }

            LinearLayout row = new LinearLayout(ctx);
            row.setOrientation(LinearLayout.HORIZONTAL);
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setMinimumHeight(qrDp(ctx, 48));
            row.setPadding(qrDp(ctx, 14), qrDp(ctx, 8), qrDp(ctx, 4), qrDp(ctx, 8));
            row.setClickable(true);
            row.setFocusable(true);

            LinearLayout texts = new LinearLayout(ctx);
            texts.setOrientation(LinearLayout.VERTICAL);

            boolean hasTitle = qr.title != null && !qr.title.isEmpty();
            TextView t1 = new TextView(ctx);
            t1.setText(hasTitle ? qr.title : qr.text);
            t1.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 14.5f);
            t1.setTypeface(Typeface.DEFAULT_BOLD);
            t1.setTextColor(Color.WHITE);
            t1.setMaxLines(1);
            t1.setEllipsize(TextUtils.TruncateAt.END);
            texts.addView(t1, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ));

            if (hasTitle) {
                TextView t2 = new TextView(ctx);
                t2.setText(qr.text);
                t2.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.5f);
                t2.setTextColor(0xFF9AA3AD);
                t2.setMaxLines(1);
                t2.setEllipsize(TextUtils.TruncateAt.END);
                texts.addView(t2, new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
                ));
            }

            LinearLayout.LayoutParams tlp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f);
            row.addView(texts, tlp);

            FrameLayout insertBtn = new FrameLayout(ctx);
            insertBtn.setClickable(true);
            insertBtn.setFocusable(true);
            insertBtn.setContentDescription("Вставить в поле ввода");
            ImageView arrowIv = new ImageView(ctx);
            arrowIv.setImageDrawable(createInsertArrowDrawable(0xFF9AA3AD));
            arrowIv.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            insertBtn.addView(arrowIv, new FrameLayout.LayoutParams(qrDp(ctx, 18), qrDp(ctx, 18), Gravity.CENTER));
            row.addView(insertBtn, new LinearLayout.LayoutParams(qrDp(ctx, 48), qrDp(ctx, 48)));

            row.setOnClickListener(v -> {
                state.suppressWatch = true;
                try {
                    dispatchQuickReplyInChat(state.chatRef.get(), state.enterRef.get(), state.editRef.get(), qr.text, true);
                } finally {
                    state.suppressWatch = false;
                }
                hideSlashPopup(state);
            });
            row.setOnLongClickListener(v -> {
                state.suppressWatch = true;
                try {
                    dispatchQuickReplyInChat(state.chatRef.get(), state.enterRef.get(), state.editRef.get(), qr.text, false);
                } finally {
                    state.suppressWatch = false;
                }
                hideSlashPopup(state);
                return true;
            });
            insertBtn.setOnClickListener(v -> {
                state.suppressWatch = true;
                try {
                    dispatchQuickReplyInChat(state.chatRef.get(), state.enterRef.get(), state.editRef.get(), qr.text, false);
                } finally {
                    state.suppressWatch = false;
                }
                hideSlashPopup(state);
            });

            state.slashList.addView(row, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ));
        }

        ViewGroup.LayoutParams slp = state.slashScroll.getLayoutParams();
        if (slp != null) {
            slp.height = matches.size() > 4 ? qrDp(ctx, Math.min(230, maxRows * 52)) : ViewGroup.LayoutParams.WRAP_CONTENT;
            state.slashScroll.setLayoutParams(slp);
        }
        state.lastPopupBottom = -1;
        updateQuickReplyOverlayLayout(state);
        state.slashPopup.setVisibility(View.VISIBLE);
    }

    public interface QuickReplyCallback {
        void onPick(String text, boolean sendNow);
    }

    public static void showQuickRepliesPickerDialog(final Context ctx, final QuickReplyCallback callback) {
        if (ctx == null || callback == null) {
            return;
        }
        final Dialog dialog = new Dialog(ctx);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);

        LinearLayout sheet = new LinearLayout(ctx);
        sheet.setOrientation(LinearLayout.VERTICAL);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(0xFF1E2126);
        float r = qrDp(ctx, 24);
        bg.setCornerRadii(new float[]{r, r, r, r, 0, 0, 0, 0});
        sheet.setBackground(bg);
        sheet.setPadding(0, qrDp(ctx, 18), 0, qrDp(ctx, 16));

        LinearLayout header = new LinearLayout(ctx);
        header.setOrientation(LinearLayout.VERTICAL);
        header.setPadding(qrDp(ctx, 22), 0, qrDp(ctx, 22), qrDp(ctx, 12));

        TextView titleTv = new TextView(ctx);
        titleTv.setText("Быстрые ответы");
        titleTv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 20);
        titleTv.setTypeface(Typeface.DEFAULT_BOLD);
        titleTv.setTextColor(Color.WHITE);
        header.addView(titleTv, new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        TextView subTv = new TextView(ctx);
        subTv.setText("Тап — отправить сразу • Стрелка — вставить в поле");
        subTv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.5f);
        subTv.setTextColor(0xFF8C95A0);
        LinearLayout.LayoutParams subLp = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        subLp.topMargin = qrDp(ctx, 2);
        header.addView(subTv, subLp);
        sheet.addView(header, new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        ArrayList<QuickReply> items = getQuickReplies();
        if (items.isEmpty()) {
            TextView empty = new TextView(ctx);
            empty.setText("Список пуст. Добавьте шаблоны в «Настройки Haiku → Быстрые ответы».");
            empty.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 14.5f);
            empty.setTextColor(0xFF9AA3AD);
            empty.setGravity(Gravity.CENTER);
            empty.setPadding(qrDp(ctx, 24), qrDp(ctx, 24), qrDp(ctx, 24), qrDp(ctx, 28));
            sheet.addView(empty, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ));
        } else {
            ScrollView scroll = new ScrollView(ctx);
            scroll.setVerticalScrollBarEnabled(false);
            LinearLayout list = new LinearLayout(ctx);
            list.setOrientation(LinearLayout.VERTICAL);

            for (int i = 0; i < items.size(); i++) {
                final QuickReply qr = items.get(i);
                if (i > 0) {
                    View div = new View(ctx);
                    div.setBackgroundColor(0x18FFFFFF);
                    LinearLayout.LayoutParams dlp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 1);
                    dlp.leftMargin = qrDp(ctx, 22);
                    dlp.rightMargin = qrDp(ctx, 22);
                    list.addView(div, dlp);
                }

                LinearLayout row = new LinearLayout(ctx);
                row.setOrientation(LinearLayout.HORIZONTAL);
                row.setGravity(Gravity.CENTER_VERTICAL);
                row.setMinimumHeight(qrDp(ctx, 56));
                row.setPadding(qrDp(ctx, 22), qrDp(ctx, 10), qrDp(ctx, 8), qrDp(ctx, 10));
                row.setClickable(true);
                row.setFocusable(true);

                LinearLayout texts = new LinearLayout(ctx);
                texts.setOrientation(LinearLayout.VERTICAL);

                boolean hasTitle = qr.title != null && !qr.title.isEmpty();
                TextView t1 = new TextView(ctx);
                t1.setText(hasTitle ? qr.title : qr.text);
                t1.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15.5f);
                t1.setTypeface(Typeface.DEFAULT_BOLD);
                t1.setTextColor(Color.WHITE);
                t1.setMaxLines(1);
                t1.setEllipsize(TextUtils.TruncateAt.END);
                texts.addView(t1, new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
                ));

                if (hasTitle) {
                    TextView t2 = new TextView(ctx);
                    t2.setText(qr.text);
                    t2.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13.5f);
                    t2.setTextColor(0xFF9AA3AD);
                    t2.setMaxLines(2);
                    t2.setEllipsize(TextUtils.TruncateAt.END);
                    LinearLayout.LayoutParams t2lp = new LinearLayout.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
                    );
                    t2lp.topMargin = qrDp(ctx, 2);
                    texts.addView(t2, t2lp);
                }

                row.addView(texts, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

                FrameLayout insertBtn = new FrameLayout(ctx);
                insertBtn.setClickable(true);
                insertBtn.setFocusable(true);
                insertBtn.setContentDescription("Вставить в поле ввода");
                ImageView arrowIv = new ImageView(ctx);
                arrowIv.setImageDrawable(createInsertArrowDrawable(0xFF3E9AF5));
                arrowIv.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
                insertBtn.addView(arrowIv, new FrameLayout.LayoutParams(qrDp(ctx, 20), qrDp(ctx, 20), Gravity.CENTER));
                row.addView(insertBtn, new LinearLayout.LayoutParams(qrDp(ctx, 48), qrDp(ctx, 48)));

                row.setOnClickListener(v -> {
                    dialog.dismiss();
                    callback.onPick(qr.text, true);
                });
                row.setOnLongClickListener(v -> {
                    dialog.dismiss();
                    callback.onPick(qr.text, false);
                    return true;
                });
                insertBtn.setOnClickListener(v -> {
                    dialog.dismiss();
                    callback.onPick(qr.text, false);
                });

                list.addView(row, new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
                ));
            }

            scroll.addView(list, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ));
            int h = items.size() > 5 ? qrDp(ctx, 310) : ViewGroup.LayoutParams.WRAP_CONTENT;
            sheet.addView(scroll, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, h));
        }

        dialog.setContentView(sheet);
        Window win = dialog.getWindow();
        if (win != null) {
            win.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
            win.setGravity(Gravity.BOTTOM);
            win.setLayout(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            win.addFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
            WindowManager.LayoutParams lp = win.getAttributes();
            lp.dimAmount = 0.52f;
            win.setAttributes(lp);
        }
        dialog.show();
    }

    public static boolean dispatchQuickReplyInChat(Object chatActivity, View enterView, EditText editText, String text, boolean sendNow) {
        if (text == null || text.isEmpty()) {
            return false;
        }
        EditText et = editText != null ? editText : findEditText(enterView);
        boolean textSet = false;
        if (enterView != null) {
            try {
                Method m = enterView.getClass().getMethod("setFieldText", CharSequence.class);
                m.invoke(enterView, text);
                textSet = true;
            } catch (Throwable ignore) {
            }
        }
        if (!textSet && et != null) {
            try {
                et.setText(text);
                et.setSelection(text.length());
                textSet = true;
            } catch (Throwable ignore) {
            }
        }

        if (!sendNow) {
            if (et != null) {
                try {
                    et.setSelection(text.length());
                } catch (Throwable ignore) {
                }
            }
            return textSet;
        }

        // Send via ChatActivityEnterView.sendMessage(), sendButton.performClick(), or ChatActivity.sendMessage()
        if (enterView != null) {
            final View ev = enterView;
            final Runnable trySend = () -> {
                boolean sent = false;
                try {
                    Method m = ev.getClass().getDeclaredMethod("sendMessage");
                    m.setAccessible(true);
                    m.invoke(ev);
                    sent = true;
                } catch (Throwable ignore) {
                }
                if (!sent) {
                    View sendBtn = findSendButton(ev);
                    if (sendBtn != null) {
                        try {
                            sent = sendBtn.performClick();
                        } catch (Throwable ignore) {
                        }
                    }
                }
                if (!sent && chatActivity != null) {
                    try {
                        Method m = chatActivity.getClass().getDeclaredMethod("sendMessage");
                        m.setAccessible(true);
                        m.invoke(chatActivity);
                        sent = true;
                    } catch (Throwable ignore) {
                    }
                }
                if (!sent) {
                    try {
                        Toast.makeText(ev.getContext(), "Текст вставлен в поле ввода", Toast.LENGTH_SHORT).show();
                    } catch (Throwable ignore) {
                    }
                }
            };
            ev.post(trySend);
            return true;
        }
        if (chatActivity != null) {
            try {
                Method m = chatActivity.getClass().getDeclaredMethod("sendMessage");
                m.setAccessible(true);
                m.invoke(chatActivity);
                return true;
            } catch (Throwable ignore) {
            }
        }
        return textSet;
    }

    // ---- Seconds in clock toggle ----
    public static boolean isShowSecondsInClockEnabled() {
        ensurePrefsLoaded();
        return showSecondsInClock;
    }

    public static void setShowSecondsInClockEnabled(boolean enabled) {
        synchronized (LOCK) {
            showSecondsInClock = enabled;
            prefsLoaded = true;
            SharedPreferences prefs = getPrefs();
            if (prefs != null) {
                prefs.edit().putBoolean(KEY_SHOW_SECONDS, enabled).apply();
            }
        }
        notifyInterfaceRefresh();
    }

    private static void notifyInterfaceRefresh() {
        try {
            LocaleController.getInstance().recreateFormatters();
        } catch (Throwable ignore) {
        }
        try {
            Class<?> ncClass = Class.forName("org.telegram.messenger.NotificationCenter");
            Field fReload = ncClass.getField("reloadInterface");
            int eventId = fReload.getInt(null);
            Object global = ncClass.getMethod("getGlobalInstance").invoke(null);
            ncClass.getMethod("postNotificationName", int.class, Object[].class).invoke(global, eventId, new Object[0]);
        } catch (Throwable ignore) {
        }
    }

    // ---- Hide phone number toggle (DEFAULT: ON) ----
    public static boolean isHidePhoneNumberEnabled() {
        ensurePrefsLoaded();
        return hidePhoneNumber;
    }

    public static void setHidePhoneNumberEnabled(boolean enabled) {
        synchronized (LOCK) {
            hidePhoneNumber = enabled;
            prefsLoaded = true;
            SharedPreferences prefs = getPrefs();
            if (prefs != null) {
                prefs.edit().putBoolean(KEY_HIDE_PHONE, enabled).apply();
            }
        }
        notifyInterfaceRefresh();
    }

    public static String maskPhone(String phone) {
        if (phone == null || phone.isEmpty()) {
            return phone;
        }
        if (isHidePhoneNumberEnabled()) {
            return MASKED_PHONE;
        }
        return phone;
    }

    // ---- Copy+ (enhanced multi-message copy with timestamps, replies, media tags) ----
    public static boolean isCopyPlusEnabled() {
        ensurePrefsLoaded();
        return copyPlusEnabled;
    }

    public static void setCopyPlusEnabled(boolean enabled) {
        synchronized (LOCK) {
            copyPlusEnabled = enabled;
            prefsLoaded = true;
            SharedPreferences prefs = getPrefs();
            if (prefs != null) {
                prefs.edit().putBoolean(KEY_COPY_PLUS, enabled).apply();
            }
        }
    }

    private static boolean callBoolMethod(Object target, String methodName) {
        if (target == null) {
            return false;
        }
        try {
            Object res = target.getClass().getMethod(methodName).invoke(target);
            return res instanceof Boolean && (Boolean) res;
        } catch (Throwable ignore) {
            return false;
        }
    }

    private static long callLongMethod(Object target, String methodName) {
        if (target == null) {
            return 0L;
        }
        try {
            Object res = target.getClass().getMethod(methodName).invoke(target);
            if (res instanceof Number) {
                return ((Number) res).longValue();
            }
        } catch (Throwable ignore) {
        }
        return 0L;
    }

    private static int callIntMethod(Object target, String methodName) {
        if (target == null) {
            return 0;
        }
        try {
            Object res = target.getClass().getMethod(methodName).invoke(target);
            if (res instanceof Number) {
                return ((Number) res).intValue();
            }
        } catch (Throwable ignore) {
        }
        return 0;
    }

    private static Object getFieldSafe(Object target, String fieldName) {
        if (target == null) {
            return null;
        }
        try {
            return target.getClass().getField(fieldName).get(target);
        } catch (Throwable ignore) {
            return null;
        }
    }

    private static String getStringFieldSafe(Object target, String fieldName) {
        Object val = getFieldSafe(target, fieldName);
        return val instanceof String ? (String) val : null;
    }

    private static long getLongFieldSafe(Object target, String fieldName) {
        Object val = getFieldSafe(target, fieldName);
        return val instanceof Number ? ((Number) val).longValue() : 0L;
    }

    private static int getIntFieldSafe(Object target, String fieldName) {
        Object val = getFieldSafe(target, fieldName);
        return val instanceof Number ? ((Number) val).intValue() : 0;
    }

    /**
     * Returns localized bracketed media tag for Copy+ (e.g. "[Фото]", "[GIF]"), or null if plain text/webpage.
     */
    public static String getCopyPlusMediaTag(MessageObject msg) {
        if (msg == null) {
            return null;
        }
        if (callBoolMethod(msg, "isGif")) {
            return "[GIF]";
        }
        if (callBoolMethod(msg, "isRoundVideo")) {
            return "[Видеосообщение]";
        }
        if (callBoolMethod(msg, "isVoice")) {
            return "[Голосовое сообщение]";
        }
        if (callBoolMethod(msg, "isSticker") || callBoolMethod(msg, "isAnimatedSticker")) {
            return "[Стикер]";
        }
        if (callBoolMethod(msg, "isVideo")) {
            return "[Видео]";
        }
        if (callBoolMethod(msg, "isMusic")) {
            return "[Аудио]";
        }
        if (callBoolMethod(msg, "isPhoto")) {
            return "[Фото]";
        }

        Object media = msg.messageOwner != null ? getFieldSafe(msg.messageOwner, "media") : null;
        if (media != null) {
            String simple = media.getClass().getSimpleName();
            String lower = simple.toLowerCase(java.util.Locale.ROOT);
            if (lower.contains("mediaempty") || lower.contains("mediawebpage")) {
                return null;
            }
            if (lower.contains("mediaphoto")) {
                return "[Фото]";
            }
            if (lower.contains("mediadocument")) {
                Object doc = getFieldSafe(media, "document");
                Object attrs = doc != null ? getFieldSafe(doc, "attributes") : null;
                boolean animated = false;
                boolean sticker = false;
                boolean video = false;
                boolean round = false;
                boolean voice = false;
                boolean audio = false;
                if (attrs instanceof List) {
                    List<?> list = (List<?>) attrs;
                    for (int i = 0; i < list.size(); i++) {
                        Object a = list.get(i);
                        if (a == null) continue;
                        String an = a.getClass().getSimpleName().toLowerCase(java.util.Locale.ROOT);
                        if (an.contains("animated")) animated = true;
                        else if (an.contains("sticker")) sticker = true;
                        else if (an.contains("video")) {
                            video = true;
                            Object rv = getFieldSafe(a, "round_message");
                            if (rv instanceof Boolean && (Boolean) rv) round = true;
                        } else if (an.contains("audio")) {
                            Object vo = getFieldSafe(a, "voice");
                            if (vo instanceof Boolean && (Boolean) vo) voice = true;
                            else audio = true;
                        }
                    }
                }
                if (sticker) return "[Стикер]";
                if (animated) return "[GIF]";
                if (round) return "[Видеосообщение]";
                if (voice) return "[Голосовое сообщение]";
                if (video) return "[Видео]";
                if (audio) return "[Аудио]";
                return "[Файл]";
            }
            if (lower.contains("mediacontact")) {
                return "[Контакт]";
            }
            if (lower.contains("mediageolive")) {
                return "[Трансляция геопозиции]";
            }
            if (lower.contains("mediageo")) {
                return "[Геолокация]";
            }
            if (lower.contains("mediapoll")) {
                return "[Опрос]";
            }
            return "[Медиа]";
        }
        return null;
    }

    private static String getCopyPlusTextBody(MessageObject msg) {
        if (msg == null) {
            return "";
        }
        String raw = msg.messageOwner != null ? getStringFieldSafe(msg.messageOwner, "message") : null;
        if (raw != null && !raw.trim().isEmpty()) {
            return raw.trim();
        }
        Object mt = getFieldSafe(msg, "messageText");
        if (mt != null) {
            String s = mt.toString().trim();
            if (!s.isEmpty() && getCopyPlusMediaTag(msg) == null) {
                return s;
            }
        }
        return "";
    }

    private static String formatUserOrChatName(Object obj) {
        if (obj == null) {
            return "";
        }
        String title = getStringFieldSafe(obj, "title");
        if (title != null && !title.trim().isEmpty()) {
            return title.trim();
        }
        String first = getStringFieldSafe(obj, "first_name");
        String last = getStringFieldSafe(obj, "last_name");
        StringBuilder sb = new StringBuilder();
        if (first != null && !first.trim().isEmpty()) {
            sb.append(first.trim());
        }
        if (last != null && !last.trim().isEmpty()) {
            if (sb.length() > 0) sb.append(' ');
            sb.append(last.trim());
        }
        if (sb.length() > 0) {
            return sb.toString();
        }
        String username = getStringFieldSafe(obj, "username");
        return username != null && !username.trim().isEmpty() ? username.trim() : "";
    }

    private static Object getMessagesControllerEntity(int account, String methodName, long id) {
        try {
            Class<?> mcClass = Class.forName("org.telegram.messenger.MessagesController");
            Object mc = mcClass.getMethod("getInstance", int.class).invoke(null, account);
            if (mc != null) {
                return mcClass.getMethod(methodName, Long.class).invoke(mc, Long.valueOf(id));
            }
        } catch (Throwable ignore) {
        }
        return null;
    }

    private static String getSenderKeySafe(MessageObject msg) {
        if (msg == null) {
            return "";
        }
        if (msg.messageOwner != null) {
            Object fromId = getFieldSafe(msg.messageOwner, "from_id");
            if (fromId != null) {
                long uid = getLongFieldSafe(fromId, "user_id");
                if (uid != 0L) return "u:" + uid;
                long cid = getLongFieldSafe(fromId, "chat_id");
                if (cid != 0L) return "c:" + cid;
                long chid = getLongFieldSafe(fromId, "channel_id");
                if (chid != 0L) return "ch:" + chid;
            }
            String postAuthor = getStringFieldSafe(msg.messageOwner, "post_author");
            if (postAuthor != null && !postAuthor.trim().isEmpty()) {
                return "pa:" + postAuthor.trim();
            }
        }
        long fc = callLongMethod(msg, "getFromChatId");
        if (fc != 0L) {
            return "fc:" + fc;
        }
        if (callBoolMethod(msg, "isOutOwner")) {
            return "out";
        }
        return "dlg:" + msg.getDialogId();
    }

    private static String getSenderNameSafe(int account, MessageObject msg) {
        if (msg == null) {
            return "";
        }
        if (msg.messageOwner != null) {
            String postAuthor = getStringFieldSafe(msg.messageOwner, "post_author");
            if (postAuthor != null && !postAuthor.trim().isEmpty()) {
                return postAuthor.trim();
            }
            Object fromId = getFieldSafe(msg.messageOwner, "from_id");
            if (fromId != null) {
                long uid = getLongFieldSafe(fromId, "user_id");
                if (uid != 0L) {
                    String n = formatUserOrChatName(getMessagesControllerEntity(account, "getUser", uid));
                    if (!n.isEmpty()) return n;
                }
                long cid = getLongFieldSafe(fromId, "chat_id");
                if (cid != 0L) {
                    String n = formatUserOrChatName(getMessagesControllerEntity(account, "getChat", cid));
                    if (!n.isEmpty()) return n;
                }
                long chid = getLongFieldSafe(fromId, "channel_id");
                if (chid != 0L) {
                    String n = formatUserOrChatName(getMessagesControllerEntity(account, "getChat", chid));
                    if (!n.isEmpty()) return n;
                }
            }
        }
        long fc = callLongMethod(msg, "getFromChatId");
        if (fc > 0L) {
            String n = formatUserOrChatName(getMessagesControllerEntity(account, "getUser", fc));
            if (!n.isEmpty()) return n;
        } else if (fc < 0L) {
            String n = formatUserOrChatName(getMessagesControllerEntity(account, "getChat", -fc));
            if (!n.isEmpty()) return n;
        }
        if (callBoolMethod(msg, "isOutOwner")) {
            try {
                Object user = UserConfig.getInstance(account).getClass().getMethod("getCurrentUser").invoke(UserConfig.getInstance(account));
                String n = formatUserOrChatName(user);
                if (!n.isEmpty()) return n;
            } catch (Throwable ignore) {
            }
            return "Вы";
        }
        long dlg = msg.getDialogId();
        if (dlg > 0L) {
            String n = formatUserOrChatName(getMessagesControllerEntity(account, "getUser", dlg));
            if (!n.isEmpty()) return n;
        } else if (dlg < 0L) {
            String n = formatUserOrChatName(getMessagesControllerEntity(account, "getChat", -dlg));
            if (!n.isEmpty()) return n;
        }
        return "";
    }

    private static int getReplyMsgIdSafe(MessageObject msg) {
        if (msg == null) {
            return 0;
        }
        int rid = callIntMethod(msg, "getReplyMsgId");
        if (rid != 0) {
            return rid;
        }
        if (msg.messageOwner != null) {
            Object rh = getFieldSafe(msg.messageOwner, "reply_to");
            if (rh != null) {
                return getIntFieldSafe(rh, "reply_to_msg_id");
            }
        }
        return 0;
    }

    private static MessageObject getReplyTargetSafe(MessageObject msg, HashMap<Integer, MessageObject> byId) {
        Object direct = getFieldSafe(msg, "replyMessageObject");
        if (direct instanceof MessageObject) {
            return (MessageObject) direct;
        }
        int rid = getReplyMsgIdSafe(msg);
        if (rid != 0 && byId != null) {
            return byId.get(rid);
        }
        return null;
    }

    private static String truncateReplyPreview(String text, int maxLen) {
        if (text == null) {
            return "";
        }
        String single = text.replace('\n', ' ').replace('\r', ' ').replaceAll("\\s+", " ").trim();
        if (single.length() <= maxLen) {
            return single;
        }
        return single.substring(0, maxLen) + "...";
    }

    private static String formatTimestampHm(MessageObject msg) {
        long dateSec = msg != null && msg.messageOwner != null ? getLongFieldSafe(msg.messageOwner, "date") : 0L;
        if (dateSec <= 0L) {
            return "--:--";
        }
        java.text.SimpleDateFormat sdf = new java.text.SimpleDateFormat("HH:mm", java.util.Locale.getDefault());
        return sdf.format(new java.util.Date(dateSec * 1000L));
    }

    /**
     * Format selected messages with timestamps, grouped sender names, reply snippets, and media tags.
     */
    public static String formatCopyPlus(int account, List<MessageObject> selectedMessages, List<MessageObject> contextMessages) {
        if (selectedMessages == null || selectedMessages.isEmpty()) {
            return "";
        }
        HashMap<Integer, MessageObject> byId = new HashMap<>();
        if (contextMessages != null) {
            for (int i = 0; i < contextMessages.size(); i++) {
                MessageObject cm = contextMessages.get(i);
                if (cm != null) {
                    byId.put(cm.getId(), cm);
                }
            }
        }
        HashMap<Integer, MessageObject> uniqueSelected = new HashMap<>();
        for (int i = 0; i < selectedMessages.size(); i++) {
            MessageObject sm = selectedMessages.get(i);
            if (sm != null) {
                uniqueSelected.put(sm.getId(), sm);
                byId.put(sm.getId(), sm);
            }
        }
        ArrayList<MessageObject> ordered = new ArrayList<>(uniqueSelected.values());
        java.util.Collections.sort(ordered, (a, b) -> {
            long da = a.messageOwner != null ? getLongFieldSafe(a.messageOwner, "date") : 0L;
            long db = b.messageOwner != null ? getLongFieldSafe(b.messageOwner, "date") : 0L;
            if (da != db) {
                return Long.compare(da, db);
            }
            return Integer.compare(a.getId(), b.getId());
        });

        StringBuilder out = new StringBuilder();
        String prevSenderKey = null;
        for (int i = 0; i < ordered.size(); i++) {
            MessageObject msg = ordered.get(i);
            String ts = formatTimestampHm(msg);
            String senderKey = getSenderKeySafe(msg);
            String senderName = getSenderNameSafe(account, msg);
            if (senderName.isEmpty()) {
                senderName = "Пользователь";
            }

            int replyId = getReplyMsgIdSafe(msg);
            MessageObject replyTarget = replyId != 0 ? getReplyTargetSafe(msg, byId) : null;
            boolean hasReply = replyId != 0 || replyTarget != null;

            String mediaTag = getCopyPlusMediaTag(msg);
            String bodyText = getCopyPlusTextBody(msg);
            StringBuilder body = new StringBuilder();
            if (mediaTag != null) {
                body.append(mediaTag);
                if (!bodyText.isEmpty()) {
                    body.append('\n').append(bodyText);
                }
            } else {
                body.append(bodyText);
            }

            if (out.length() > 0) {
                out.append("\n\n");
            }

            boolean showHeader = (prevSenderKey == null) || !senderKey.equals(prevSenderKey) || hasReply;
            if (showHeader) {
                out.append('[').append(ts).append("] ").append(senderName);
                if (hasReply) {
                    String replyAuthor = replyTarget != null ? getSenderNameSafe(account, replyTarget) : "";
                    String replyRaw = replyTarget != null ? getCopyPlusTextBody(replyTarget) : "";
                    if (replyRaw.isEmpty() && replyTarget != null) {
                        String rtMedia = getCopyPlusMediaTag(replyTarget);
                        replyRaw = rtMedia != null ? rtMedia : "";
                    }
                    String replyPreview = truncateReplyPreview(replyRaw, 15);
                    if (!replyAuthor.isEmpty() && !replyPreview.isEmpty()) {
                        out.append(" (ответ ").append(replyAuthor).append(": ").append(replyPreview).append(')');
                    } else if (!replyPreview.isEmpty()) {
                        out.append(" (ответ: ").append(replyPreview).append(')');
                    } else if (!replyAuthor.isEmpty()) {
                        out.append(" (ответ ").append(replyAuthor).append(')');
                    } else {
                        out.append(" (ответ)");
                    }
                    out.append('\n');
                } else {
                    out.append(":\n");
                }
                out.append(body);
            } else {
                out.append('[').append(ts).append("] ").append(body);
            }
            prevSenderKey = senderKey;
        }
        return out.toString();
    }

    private static void collectFromContainer(Object container, HashMap<Integer, MessageObject> lookup, List<MessageObject> out) {
        if (container == null) {
            return;
        }
        if (container.getClass().isArray()) {
            int len = java.lang.reflect.Array.getLength(container);
            for (int i = 0; i < len; i++) {
                collectFromContainer(java.lang.reflect.Array.get(container, i), lookup, out);
            }
            return;
        }
        if (container instanceof android.util.SparseArray) {
            android.util.SparseArray<?> sa = (android.util.SparseArray<?>) container;
            for (int i = 0; i < sa.size(); i++) {
                Object val = sa.valueAt(i);
                if (val instanceof MessageObject) {
                    out.add((MessageObject) val);
                } else if (val instanceof Integer && lookup != null) {
                    MessageObject found = lookup.get((Integer) val);
                    if (found != null) out.add(found);
                }
            }
            return;
        }
        if (container instanceof List) {
            List<?> list = (List<?>) container;
            for (int i = 0; i < list.size(); i++) {
                Object val = list.get(i);
                if (val instanceof MessageObject) {
                    out.add((MessageObject) val);
                } else if (val instanceof Integer && lookup != null) {
                    MessageObject found = lookup.get((Integer) val);
                    if (found != null) out.add(found);
                }
            }
            return;
        }
        if (container instanceof java.util.Map) {
            java.util.Map<?, ?> map = (java.util.Map<?, ?>) container;
            for (Object val : map.values()) {
                if (val instanceof MessageObject) {
                    out.add((MessageObject) val);
                } else if (val instanceof Integer && lookup != null) {
                    MessageObject found = lookup.get((Integer) val);
                    if (found != null) out.add(found);
                }
            }
        }
    }

    /**
     * Intercepts multi-message copy when Copy+ is enabled.
     * Returns true if clipboard was populated with Copy+ output (caller should return/break).
     */
    public static boolean tryCopyPlus(int account, Object selectedIdsObj, Object messagesDictObj, Object messagesListObj, Runnable clearSelectionAction) {
        if (!isCopyPlusEnabled()) {
            return false;
        }
        try {
            ArrayList<MessageObject> contextMsgs = new ArrayList<>();
            collectFromContainer(messagesDictObj, null, contextMsgs);
            collectFromContainer(messagesListObj, null, contextMsgs);
            HashMap<Integer, MessageObject> lookup = new HashMap<>();
            for (int i = 0; i < contextMsgs.size(); i++) {
                MessageObject cm = contextMsgs.get(i);
                if (cm != null) {
                    lookup.put(cm.getId(), cm);
                }
            }

            ArrayList<MessageObject> rawSelected = new ArrayList<>();
            collectFromContainer(selectedIdsObj, lookup, rawSelected);
            HashMap<Integer, MessageObject> unique = new HashMap<>();
            for (int i = 0; i < rawSelected.size(); i++) {
                MessageObject sm = rawSelected.get(i);
                if (sm != null) {
                    unique.put(sm.getId(), sm);
                }
            }
            if (unique.isEmpty()) {
                return false;
            }
            ArrayList<MessageObject> selected = new ArrayList<>(unique.values());
            if (selected.size() == 1) {
                MessageObject only = selected.get(0);
                boolean hasSpecial = getCopyPlusMediaTag(only) != null || getReplyMsgIdSafe(only) != 0 || getFieldSafe(only, "replyMessageObject") instanceof MessageObject;
                if (!hasSpecial) {
                    return false;
                }
            }

            String formatted = formatCopyPlus(account, selected, contextMsgs);
            if (formatted == null || formatted.trim().isEmpty()) {
                return false;
            }

            Context ctx = ApplicationLoader.applicationContext;
            if (ctx != null) {
                android.content.ClipboardManager cm = (android.content.ClipboardManager) ctx.getSystemService(Context.CLIPBOARD_SERVICE);
                if (cm != null) {
                    cm.setPrimaryClip(android.content.ClipData.newPlainText("HaikuGram", formatted));
                }
                android.widget.Toast.makeText(ctx, "Скопировано (Копировать+)", android.widget.Toast.LENGTH_SHORT).show();
            }
            if (clearSelectionAction != null) {
                try {
                    clearSelectionAction.run();
                } catch (Throwable ignore) {
                }
            }
            return true;
        } catch (Throwable ignore) {
            return false;
        }
    }

    public static void openExternalLink(Context context, String primaryUrl, String fallbackUrl) {
        if (context == null || primaryUrl == null) {
            return;
        }
        try {
            android.content.Intent intent = new android.content.Intent(android.content.Intent.ACTION_VIEW, android.net.Uri.parse(primaryUrl));
            intent.addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK);
            context.startActivity(intent);
            return;
        } catch (Throwable ignore) {
        }
        if (fallbackUrl != null && !fallbackUrl.isEmpty()) {
            try {
                android.content.Intent fb = new android.content.Intent(android.content.Intent.ACTION_VIEW, android.net.Uri.parse(fallbackUrl));
                fb.addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK);
                context.startActivity(fb);
            } catch (Throwable ignore) {
            }
        }
    }

    private static int safeAccount(int account) {
        if (account < 0 || account >= DELETED_CACHE.length) {
            return 0;
        }
        return account;
    }

    public static void ensureTable(SQLiteDatabase database, int account) {
        if (database == null) {
            return;
        }
        int acc = safeAccount(account);
        try {
            database.executeFast(
                "CREATE TABLE IF NOT EXISTS " + TABLE_DELETED + " (" +
                    "uid INTEGER NOT NULL, " +
                    "mid INTEGER NOT NULL, " +
                    "deleted_at INTEGER NOT NULL, " +
                    "PRIMARY KEY (uid, mid)" +
                ")"
            ).stepThis().dispose();
            database.executeFast(
                "CREATE TABLE IF NOT EXISTS " + TABLE_LOCAL_EMOJI + " (" +
                    "uid INTEGER NOT NULL, " +
                    "mid INTEGER NOT NULL, " +
                    "entities_json TEXT NOT NULL, " +
                    "PRIMARY KEY (uid, mid)" +
                ")"
            ).stepThis().dispose();
            synchronized (LOCK) {
                TABLE_READY[acc] = true;
            }
            preloadAll(database, acc);
        } catch (Throwable e) {
            FileLog.e(e);
        }
    }

    public static void preloadAll(SQLiteDatabase database, int account) {
        if (database == null) {
            return;
        }
        int acc = safeAccount(account);
        SQLiteCursor cursor = null;
        try {
            cursor = database.queryFinalized("SELECT uid, mid FROM " + TABLE_DELETED);
            LongSparseArray<Set<Integer>> loadedDeleted = new LongSparseArray<>();
            while (cursor.next()) {
                long uid = cursor.longValue(0);
                int mid = cursor.intValue(1);
                Set<Integer> set = loadedDeleted.get(uid);
                if (set == null) {
                    set = new HashSet<>();
                    loadedDeleted.put(uid, set);
                }
                set.add(mid);
            }
            synchronized (LOCK) {
                DELETED_CACHE[acc] = loadedDeleted;
            }
        } catch (Throwable e) {
            FileLog.e(e);
        } finally {
            if (cursor != null) {
                cursor.dispose();
            }
        }

        SQLiteCursor emojiCursor = null;
        try {
            emojiCursor = database.queryFinalized("SELECT uid, mid, entities_json FROM " + TABLE_LOCAL_EMOJI);
            LongSparseArray<HashMap<Integer, String>> loadedEmoji = new LongSparseArray<>();
            while (emojiCursor.next()) {
                long uid = emojiCursor.longValue(0);
                int mid = emojiCursor.intValue(1);
                String json = emojiCursor.stringValue(2);
                if (json == null || json.isEmpty()) continue;
                HashMap<Integer, String> map = loadedEmoji.get(uid);
                if (map == null) {
                    map = new HashMap<>();
                    loadedEmoji.put(uid, map);
                }
                map.put(mid, json);
            }
            synchronized (LOCK) {
                EMOJI_CACHE[acc] = loadedEmoji;
            }
        } catch (Throwable e) {
            FileLog.e(e);
        } finally {
            if (emojiCursor != null) {
                emojiCursor.dispose();
            }
        }
    }

    public static void recordDeleted(SQLiteDatabase database, int account, long dialogId, List<Integer> mids) {
        if (mids == null || mids.isEmpty()) {
            return;
        }
        int acc = safeAccount(account);
        long now = System.currentTimeMillis();

        synchronized (LOCK) {
            LongSparseArray<Set<Integer>> accMap = DELETED_CACHE[acc];
            if (accMap == null) {
                accMap = new LongSparseArray<>();
                DELETED_CACHE[acc] = accMap;
            }
            Set<Integer> set = accMap.get(dialogId);
            if (set == null) {
                set = new HashSet<>();
                accMap.put(dialogId, set);
            }
            for (int i = 0; i < mids.size(); i++) {
                Integer id = mids.get(i);
                if (id != null) {
                    set.add(id);
                }
            }
        }

        if (database == null) {
            return;
        }
        SQLitePreparedStatement state = null;
        try {
            if (!TABLE_READY[acc]) {
                ensureTable(database, acc);
            }
            state = database.executeFast(
                "INSERT OR REPLACE INTO " + TABLE_DELETED + " (uid, mid, deleted_at) VALUES (?, ?, ?)"
            );
            for (int i = 0; i < mids.size(); i++) {
                Integer id = mids.get(i);
                if (id == null) continue;
                state.requery();
                state.bindLong(1, dialogId);
                state.bindInteger(2, id);
                state.bindLong(3, now);
                state.step();
            }
        } catch (Throwable e) {
            FileLog.e(e);
        } finally {
            if (state != null) {
                state.dispose();
            }
        }
    }

    public static void recordDeletedAsync(final int account, final long dialogId, final List<Integer> mids) {
        if (mids == null || mids.isEmpty()) {
            return;
        }
        final int acc = safeAccount(account);
        final ArrayList<Integer> copy = new ArrayList<>(mids);
        // Update in-memory cache immediately for instant redraw
        recordDeleted(null, acc, dialogId, copy);
        try {
            final MessagesStorage storage = MessagesStorage.getInstance(acc);
            storage.getStorageQueue().postRunnable(() -> {
                try {
                    recordDeleted(storage.getDatabase(), acc, dialogId, copy);
                } catch (Throwable ignore) {
                }
            });
        } catch (Throwable ignore) {
        }
    }

    public static boolean isDeleted(int account, long dialogId, int messageId) {
        int acc = safeAccount(account);
        synchronized (LOCK) {
            LongSparseArray<Set<Integer>> accMap = DELETED_CACHE[acc];
            if (accMap == null) {
                return false;
            }
            Set<Integer> set = accMap.get(dialogId);
            return set != null && set.contains(messageId);
        }
    }

    // ---- Local custom emoji persistence ----
    private static String serializeCustomEmoji(List<TLRPC.MessageEntity> entities) {
        if (entities == null || entities.isEmpty()) {
            return null;
        }
        try {
            JSONArray arr = new JSONArray();
            for (int i = 0; i < entities.size(); i++) {
                TLRPC.MessageEntity e = entities.get(i);
                if (e instanceof TLRPC.TL_messageEntityCustomEmoji) {
                    TLRPC.TL_messageEntityCustomEmoji ce = (TLRPC.TL_messageEntityCustomEmoji) e;
                    JSONObject obj = new JSONObject();
                    obj.put("o", ce.offset);
                    obj.put("l", ce.length);
                    obj.put("d", ce.document_id);
                    arr.put(obj);
                }
            }
            return arr.length() > 0 ? arr.toString() : null;
        } catch (Throwable e) {
            FileLog.e(e);
            return null;
        }
    }

    private static ArrayList<TLRPC.TL_messageEntityCustomEmoji> parseCustomEmoji(String json) {
        ArrayList<TLRPC.TL_messageEntityCustomEmoji> result = new ArrayList<>();
        if (json == null || json.isEmpty()) {
            return result;
        }
        try {
            JSONArray arr = new JSONArray(json);
            for (int i = 0; i < arr.length(); i++) {
                JSONObject obj = arr.getJSONObject(i);
                TLRPC.TL_messageEntityCustomEmoji ce = new TLRPC.TL_messageEntityCustomEmoji();
                ce.offset = obj.getInt("o");
                ce.length = obj.getInt("l");
                ce.document_id = obj.getLong("d");
                result.add(ce);
            }
        } catch (Throwable e) {
            FileLog.e(e);
        }
        return result;
    }

    public static void capturePendingCustomEmoji(int account, long dialogId, String text, List<TLRPC.MessageEntity> entities) {
        if (!isLocalPremiumEnabled() || text == null || entities == null || entities.isEmpty()) {
            return;
        }
        String json = serializeCustomEmoji(entities);
        if (json == null) {
            return;
        }
        String key = safeAccount(account) + ":" + dialogId + ":" + text;
        synchronized (LOCK) {
            if (PENDING_EMOJI.size() > 256) {
                PENDING_EMOJI.clear();
            }
            PENDING_EMOJI.put(key, json);
        }
    }

    public static void restoreLocalCustomEmoji(int account, long dialogId, TLRPC.Message message) {
        if (message == null || !message.out || !isLocalPremiumEnabled()) {
            return;
        }
        int acc = safeAccount(account);
        String json = null;
        boolean persist = false;

        synchronized (LOCK) {
            LongSparseArray<HashMap<Integer, String>> accMap = EMOJI_CACHE[acc];
            if (accMap != null) {
                HashMap<Integer, String> map = accMap.get(dialogId);
                if (map != null) {
                    json = map.get(message.id);
                }
            }
            if (json == null && message.message != null) {
                String pendingKey = acc + ":" + dialogId + ":" + message.message;
                String pending = PENDING_EMOJI.get(pendingKey);
                if (pending != null) {
                    json = pending;
                    if (message.id > 0) {
                        PENDING_EMOJI.remove(pendingKey);
                        if (accMap == null) {
                            accMap = new LongSparseArray<>();
                            EMOJI_CACHE[acc] = accMap;
                        }
                        HashMap<Integer, String> map = accMap.get(dialogId);
                        if (map == null) {
                            map = new HashMap<>();
                            accMap.put(dialogId, map);
                        }
                        map.put(message.id, json);
                        persist = true;
                    }
                }
            }
        }

        if (json == null) {
            return;
        }

        if (message.entities == null) {
            message.entities = new ArrayList<>();
        }
        boolean hasCustom = false;
        for (int i = 0; i < message.entities.size(); i++) {
            if (message.entities.get(i) instanceof TLRPC.TL_messageEntityCustomEmoji) {
                hasCustom = true;
                break;
            }
        }
        if (!hasCustom) {
            ArrayList<TLRPC.TL_messageEntityCustomEmoji> restored = parseCustomEmoji(json);
            if (!restored.isEmpty()) {
                message.entities.addAll(restored);
            }
        }

        if (persist && message.id > 0) {
            final int msgId = message.id;
            final String saveJson = json;
            try {
                MessagesStorage storage = MessagesStorage.getInstance(acc);
                storage.getStorageQueue().postRunnable(() -> {
                    SQLitePreparedStatement state = null;
                    try {
                        SQLiteDatabase db = storage.getDatabase();
                        if (db == null) return;
                        state = db.executeFast(
                            "INSERT OR REPLACE INTO " + TABLE_LOCAL_EMOJI + " (uid, mid, entities_json) VALUES (?, ?, ?)"
                        );
                        state.requery();
                        state.bindLong(1, dialogId);
                        state.bindInteger(2, msgId);
                        state.bindString(3, saveJson);
                        state.step();
                    } catch (Throwable e) {
                        FileLog.e(e);
                    } finally {
                        if (state != null) {
                            state.dispose();
                        }
                    }
                });
            } catch (Throwable ignore) {
            }
        }
    }

    // ---- Zalgo Filter & Translation Engine (Google / Yandex / Microsoft) ----
    public static final String[][] TELEGRAM_LANGUAGES = new String[][]{
        {"en", "Английский (English)"},
        {"ru", "Русский (Русский)"},
        {"be", "Белорусский (Беларуская)"},
        {"uk", "Украинский (Українська)"},
        {"kk", "Казахский (Қазақша)"},
        {"uz", "Узбекский (Oʻzbek)"},
        {"az", "Азербайджанский (Azərbaycan)"},
        {"hy", "Армянский (Հայերեն)"},
        {"ka", "Грузинский (ქართული)"},
        {"de", "Немецкий (Deutsch)"},
        {"fr", "Французский (Français)"},
        {"es", "Испанский (Español)"},
        {"it", "Итальянский (Italiano)"},
        {"pt", "Португальский (Português)"},
        {"nl", "Нидерландский (Nederlands)"},
        {"pl", "Польский (Polski)"},
        {"cs", "Чешский (Čeština)"},
        {"sk", "Словацкий (Slovenčina)"},
        {"sl", "Словенский (Slovenščina)"},
        {"hr", "Хорватский (Hrvatski)"},
        {"sr", "Сербский (Српски)"},
        {"bg", "Болгарский (Български)"},
        {"ro", "Румынский (Română)"},
        {"hu", "Венгерский (Magyar)"},
        {"el", "Греческий (Ελληνικά)"},
        {"tr", "Турецкий (Türkçe)"},
        {"ar", "Арабский (العربية)"},
        {"fa", "Персидский (فارسی)"},
        {"he", "Иврит (עברית)"},
        {"hi", "Хинди (हिन्दी)"},
        {"bn", "Бенгальский (বাংলা)"},
        {"ur", "Урду (اردو)"},
        {"ta", "Тамильский (தமிழ்)"},
        {"te", "Телугу (తెలుగు)"},
        {"ml", "Малаялам (മലയാളം)"},
        {"th", "Тайский (ไทย)"},
        {"vi", "Вьетнамский (Tiếng Việt)"},
        {"id", "Индонезийский (Bahasa Indonesia)"},
        {"ms", "Малайский (Bahasa Melayu)"},
        {"tl", "Филиппинский (Filipino)"},
        {"zh-CN", "Китайский упр. (简体中文)"},
        {"zh-TW", "Китайский трад. (繁體中文)"},
        {"ja", "Японский (日本語)"},
        {"ko", "Корейский (한국어)"},
        {"sv", "Шведский (Svenska)"},
        {"da", "Датский (Dansk)"},
        {"no", "Норвежский (Norsk)"},
        {"fi", "Финский (Suomi)"},
        {"et", "Эстонский (Eesti)"},
        {"lv", "Латышский (Latviešu)"},
        {"lt", "Литовский (Lietuvių)"},
        {"ca", "Каталанский (Català)"},
        {"eu", "Баскский (Euskara)"},
        {"gl", "Галисийский (Galego)"},
        {"sq", "Албанский (Shqip)"},
        {"mk", "Македонский (Македонски)"},
        {"bs", "Боснийский (Bosanski)"},
        {"is", "Исландский (Íslenska)"},
        {"ga", "Ирландский (Gaeilge)"},
        {"cy", "Валлийский (Cymraeg)"},
        {"mt", "Мальтийский (Malti)"},
        {"sw", "Суахили (Kiswahili)"},
        {"af", "Африкаанс (Afrikaans)"},
        {"am", "Амхарский (አማርኛ)"},
        {"mn", "Монгольский (Монгол)"},
        {"ky", "Киргизский (Кыргызча)"},
        {"tg", "Таджикский (Тоҷикӣ)"},
        {"tk", "Туркменский (Türkmen)"},
        {"ne", "Непальский (नेपाली)"},
        {"si", "Сингальский (සිංහල)"},
        {"km", "Кхмерский (ខ្មែរ)"},
        {"lo", "Лаосский (ລາວ)"},
        {"my", "Бирманский (မြန်မာ)"},
        {"eo", "Эсперанто (Esperanto)"},
        {"la", "Латинский (Latina)"}
    };

    private static final java.util.concurrent.ExecutorService TRANSLATE_EXEC =
        java.util.concurrent.Executors.newFixedThreadPool(2);
    private static final Map<String, String> TRANSLATE_CACHE =
        Collections.synchronizedMap(new java.util.LinkedHashMap<String, String>(128, 0.75f, true) {
            @Override
            protected boolean removeEldestEntry(Map.Entry<String, String> eldest) {
                return size() > 256;
            }
        });
    private static final Map<String, CharSequence> ORIGINAL_MSG_TEXTS =
        Collections.synchronizedMap(new HashMap<String, CharSequence>());
    private static final Set<String> TRANSLATED_MSG_KEYS =
        Collections.synchronizedSet(new HashSet<String>());
    private static final Set<String> INFLIGHT_TRANSLATE_KEYS =
        Collections.synchronizedSet(new HashSet<String>());
    private static final Set<String> SKIPPED_AUTO_KEYS =
        Collections.synchronizedSet(new HashSet<String>());
    private static volatile String cachedEdgeToken;
    private static volatile long cachedEdgeTokenTime;

    private static Set<String> parseSkipLangs(String raw) {
        Set<String> set = new HashSet<>();
        if (raw != null && !raw.trim().isEmpty()) {
            for (String part : raw.split(",")) {
                String c = part.trim();
                if (!c.isEmpty()) {
                    set.add(c);
                }
            }
        }
        return set;
    }

    public static boolean isZalgoFilterEnabled() {
        ensurePrefsLoaded();
        return zalgoFilterEnabled;
    }

    public static void setZalgoFilterEnabled(boolean enabled) {
        synchronized (LOCK) {
            zalgoFilterEnabled = enabled;
            prefsLoaded = true;
            SharedPreferences prefs = getPrefs();
            if (prefs != null) {
                prefs.edit().putBoolean(KEY_ZALGO_FILTER, enabled).apply();
            }
        }
    }

    private static boolean isZalgoMark(char c) {
        int type = Character.getType(c);
        return type == Character.NON_SPACING_MARK
            || type == Character.ENCLOSING_MARK
            || (c >= 0x0300 && c <= 0x036F)
            || (c >= 0x1AB0 && c <= 0x1AFF)
            || (c >= 0x1DC0 && c <= 0x1DFF)
            || (c >= 0x20D0 && c <= 0x20FF)
            || (c >= 0xFE20 && c <= 0xFE2F)
            || (c >= 0x0483 && c <= 0x0489);
    }

    public static String stripZalgo(String input) {
        if (input == null || input.length() < 3) {
            return input;
        }
        StringBuilder sb = null;
        int runMarks = 0;
        int runZwf = 0;
        for (int i = 0; i < input.length(); i++) {
            char c = input.charAt(i);
            boolean drop = false;
            if (isZalgoMark(c)) {
                runMarks++;
                if (runMarks > 2) {
                    drop = true;
                }
            } else if (c == '\u200B' || c == '\u200C' || c == '\u200E' || c == '\u200F') {
                runZwf++;
                if (runZwf > 2) {
                    drop = true;
                }
            } else {
                runMarks = 0;
                runZwf = 0;
            }
            if (drop) {
                if (sb == null) {
                    sb = new StringBuilder(input.length());
                    sb.append(input, 0, i);
                }
            } else if (sb != null) {
                sb.append(c);
            }
        }
        return sb != null ? sb.toString() : input;
    }

    public static CharSequence stripZalgoCharSequence(CharSequence input) {
        if (!isZalgoFilterEnabled() || input == null || input.length() < 3) {
            return input;
        }
        String orig = input.toString();
        String clean = stripZalgo(orig);
        return clean.equals(orig) ? input : clean;
    }

    public static boolean isTranslateButtonEnabled() {
        ensurePrefsLoaded();
        return translateButtonEnabled;
    }

    public static void setTranslateButtonEnabled(boolean enabled) {
        synchronized (LOCK) {
            translateButtonEnabled = enabled;
            prefsLoaded = true;
            SharedPreferences prefs = getPrefs();
            if (prefs != null) {
                prefs.edit().putBoolean(KEY_TRANSLATE_BUTTON, enabled).apply();
            }
        }
    }

    public static boolean isTranslateWholeChatEnabled() {
        ensurePrefsLoaded();
        return translateWholeChatEnabled;
    }

    public static void setTranslateWholeChatEnabled(boolean enabled) {
        synchronized (LOCK) {
            translateWholeChatEnabled = enabled;
            prefsLoaded = true;
            SharedPreferences prefs = getPrefs();
            if (prefs != null) {
                prefs.edit().putBoolean(KEY_TRANSLATE_WHOLE_CHAT, enabled).apply();
            }
        }
    }

    public static String getTranslateProvider() {
        ensurePrefsLoaded();
        return translateProvider != null ? translateProvider : TRANSLATE_PROVIDER_GOOGLE;
    }

    public static void setTranslateProvider(String provider) {
        String norm = TRANSLATE_PROVIDER_GOOGLE;
        if (TRANSLATE_PROVIDER_YANDEX.equals(provider)) {
            norm = TRANSLATE_PROVIDER_YANDEX;
        } else if (TRANSLATE_PROVIDER_MICROSOFT.equals(provider)) {
            norm = TRANSLATE_PROVIDER_MICROSOFT;
        }
        synchronized (LOCK) {
            translateProvider = norm;
            prefsLoaded = true;
            SharedPreferences prefs = getPrefs();
            if (prefs != null) {
                prefs.edit().putString(KEY_TRANSLATE_PROVIDER, norm).apply();
            }
        }
    }

    public static int getTranslateProviderIndex() {
        String p = getTranslateProvider();
        if (TRANSLATE_PROVIDER_YANDEX.equals(p)) return 1;
        if (TRANSLATE_PROVIDER_MICROSOFT.equals(p)) return 2;
        return 0;
    }

    public static String getTranslateProviderLabel() {
        String p = getTranslateProvider();
        if (TRANSLATE_PROVIDER_YANDEX.equals(p)) return "Yandex";
        if (TRANSLATE_PROVIDER_MICROSOFT.equals(p)) return "Microsoft";
        return "Google";
    }

    public static String getTranslateTargetLang() {
        ensurePrefsLoaded();
        return translateTargetLang != null && !translateTargetLang.isEmpty() ? translateTargetLang : TRANSLATE_LANG_APP;
    }

    public static void setTranslateTargetLang(String code) {
        String norm = (code == null || code.trim().isEmpty()) ? TRANSLATE_LANG_APP : code.trim();
        synchronized (LOCK) {
            translateTargetLang = norm;
            prefsLoaded = true;
            SharedPreferences prefs = getPrefs();
            if (prefs != null) {
                prefs.edit().putString(KEY_TRANSLATE_TARGET_LANG, norm).apply();
            }
        }
    }

    public static String resolveEffectiveTargetLang() {
        String code = getTranslateTargetLang();
        if (!TRANSLATE_LANG_APP.equals(code)) {
            return code;
        }
        try {
            String lang = Locale.getDefault().getLanguage();
            if (lang != null && !lang.isEmpty()) {
                return lang;
            }
        } catch (Throwable ignore) {
        }
        return "ru";
    }

    public static String getLanguageName(String code) {
        if (TRANSLATE_LANG_APP.equals(code)) {
            return "Язык приложения";
        }
        for (String[] pair : TELEGRAM_LANGUAGES) {
            if (pair[0].equalsIgnoreCase(code)) {
                int idx = pair[1].indexOf(" (");
                return idx > 0 ? pair[1].substring(0, idx) : pair[1];
            }
        }
        return code != null ? code : "Русский";
    }

    public static Set<String> getTranslateSkipLangs() {
        ensurePrefsLoaded();
        if (translateSkipLangs == null) {
            Set<String> def = new HashSet<>();
            def.add("ru");
            return def;
        }
        return new HashSet<>(translateSkipLangs);
    }

    public static void toggleTranslateSkipLang(String code) {
        if (code == null || code.trim().isEmpty()) {
            return;
        }
        String norm = code.trim();
        synchronized (LOCK) {
            ensurePrefsLoaded();
            if (translateSkipLangs == null) {
                translateSkipLangs = new HashSet<>();
                translateSkipLangs.add("ru");
            }
            if (translateSkipLangs.contains(norm)) {
                translateSkipLangs.remove(norm);
            } else {
                translateSkipLangs.add(norm);
            }
            StringBuilder sb = new StringBuilder();
            for (String c : translateSkipLangs) {
                if (sb.length() > 0) sb.append(',');
                sb.append(c);
            }
            SharedPreferences prefs = getPrefs();
            if (prefs != null) {
                prefs.edit().putString(KEY_TRANSLATE_SKIP_LANGS, sb.toString()).apply();
            }
        }
    }

    public static String getTranslateSkipLangsSummary() {
        Set<String> set = getTranslateSkipLangs();
        if (set.isEmpty()) {
            return "Нет";
        }
        if (set.size() == 1) {
            return getLanguageName(set.iterator().next());
        }
        if (set.size() == 2) {
            List<String> names = new ArrayList<>();
            for (String c : set) names.add(getLanguageName(c));
            return names.get(0) + ", " + names.get(1);
        }
        return set.size() + " яз.";
    }

    private static String msgTranslateKey(Object msgObj) {
        if (msgObj == null) {
            return null;
        }
        try {
            Method gdi = msgObj.getClass().getMethod("getDialogId");
            Method gi = msgObj.getClass().getMethod("getId");
            Object d = gdi.invoke(msgObj);
            Object id = gi.invoke(msgObj);
            return String.valueOf(d) + ":" + String.valueOf(id);
        } catch (Throwable ignore) {
            return null;
        }
    }

    public static String getTranslateMenuLabel(Object msgObj) {
        String key = msgTranslateKey(msgObj);
        return (key != null && TRANSLATED_MSG_KEYS.contains(key)) ? "Показать оригинал" : "Перевести";
    }

    private static String readMessageRawText(Object msgObj) {
        if (msgObj == null) {
            return "";
        }
        Object owner = readObjectField(msgObj, "messageOwner");
        if (owner != null) {
            Object msgStr = readObjectField(owner, "message");
            if (msgStr instanceof String && !((String) msgStr).trim().isEmpty()) {
                return (String) msgStr;
            }
        }
        Object mt = readObjectField(msgObj, "messageText");
        if (mt instanceof CharSequence && mt.toString().trim().length() > 0) {
            return mt.toString();
        }
        return "";
    }

    private static void applyMessageDisplayText(Object msgObj, CharSequence newText) {
        if (msgObj == null || newText == null) {
            return;
        }
        try {
            Field f = findFieldInHierarchy(msgObj.getClass(), "messageText");
            if (f != null) {
                f.set(msgObj, newText);
            }
        } catch (Throwable ignore) {
        }
        boolean layoutUpdated = false;
        try {
            for (Method m : msgObj.getClass().getMethods()) {
                if ("generateLayout".equals(m.getName())) {
                    Class<?>[] pts = m.getParameterTypes();
                    if (pts.length == 1 && !pts[0].isPrimitive()) {
                        m.invoke(msgObj, new Object[]{null});
                        layoutUpdated = true;
                        break;
                    }
                }
            }
        } catch (Throwable ignore) {
        }
        if (!layoutUpdated) {
            try {
                Method rm = msgObj.getClass().getMethod("resetLayout");
                rm.invoke(msgObj);
            } catch (Throwable ignore2) {
            }
        }
    }

    private static void refreshChatView(Object chatActivity, View optionalCell) {
        if (optionalCell != null) {
            try {
                optionalCell.post(() -> {
                    try {
                        optionalCell.invalidate();
                        optionalCell.requestLayout();
                        android.view.ViewParent parent = optionalCell.getParent();
                        if (parent != null && parent.getClass().getName().contains("RecyclerView")) {
                            Method ga = parent.getClass().getMethod("getAdapter");
                            Object ad = ga.invoke(parent);
                            if (ad != null) {
                                ad.getClass().getMethod("notifyDataSetChanged").invoke(ad);
                            }
                        }
                    } catch (Throwable ignore) {
                    }
                });
            } catch (Throwable ignore) {
            }
        }
        if (chatActivity == null) {
            return;
        }
        try {
            Object list = readObjectField(chatActivity, "chatListView");
            if (list != null) {
                Method ga = list.getClass().getMethod("getAdapter");
                Object ad = ga.invoke(list);
                if (ad != null) {
                    ad.getClass().getMethod("notifyDataSetChanged").invoke(ad);
                }
            }
        } catch (Throwable ignore) {
        }
    }

    private static String httpGetText(String urlStr) throws Exception {
        java.net.HttpURLConnection conn = (java.net.HttpURLConnection) new java.net.URL(urlStr).openConnection();
        conn.setConnectTimeout(7000);
        conn.setReadTimeout(7000);
        conn.setRequestProperty("User-Agent", "Mozilla/5.0");
        int code = conn.getResponseCode();
        java.io.InputStream is = (code >= 200 && code < 300) ? conn.getInputStream() : conn.getErrorStream();
        StringBuilder sb = new StringBuilder();
        if (is != null) {
            java.io.BufferedReader br = new java.io.BufferedReader(new java.io.InputStreamReader(is, "UTF-8"));
            String line;
            while ((line = br.readLine()) != null) {
                sb.append(line);
            }
            br.close();
        }
        if (code < 200 || code >= 300) {
            throw new IllegalStateException("HTTP " + code);
        }
        return sb.toString();
    }

    private static String[] performHttpTranslate(String text, String targetLang, String provider) throws Exception {
        String encoded = java.net.URLEncoder.encode(text, "UTF-8");
        if (TRANSLATE_PROVIDER_YANDEX.equals(provider)) {
            String url = "https://translate.yandex.net/api/v1/tr.json/translate?srv=android&lang=" + java.net.URLEncoder.encode(targetLang, "UTF-8") + "&text=" + encoded;
            String body = httpGetText(url);
            JSONObject obj = new JSONObject(body);
            JSONArray arr = obj.getJSONArray("text");
            StringBuilder out = new StringBuilder();
            for (int i = 0; i < arr.length(); i++) {
                if (i > 0) out.append('\n');
                out.append(arr.optString(i, ""));
            }
            String langPair = obj.optString("lang", "");
            String detected = langPair.contains("-") ? langPair.substring(0, langPair.indexOf('-')) : "";
            return new String[]{out.toString(), detected};
        }
        if (TRANSLATE_PROVIDER_MICROSOFT.equals(provider)) {
            long now = System.currentTimeMillis();
            if (cachedEdgeToken == null || now - cachedEdgeTokenTime > 480000L) {
                cachedEdgeToken = httpGetText("https://edge.microsoft.com/translate/auth").trim();
                cachedEdgeTokenTime = now;
            }
            String url = "https://api-edge.cognitive.microsofttranslator.com/translate?from=&to=" + java.net.URLEncoder.encode(targetLang, "UTF-8") + "&api-version=3.0";
            java.net.HttpURLConnection conn = (java.net.HttpURLConnection) new java.net.URL(url).openConnection();
            conn.setRequestMethod("POST");
            conn.setConnectTimeout(7000);
            conn.setReadTimeout(7000);
            conn.setDoOutput(true);
            conn.setRequestProperty("Authorization", "Bearer " + cachedEdgeToken);
            conn.setRequestProperty("Content-Type", "application/json; charset=UTF-8");
            JSONArray reqArr = new JSONArray();
            JSONObject item = new JSONObject();
            item.put("Text", text);
            reqArr.put(item);
            byte[] payload = reqArr.toString().getBytes("UTF-8");
            java.io.OutputStream os = conn.getOutputStream();
            os.write(payload);
            os.close();
            int code = conn.getResponseCode();
            if (code < 200 || code >= 300) {
                throw new IllegalStateException("HTTP " + code);
            }
            java.io.BufferedReader br = new java.io.BufferedReader(new java.io.InputStreamReader(conn.getInputStream(), "UTF-8"));
            StringBuilder sb = new StringBuilder();
            String line;
            while ((line = br.readLine()) != null) sb.append(line);
            br.close();
            JSONArray resp = new JSONArray(sb.toString());
            JSONObject first = resp.getJSONObject(0);
            String detected = first.has("detectedLanguage") ? first.getJSONObject("detectedLanguage").optString("language", "") : "";
            String translated = first.getJSONArray("translations").getJSONObject(0).getString("text");
            return new String[]{translated, detected};
        }
        // Default: Google Translate public endpoint
        String url = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=" + java.net.URLEncoder.encode(targetLang, "UTF-8") + "&dt=t&q=" + encoded;
        String body = httpGetText(url);
        JSONArray root = new JSONArray(body);
        JSONArray segs = root.getJSONArray(0);
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < segs.length(); i++) {
            JSONArray seg = segs.optJSONArray(i);
            if (seg != null && !seg.isNull(0)) {
                out.append(seg.optString(0, ""));
            }
        }
        String detected = root.length() > 2 && !root.isNull(2) ? root.optString(2, "") : "";
        return new String[]{out.toString(), detected};
    }

    public static void handleTranslateMenuClick(final Object chatActivity, final Object msgObj) {
        if (msgObj == null) {
            return;
        }
        final String key = msgTranslateKey(msgObj);
        final Context ctx = ApplicationLoader.applicationContext;
        if (key == null) {
            return;
        }
        if (TRANSLATED_MSG_KEYS.contains(key)) {
            CharSequence orig = ORIGINAL_MSG_TEXTS.get(key);
            TRANSLATED_MSG_KEYS.remove(key);
            if (orig != null) {
                applyMessageDisplayText(msgObj, orig);
                refreshChatView(chatActivity, null);
            }
            return;
        }
        final String raw = readMessageRawText(msgObj).trim();
        if (raw.isEmpty()) {
            if (ctx != null) {
                Toast.makeText(ctx, "Нет текста для перевода", Toast.LENGTH_SHORT).show();
            }
            return;
        }
        if (!ORIGINAL_MSG_TEXTS.containsKey(key)) {
            Object curText = readObjectField(msgObj, "messageText");
            ORIGINAL_MSG_TEXTS.put(key, (curText instanceof CharSequence) ? (CharSequence) curText : raw);
        }
        final String target = resolveEffectiveTargetLang();
        final String provider = getTranslateProvider();
        final String cacheKey = provider + "|" + target + "|" + raw;
        String cached = TRANSLATE_CACHE.get(cacheKey);
        if (cached != null) {
            TRANSLATED_MSG_KEYS.add(key);
            applyMessageDisplayText(msgObj, cached);
            refreshChatView(chatActivity, null);
            return;
        }
        TRANSLATE_EXEC.execute(() -> {
            try {
                String[] res = performHttpTranslate(raw, target, provider);
                final String translated = res[0];
                if (translated != null && !translated.isEmpty()) {
                    TRANSLATE_CACHE.put(cacheKey, translated);
                    AndroidUtilities.runOnUIThread(() -> {
                        TRANSLATED_MSG_KEYS.add(key);
                        applyMessageDisplayText(msgObj, translated);
                        refreshChatView(chatActivity, null);
                    });
                }
            } catch (final Throwable e) {
                AndroidUtilities.runOnUIThread(() -> {
                    if (ctx != null) {
                        Toast.makeText(ctx, "Ошибка перевода (" + getTranslateProviderLabel() + "): " + (e.getMessage() != null ? e.getMessage() : "нет связи"), Toast.LENGTH_SHORT).show();
                    }
                });
            }
        });
    }

    private static boolean looksMostlyCyrillic(String text) {
        int cyr = 0;
        int lat = 0;
        for (int i = 0; i < text.length(); i++) {
            char c = text.charAt(i);
            if ((c >= '\u0400' && c <= '\u04FF')) cyr++;
            else if ((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z')) lat++;
        }
        return cyr >= 2 && cyr >= lat * 2;
    }

    public static void maybeAutoTranslateMessage(final Object msgObj, final View cell) {
        if (!isTranslateWholeChatEnabled() || msgObj == null) {
            return;
        }
        final String key = msgTranslateKey(msgObj);
        if (key == null || TRANSLATED_MSG_KEYS.contains(key) || INFLIGHT_TRANSLATE_KEYS.contains(key) || SKIPPED_AUTO_KEYS.contains(key)) {
            return;
        }
        try {
            Method outM = msgObj.getClass().getMethod("isOut");
            if (Boolean.TRUE.equals(outM.invoke(msgObj))) {
                return;
            }
        } catch (Throwable ignore) {
        }
        final String raw = readMessageRawText(msgObj).trim();
        if (raw.length() < 3) {
            return;
        }
        final Set<String> skip = getTranslateSkipLangs();
        if (skip.contains("ru") && looksMostlyCyrillic(raw)) {
            SKIPPED_AUTO_KEYS.add(key);
            return;
        }
        final String target = resolveEffectiveTargetLang();
        final String provider = getTranslateProvider();
        final String cacheKey = provider + "|" + target + "|" + raw;
        String cached = TRANSLATE_CACHE.get(cacheKey);
        if (cached != null) {
            if (!ORIGINAL_MSG_TEXTS.containsKey(key)) {
                Object curText = readObjectField(msgObj, "messageText");
                ORIGINAL_MSG_TEXTS.put(key, (curText instanceof CharSequence) ? (CharSequence) curText : raw);
            }
            TRANSLATED_MSG_KEYS.add(key);
            applyMessageDisplayText(msgObj, cached);
            refreshChatView(null, cell);
            return;
        }
        INFLIGHT_TRANSLATE_KEYS.add(key);
        TRANSLATE_EXEC.execute(() -> {
            try {
                String[] res = performHttpTranslate(raw, target, provider);
                final String translated = res[0];
                final String detected = res[1] != null ? res[1].toLowerCase(Locale.ROOT) : "";
                if (!detected.isEmpty()) {
                    String base = detected.contains("-") ? detected.substring(0, detected.indexOf('-')) : detected;
                    if (skip.contains(detected) || skip.contains(base) || base.equals(target.toLowerCase(Locale.ROOT))) {
                        SKIPPED_AUTO_KEYS.add(key);
                        return;
                    }
                }
                if (translated != null && !translated.isEmpty() && !translated.equalsIgnoreCase(raw)) {
                    TRANSLATE_CACHE.put(cacheKey, translated);
                    AndroidUtilities.runOnUIThread(() -> {
                        if (!ORIGINAL_MSG_TEXTS.containsKey(key)) {
                            Object curText = readObjectField(msgObj, "messageText");
                            ORIGINAL_MSG_TEXTS.put(key, (curText instanceof CharSequence) ? (CharSequence) curText : raw);
                        }
                        TRANSLATED_MSG_KEYS.add(key);
                        applyMessageDisplayText(msgObj, translated);
                        refreshChatView(null, cell);
                    });
                } else {
                    SKIPPED_AUTO_KEYS.add(key);
                }
            } catch (Throwable ignore) {
            } finally {
                INFLIGHT_TRANSLATE_KEYS.remove(key);
            }
        });
    }

    // ---- 5-7-5 Haiku logo drawable (dark bg, white 5/5 lines, cyan 7 line) ----
    public static Drawable createLogoDrawable(int cornerRadiusDp) {
        return new Drawable() {
            private final Paint bgPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
            private final Paint whitePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
            private final Paint cyanPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
            private final RectF rect = new RectF();

            {
                bgPaint.setColor(Color.parseColor("#0D1117"));
                whitePaint.setColor(Color.WHITE);
                cyanPaint.setColor(Color.parseColor("#29B6F6"));
            }

            @Override
            public void draw(Canvas canvas) {
                Rect b = getBounds();
                float w = b.width();
                float h = b.height();
                if (w <= 0 || h <= 0) {
                    return;
                }
                float r = AndroidUtilities.dpf2(cornerRadiusDp);
                rect.set(b.left, b.top, b.right, b.bottom);
                canvas.drawRoundRect(rect, r, r, bgPaint);

                float barH = h * 0.085f;
                float barR = barH * 0.5f;
                float gap = h * 0.095f;
                float cx = b.exactCenterX();
                float cy = b.exactCenterY();

                float w5 = w * 0.34f;
                float w7 = w * 0.52f;

                // Top 5-syllable line (white)
                float y1 = cy - barH * 1.5f - gap;
                rect.set(cx - w5 * 0.5f, y1, cx + w5 * 0.5f, y1 + barH);
                canvas.drawRoundRect(rect, barR, barR, whitePaint);

                // Middle 7-syllable line (cyan)
                float y2 = cy - barH * 0.5f;
                rect.set(cx - w7 * 0.5f, y2, cx + w7 * 0.5f, y2 + barH);
                canvas.drawRoundRect(rect, barR, barR, cyanPaint);

                // Bottom 5-syllable line (white)
                float y3 = cy + barH * 0.5f + gap;
                rect.set(cx - w5 * 0.5f, y3, cx + w5 * 0.5f, y3 + barH);
                canvas.drawRoundRect(rect, barR, barR, whitePaint);
            }

            @Override
            public void setAlpha(int alpha) {
                bgPaint.setAlpha(alpha);
                whitePaint.setAlpha(alpha);
                cyanPaint.setAlpha(alpha);
            }

            @Override
            public void setColorFilter(ColorFilter colorFilter) {
            }

            @Override
            public int getOpacity() {
                return PixelFormat.TRANSLUCENT;
            }
        };
    }

    public static float getTrashIconSizePx() {
        return AndroidUtilities.dpf2(11.0f);
    }

    public static int getTrashReserveWidthPx() {
        return (int) Math.ceil(getTrashIconSizePx() + AndroidUtilities.dpf2(3.5f));
    }

    /**
     * Draws a crisp minimalist vector trash-can icon aligned to the message timebar.
     */
    public static void drawTrashIcon(Canvas canvas, float left, float top, float size, Paint sourcePaint) {
        if (canvas == null || sourcePaint == null) {
            return;
        }
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        p.setColor(sourcePaint.getColor());
        p.setAlpha(Math.max(120, sourcePaint.getAlpha()));
        p.setStyle(Paint.Style.STROKE);
        p.setStrokeCap(Paint.Cap.ROUND);
        p.setStrokeJoin(Paint.Join.ROUND);
        p.setStrokeWidth(Math.max(1.2f, size * 0.11f));

        float w = size;
        float h = size;
        float x0 = left;
        float y0 = top;

        // Top lid bar
        canvas.drawLine(x0 + w * 0.12f, y0 + h * 0.24f, x0 + w * 0.88f, y0 + h * 0.24f, p);
        // Lid handle
        Path handle = new Path();
        handle.moveTo(x0 + w * 0.36f, y0 + h * 0.24f);
        handle.lineTo(x0 + w * 0.36f, y0 + h * 0.12f);
        handle.lineTo(x0 + w * 0.64f, y0 + h * 0.12f);
        handle.lineTo(x0 + w * 0.64f, y0 + h * 0.24f);
        canvas.drawPath(handle, p);

        // Bin body trapezoid
        Path body = new Path();
        body.moveTo(x0 + w * 0.22f, y0 + h * 0.24f);
        body.lineTo(x0 + w * 0.28f, y0 + h * 0.88f);
        body.lineTo(x0 + w * 0.72f, y0 + h * 0.88f);
        body.lineTo(x0 + w * 0.78f, y0 + h * 0.24f);
        canvas.drawPath(body, p);

        // Vertical inner ribs
        canvas.drawLine(x0 + w * 0.42f, y0 + h * 0.40f, x0 + w * 0.43f, y0 + h * 0.74f, p);
        canvas.drawLine(x0 + w * 0.58f, y0 + h * 0.40f, x0 + w * 0.57f, y0 + h * 0.74f, p);
    }

    /**
     * Draws a modern Telegram 13.4 iOS-style rounded-square icon badge (squircle).
     * iconKind:
     *   0 = Trash (Anti-Delete)
     *   1 = Ghost (Ghost Mode)
     *   2 = Sparkle (Local Premium)
     *   3 = Haiku 5-7-5
     *   4 = Sliders (Общие)
     *   5 = Shield warning (TOS-брик)
     *   6 = Dots / more (Остальное)
     *   7 = Code brackets (GitHub)
     *   8 = Broadcast waves (TG Канал)
     *   9 = Hash # (Отображение ID)
     *  10 = Clock (Секунды в часах)
     *  11 = Phone masked (Скрыть номер телефона)
     */
    public static Drawable createBadgeDrawable(final int colorTop, final int colorBottom, final int iconKind) {
        return new Drawable() {
            private final Paint bgPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
            private final Paint fgPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
            private final Paint accentPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
            private final RectF rect = new RectF();
            private int lastTop = Integer.MIN_VALUE;
            private int lastBottom = Integer.MIN_VALUE;

            @Override
            public void draw(Canvas canvas) {
                Rect b = getBounds();
                float w = b.width();
                float h = b.height();
                if (w <= 0 || h <= 0) return;
                if (lastTop != b.top || lastBottom != b.bottom) {
                    lastTop = b.top;
                    lastBottom = b.bottom;
                    bgPaint.setShader(new android.graphics.LinearGradient(
                        0, b.top, 0, b.bottom, colorTop, colorBottom, android.graphics.Shader.TileMode.CLAMP
                    ));
                }
                float r = w * 0.28f;
                rect.set(b.left, b.top, b.right, b.bottom);
                canvas.drawRoundRect(rect, r, r, bgPaint);

                float cx = b.exactCenterX();
                float cy = b.exactCenterY();
                float s = w * 0.56f;
                float x0 = cx - s * 0.5f;
                float y0 = cy - s * 0.5f;

                fgPaint.setColor(Color.WHITE);
                fgPaint.setStrokeCap(Paint.Cap.ROUND);
                fgPaint.setStrokeJoin(Paint.Join.ROUND);

                if (iconKind == 0) {
                    fgPaint.setStyle(Paint.Style.STROKE);
                    fgPaint.setStrokeWidth(Math.max(1.8f, s * 0.11f));
                    canvas.drawLine(x0 + s * 0.12f, y0 + s * 0.26f, x0 + s * 0.88f, y0 + s * 0.26f, fgPaint);
                    Path handle = new Path();
                    handle.moveTo(x0 + s * 0.36f, y0 + s * 0.26f);
                    handle.lineTo(x0 + s * 0.36f, y0 + s * 0.13f);
                    handle.lineTo(x0 + s * 0.64f, y0 + s * 0.13f);
                    handle.lineTo(x0 + s * 0.64f, y0 + s * 0.26f);
                    canvas.drawPath(handle, fgPaint);
                    Path body = new Path();
                    body.moveTo(x0 + s * 0.22f, y0 + s * 0.26f);
                    body.lineTo(x0 + s * 0.28f, y0 + s * 0.88f);
                    body.lineTo(x0 + s * 0.72f, y0 + s * 0.88f);
                    body.lineTo(x0 + s * 0.78f, y0 + s * 0.26f);
                    canvas.drawPath(body, fgPaint);
                    canvas.drawLine(x0 + s * 0.42f, y0 + s * 0.43f, x0 + s * 0.43f, y0 + s * 0.73f, fgPaint);
                    canvas.drawLine(x0 + s * 0.58f, y0 + s * 0.43f, x0 + s * 0.57f, y0 + s * 0.73f, fgPaint);
                } else if (iconKind == 1) {
                    fgPaint.setStyle(Paint.Style.FILL);
                    Path ghost = new Path();
                    float top = y0 + s * 0.08f;
                    float bot = y0 + s * 0.90f;
                    float left = x0 + s * 0.18f;
                    float right = x0 + s * 0.82f;
                    float midR = (right - left) * 0.5f;
                    rect.set(left, top, right, top + midR * 2f);
                    ghost.addArc(rect, 180, 180);
                    ghost.lineTo(right, bot);
                    ghost.quadTo(right - s * 0.11f, bot - s * 0.14f, right - s * 0.21f, bot);
                    ghost.quadTo(cx, bot - s * 0.14f, left + s * 0.21f, bot);
                    ghost.quadTo(left + s * 0.11f, bot - s * 0.14f, left, bot);
                    ghost.close();
                    canvas.drawPath(ghost, fgPaint);
                    accentPaint.setColor(colorBottom);
                    accentPaint.setStyle(Paint.Style.FILL);
                    float eyeR = s * 0.075f;
                    canvas.drawCircle(cx - s * 0.12f, cy - s * 0.04f, eyeR, accentPaint);
                    canvas.drawCircle(cx + s * 0.12f, cy - s * 0.04f, eyeR, accentPaint);
                } else if (iconKind == 2) {
                    fgPaint.setStyle(Paint.Style.FILL);
                    Path star = new Path();
                    float rOut = s * 0.46f;
                    float rIn = s * 0.15f;
                    star.moveTo(cx, cy - rOut);
                    star.quadTo(cx + rIn * 0.5f, cy - rIn * 0.5f, cx + rOut, cy);
                    star.quadTo(cx + rIn * 0.5f, cy + rIn * 0.5f, cx, cy + rOut);
                    star.quadTo(cx - rIn * 0.5f, cy + rIn * 0.5f, cx - rOut, cy);
                    star.quadTo(cx - rIn * 0.5f, cy - rIn * 0.5f, cx, cy - rOut);
                    star.close();
                    canvas.drawPath(star, fgPaint);
                } else if (iconKind == 4) {
                    // Minimal sliders (Общие)
                    fgPaint.setStyle(Paint.Style.STROKE);
                    fgPaint.setStrokeWidth(Math.max(1.8f, s * 0.11f));
                    float[] ys = {y0 + s * 0.26f, y0 + s * 0.50f, y0 + s * 0.74f};
                    float[] kx = {x0 + s * 0.34f, x0 + s * 0.68f, x0 + s * 0.44f};
                    for (int i = 0; i < 3; i++) {
                        canvas.drawLine(x0 + s * 0.12f, ys[i], x0 + s * 0.88f, ys[i], fgPaint);
                        accentPaint.setColor(Color.WHITE);
                        accentPaint.setStyle(Paint.Style.FILL);
                        canvas.drawCircle(kx[i], ys[i], s * 0.105f, accentPaint);
                    }
                } else if (iconKind == 5) {
                    // Shield with exclamation mark (TOS-брик)
                    fgPaint.setStyle(Paint.Style.FILL);
                    Path shield = new Path();
                    shield.moveTo(cx, y0 + s * 0.08f);
                    shield.lineTo(x0 + s * 0.86f, y0 + s * 0.24f);
                    shield.quadTo(x0 + s * 0.84f, y0 + s * 0.72f, cx, y0 + s * 0.94f);
                    shield.quadTo(x0 + s * 0.16f, y0 + s * 0.72f, x0 + s * 0.14f, y0 + s * 0.24f);
                    shield.close();
                    canvas.drawPath(shield, fgPaint);
                    accentPaint.setColor(colorBottom);
                    accentPaint.setStyle(Paint.Style.STROKE);
                    accentPaint.setStrokeCap(Paint.Cap.ROUND);
                    accentPaint.setStrokeWidth(Math.max(1.8f, s * 0.13f));
                    canvas.drawLine(cx, y0 + s * 0.30f, cx, y0 + s * 0.56f, accentPaint);
                    accentPaint.setStyle(Paint.Style.FILL);
                    canvas.drawCircle(cx, y0 + s * 0.72f, s * 0.068f, accentPaint);
                } else if (iconKind == 6) {
                    // Three rounded dots (Остальное)
                    fgPaint.setStyle(Paint.Style.FILL);
                    float dr = s * 0.115f;
                    canvas.drawCircle(cx - s * 0.31f, cy, dr, fgPaint);
                    canvas.drawCircle(cx, cy, dr, fgPaint);
                    canvas.drawCircle(cx + s * 0.31f, cy, dr, fgPaint);
                } else if (iconKind == 7) {
                    // Code brackets < /> (GitHub)
                    fgPaint.setStyle(Paint.Style.STROKE);
                    fgPaint.setStrokeWidth(Math.max(1.8f, s * 0.11f));
                    Path leftBr = new Path();
                    leftBr.moveTo(x0 + s * 0.32f, y0 + s * 0.28f);
                    leftBr.lineTo(x0 + s * 0.10f, cy);
                    leftBr.lineTo(x0 + s * 0.32f, y0 + s * 0.72f);
                    canvas.drawPath(leftBr, fgPaint);
                    Path rightBr = new Path();
                    rightBr.moveTo(x0 + s * 0.68f, y0 + s * 0.28f);
                    rightBr.lineTo(x0 + s * 0.90f, cy);
                    rightBr.lineTo(x0 + s * 0.68f, y0 + s * 0.72f);
                    canvas.drawPath(rightBr, fgPaint);
                    canvas.drawLine(cx + s * 0.08f, y0 + s * 0.20f, cx - s * 0.08f, y0 + s * 0.80f, fgPaint);
                } else if (iconKind == 8) {
                    // Broadcast radio waves (TG Канал)
                    fgPaint.setStyle(Paint.Style.FILL);
                    canvas.drawCircle(cx, cy, s * 0.12f, fgPaint);
                    fgPaint.setStyle(Paint.Style.STROKE);
                    fgPaint.setStrokeWidth(Math.max(1.8f, s * 0.10f));
                    float r1 = s * 0.27f;
                    rect.set(cx - r1, cy - r1, cx + r1, cy + r1);
                    canvas.drawArc(rect, -48, 96, false, fgPaint);
                    canvas.drawArc(rect, 132, 96, false, fgPaint);
                    float r2 = s * 0.44f;
                    rect.set(cx - r2, cy - r2, cx + r2, cy + r2);
                    canvas.drawArc(rect, -46, 92, false, fgPaint);
                    canvas.drawArc(rect, 134, 92, false, fgPaint);
                } else if (iconKind == 9) {
                    // Hash # (Отображение ID)
                    fgPaint.setStyle(Paint.Style.STROKE);
                    fgPaint.setStrokeWidth(Math.max(1.8f, s * 0.12f));
                    canvas.drawLine(x0 + s * 0.18f, y0 + s * 0.36f, x0 + s * 0.84f, y0 + s * 0.36f, fgPaint);
                    canvas.drawLine(x0 + s * 0.16f, y0 + s * 0.64f, x0 + s * 0.82f, y0 + s * 0.64f, fgPaint);
                    canvas.drawLine(x0 + s * 0.40f, y0 + s * 0.16f, x0 + s * 0.32f, y0 + s * 0.84f, fgPaint);
                    canvas.drawLine(x0 + s * 0.68f, y0 + s * 0.16f, x0 + s * 0.60f, y0 + s * 0.84f, fgPaint);
                } else if (iconKind == 10) {
                    // Clock (Секунды в часах)
                    fgPaint.setStyle(Paint.Style.STROKE);
                    fgPaint.setStrokeWidth(Math.max(1.8f, s * 0.11f));
                    canvas.drawCircle(cx, cy, s * 0.42f, fgPaint);
                    canvas.drawLine(cx, cy, cx, cy - s * 0.24f, fgPaint);
                    canvas.drawLine(cx, cy, cx + s * 0.20f, cy + s * 0.12f, fgPaint);
                } else if (iconKind == 11) {
                    // Eye-off / masked phone (Скрыть номер телефона)
                    fgPaint.setStyle(Paint.Style.STROKE);
                    fgPaint.setStrokeWidth(Math.max(1.8f, s * 0.11f));
                    Path eye = new Path();
                    eye.moveTo(x0 + s * 0.10f, cy);
                    eye.quadTo(cx, y0 + s * 0.10f, x0 + s * 0.90f, cy);
                    eye.quadTo(cx, y0 + s * 0.90f, x0 + s * 0.10f, cy);
                    canvas.drawPath(eye, fgPaint);
                    fgPaint.setStyle(Paint.Style.FILL);
                    canvas.drawCircle(cx, cy, s * 0.11f, fgPaint);
                    fgPaint.setStyle(Paint.Style.STROKE);
                    canvas.drawLine(x0 + s * 0.16f, y0 + s * 0.84f, x0 + s * 0.84f, y0 + s * 0.16f, fgPaint);
                } else if (iconKind == 12) {
                    // Copy+ (stacked docs with plus)
                    fgPaint.setStyle(Paint.Style.STROKE);
                    fgPaint.setStrokeWidth(Math.max(1.8f, s * 0.105f));
                    rect.set(x0 + s * 0.16f, y0 + s * 0.14f, x0 + s * 0.64f, y0 + s * 0.68f);
                    canvas.drawRoundRect(rect, s * 0.10f, s * 0.10f, fgPaint);
                    rect.set(x0 + s * 0.34f, y0 + s * 0.30f, x0 + s * 0.84f, y0 + s * 0.86f);
                    canvas.drawRoundRect(rect, s * 0.10f, s * 0.10f, fgPaint);
                    float pcx = x0 + s * 0.59f;
                    float pcy = y0 + s * 0.58f;
                    float pr = s * 0.13f;
                    canvas.drawLine(pcx - pr, pcy, pcx + pr, pcy, fgPaint);
                    canvas.drawLine(pcx, pcy - pr, pcx, pcy + pr, fgPaint);
                } else if (iconKind == 13) {
                    // Quick Replies (lightning bolt)
                    fgPaint.setStyle(Paint.Style.FILL);
                    Path bolt = new Path();
                    bolt.moveTo(x0 + s * 0.56f, y0 + s * 0.10f);
                    bolt.lineTo(x0 + s * 0.22f, y0 + s * 0.56f);
                    bolt.lineTo(x0 + s * 0.48f, y0 + s * 0.56f);
                    bolt.lineTo(x0 + s * 0.42f, y0 + s * 0.90f);
                    bolt.lineTo(x0 + s * 0.78f, y0 + s * 0.44f);
                    bolt.lineTo(x0 + s * 0.52f, y0 + s * 0.44f);
                    bolt.close();
                    canvas.drawPath(bolt, fgPaint);
                } else if (iconKind == 14) {
                    // Translate A /文
                    fgPaint.setStyle(Paint.Style.STROKE);
                    fgPaint.setStrokeWidth(Math.max(1.7f, s * 0.10f));
                    canvas.drawLine(x0 + s * 0.18f, y0 + s * 0.80f, x0 + s * 0.36f, y0 + s * 0.22f, fgPaint);
                    canvas.drawLine(x0 + s * 0.54f, y0 + s * 0.80f, x0 + s * 0.36f, y0 + s * 0.22f, fgPaint);
                    canvas.drawLine(x0 + s * 0.24f, y0 + s * 0.60f, x0 + s * 0.48f, y0 + s * 0.60f, fgPaint);
                    canvas.drawLine(x0 + s * 0.58f, y0 + s * 0.34f, x0 + s * 0.88f, y0 + s * 0.34f, fgPaint);
                    canvas.drawLine(x0 + s * 0.73f, y0 + s * 0.22f, x0 + s * 0.73f, y0 + s * 0.80f, fgPaint);
                    canvas.drawLine(x0 + s * 0.58f, y0 + s * 0.58f, x0 + s * 0.86f, y0 + s * 0.78f, fgPaint);
                } else if (iconKind == 15) {
                    // Globe (Целевой язык / Перевод чатов / Сервис)
                    fgPaint.setStyle(Paint.Style.STROKE);
                    fgPaint.setStrokeWidth(Math.max(1.6f, s * 0.10f));
                    canvas.drawCircle(cx, cy, s * 0.40f, fgPaint);
                    rect.set(cx - s * 0.19f, cy - s * 0.40f, cx + s * 0.19f, cy + s * 0.40f);
                    canvas.drawOval(rect, fgPaint);
                    canvas.drawLine(cx - s * 0.39f, cy, cx + s * 0.39f, cy, fgPaint);
                } else if (iconKind == 16) {
                    // Ban / Skip language (Не переводить)
                    fgPaint.setStyle(Paint.Style.STROKE);
                    fgPaint.setStrokeWidth(Math.max(1.7f, s * 0.11f));
                    canvas.drawCircle(cx, cy, s * 0.39f, fgPaint);
                    canvas.drawLine(x0 + s * 0.23f, y0 + s * 0.77f, x0 + s * 0.77f, y0 + s * 0.23f, fgPaint);
                } else if (iconKind == 17) {
                    // Sparkle / Clean text (Фильтр Zalgo)
                    fgPaint.setStyle(Paint.Style.STROKE);
                    fgPaint.setStrokeWidth(Math.max(1.7f, s * 0.11f));
                    canvas.drawLine(x0 + s * 0.18f, y0 + s * 0.30f, x0 + s * 0.82f, y0 + s * 0.30f, fgPaint);
                    canvas.drawLine(x0 + s * 0.18f, y0 + s * 0.56f, x0 + s * 0.64f, y0 + s * 0.56f, fgPaint);
                    canvas.drawLine(x0 + s * 0.18f, y0 + s * 0.80f, x0 + s * 0.50f, y0 + s * 0.80f, fgPaint);
                    canvas.drawLine(x0 + s * 0.68f, y0 + s * 0.72f, x0 + s * 0.88f, y0 + s * 0.54f, fgPaint);
                } else {
                    // Haiku 5-7-5 lines
                    fgPaint.setStyle(Paint.Style.FILL);
                    accentPaint.setColor(Color.parseColor("#29B6F6"));
                    accentPaint.setStyle(Paint.Style.FILL);
                    float barH = s * 0.17f;
                    float barR = barH * 0.5f;
                    float gap = s * 0.14f;
                    float w5 = s * 0.62f;
                    float w7 = s * 0.96f;
                    rect.set(cx - w5 * 0.5f, cy - barH * 1.5f - gap, cx + w5 * 0.5f, cy - barH * 0.5f - gap);
                    canvas.drawRoundRect(rect, barR, barR, fgPaint);
                    rect.set(cx - w7 * 0.5f, cy - barH * 0.5f, cx + w7 * 0.5f, cy + barH * 0.5f);
                    canvas.drawRoundRect(rect, barR, barR, accentPaint);
                    rect.set(cx - w5 * 0.5f, cy + barH * 0.5f + gap, cx + w5 * 0.5f, cy + barH * 1.5f + gap);
                    canvas.drawRoundRect(rect, barR, barR, fgPaint);
                }
            }

            @Override
            public void setAlpha(int alpha) {
                bgPaint.setAlpha(alpha);
                fgPaint.setAlpha(alpha);
                accentPaint.setAlpha(alpha);
            }

            @Override
            public void setColorFilter(ColorFilter colorFilter) {
            }

            @Override
            public int getOpacity() {
                return PixelFormat.TRANSLUCENT;
            }
        };
    }

    public static Drawable createChevronDrawable(final int color) {
        return new Drawable() {
            private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
            {
                p.setColor(color);
                p.setStyle(Paint.Style.STROKE);
                p.setStrokeCap(Paint.Cap.ROUND);
                p.setStrokeJoin(Paint.Join.ROUND);
            }

            @Override
            public void draw(Canvas canvas) {
                Rect b = getBounds();
                float w = b.width();
                float h = b.height();
                if (w <= 0 || h <= 0) return;
                p.setStrokeWidth(Math.max(2f, w * 0.14f));
                float cx = b.exactCenterX();
                float cy = b.exactCenterY();
                float dx = w * 0.22f;
                float dy = h * 0.26f;
                Path path = new Path();
                path.moveTo(cx - dx, cy - dy);
                path.lineTo(cx + dx, cy);
                path.lineTo(cx - dx, cy + dy);
                canvas.drawPath(path, p);
            }

            @Override
            public void setAlpha(int alpha) {
                p.setAlpha(alpha);
            }

            @Override
            public void setColorFilter(ColorFilter cf) {
            }

            @Override
            public int getOpacity() {
                return PixelFormat.TRANSLUCENT;
            }
        };
    }

    public static Drawable createPlusDrawable(final int color) {
        return new Drawable() {
            private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
            {
                p.setColor(color);
                p.setStyle(Paint.Style.STROKE);
                p.setStrokeCap(Paint.Cap.ROUND);
            }

            @Override
            public void draw(Canvas canvas) {
                Rect b = getBounds();
                float w = b.width();
                float h = b.height();
                if (w <= 0 || h <= 0) return;
                float s = Math.min(w, h);
                p.setStrokeWidth(Math.max(3f, s * 0.11f));
                float cx = b.exactCenterX();
                float cy = b.exactCenterY();
                float r = s * 0.34f;
                canvas.drawLine(cx - r, cy, cx + r, cy, p);
                canvas.drawLine(cx, cy - r, cx, cy + r, p);
            }

            @Override
            public void setAlpha(int alpha) {
                p.setAlpha(alpha);
            }

            @Override
            public void setColorFilter(ColorFilter cf) {
            }

            @Override
            public int getOpacity() {
                return PixelFormat.TRANSLUCENT;
            }
        };
    }

    public static Drawable createTrashIconDrawable(final int color) {
        return new Drawable() {
            private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
            {
                p.setColor(color);
                p.setStyle(Paint.Style.STROKE);
                p.setStrokeCap(Paint.Cap.ROUND);
                p.setStrokeJoin(Paint.Join.ROUND);
            }

            @Override
            public void draw(Canvas canvas) {
                Rect b = getBounds();
                float w = b.width();
                float h = b.height();
                if (w <= 0 || h <= 0) return;
                float s = Math.min(w, h);
                float x0 = b.exactCenterX() - s * 0.5f;
                float y0 = b.exactCenterY() - s * 0.5f;
                p.setStrokeWidth(Math.max(1.8f, s * 0.085f));
                canvas.drawLine(x0 + s * 0.18f, y0 + s * 0.28f, x0 + s * 0.82f, y0 + s * 0.28f, p);
                canvas.drawLine(x0 + s * 0.38f, y0 + s * 0.17f, x0 + s * 0.62f, y0 + s * 0.17f, p);
                canvas.drawLine(x0 + s * 0.26f, y0 + s * 0.28f, x0 + s * 0.31f, y0 + s * 0.83f, p);
                canvas.drawLine(x0 + s * 0.74f, y0 + s * 0.28f, x0 + s * 0.69f, y0 + s * 0.83f, p);
                canvas.drawLine(x0 + s * 0.31f, y0 + s * 0.83f, x0 + s * 0.69f, y0 + s * 0.83f, p);
                canvas.drawLine(x0 + s * 0.43f, y0 + s * 0.42f, x0 + s * 0.43f, y0 + s * 0.70f, p);
                canvas.drawLine(x0 + s * 0.57f, y0 + s * 0.42f, x0 + s * 0.57f, y0 + s * 0.70f, p);
            }

            @Override
            public void setAlpha(int alpha) {
                p.setAlpha(alpha);
            }

            @Override
            public void setColorFilter(ColorFilter cf) {
            }

            @Override
            public int getOpacity() {
                return PixelFormat.TRANSLUCENT;
            }
        };
    }

    public static Drawable createLightningDrawable(final int color) {
        return new Drawable() {
            private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
            private final Path bolt = new Path();
            {
                p.setColor(color);
                p.setStyle(Paint.Style.FILL);
            }

            @Override
            public void draw(Canvas canvas) {
                Rect b = getBounds();
                float w = b.width();
                float h = b.height();
                if (w <= 0 || h <= 0) return;
                float s = Math.min(w, h);
                float x0 = b.exactCenterX() - s * 0.5f;
                float y0 = b.exactCenterY() - s * 0.5f;
                bolt.reset();
                bolt.moveTo(x0 + s * 0.56f, y0 + s * 0.08f);
                bolt.lineTo(x0 + s * 0.22f, y0 + s * 0.55f);
                bolt.lineTo(x0 + s * 0.48f, y0 + s * 0.55f);
                bolt.lineTo(x0 + s * 0.42f, y0 + s * 0.92f);
                bolt.lineTo(x0 + s * 0.78f, y0 + s * 0.44f);
                bolt.lineTo(x0 + s * 0.52f, y0 + s * 0.44f);
                bolt.close();
                canvas.drawPath(bolt, p);
            }

            @Override
            public void setAlpha(int alpha) {
                p.setAlpha(alpha);
            }

            @Override
            public void setColorFilter(ColorFilter cf) {
            }

            @Override
            public int getOpacity() {
                return PixelFormat.TRANSLUCENT;
            }
        };
    }

    public static Drawable createInsertArrowDrawable(final int color) {
        return new Drawable() {
            private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
            {
                p.setColor(color);
                p.setStyle(Paint.Style.STROKE);
                p.setStrokeCap(Paint.Cap.ROUND);
                p.setStrokeJoin(Paint.Join.ROUND);
            }

            @Override
            public void draw(Canvas canvas) {
                Rect b = getBounds();
                float w = b.width();
                float h = b.height();
                if (w <= 0 || h <= 0) return;
                float s = Math.min(w, h);
                float x0 = b.exactCenterX() - s * 0.5f;
                float y0 = b.exactCenterY() - s * 0.5f;
                p.setStrokeWidth(Math.max(2f, s * 0.10f));
                // Diagonal insert arrow (top-left <- bottom-right)
                canvas.drawLine(x0 + s * 0.76f, y0 + s * 0.76f, x0 + s * 0.24f, y0 + s * 0.24f, p);
                canvas.drawLine(x0 + s * 0.24f, y0 + s * 0.24f, x0 + s * 0.62f, y0 + s * 0.24f, p);
                canvas.drawLine(x0 + s * 0.24f, y0 + s * 0.24f, x0 + s * 0.24f, y0 + s * 0.62f, p);
            }

            @Override
            public void setAlpha(int alpha) {
                p.setAlpha(alpha);
            }

            @Override
            public void setColorFilter(ColorFilter cf) {
            }

            @Override
            public int getOpacity() {
                return PixelFormat.TRANSLUCENT;
            }
        };
    }
}
'''


# ---------------------------------------------------------------------------
# Dedicated modern iOS-style Telegram 13.4 settings screen: HaikuSettingsActivity.java
# ---------------------------------------------------------------------------
HAIKU_SETTINGS_ACTIVITY_JAVA = r'''package org.telegram.ui;

import android.animation.ValueAnimator;
import android.app.Dialog;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.text.Editable;
import android.text.InputType;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowManager;
import android.view.animation.DecelerateInterpolator;
import android.view.inputmethod.InputMethodManager;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.util.ArrayList;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.HaikuGramConfig;
import org.telegram.messenger.R;
import org.telegram.ui.ActionBar.ActionBar;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.Components.LayoutHelper;

/**
 * Modern iOS-inspired Telegram 13.4 grouped-card "Настройки Haiku" screen with categories.
 */
public class HaikuSettingsActivity extends BaseFragment {

    public static final int SCREEN_MAIN = 0;
    public static final int SCREEN_GENERAL = 1;
    public static final int SCREEN_TOS_BRICK = 2;
    public static final int SCREEN_OTHER = 3;
    public static final int SCREEN_QUICK_REPLIES = 4;
    public static final int SCREEN_TRANSLATE_TARGET_LANG = 5;
    public static final int SCREEN_TRANSLATE_SKIP_LANGS = 6;

    private final int screenMode;
    private TextView idModeValueView;
    private TextView qrModeValueView;
    private TextView translateProviderValueView;
    private TextView translateTargetLangValueView;
    private TextView translateSkipLangsValueView;
    private LinearLayout quickRepliesListSection;
    private LinearLayout quickRepliesCard;
    private TextView quickRepliesHintView;
    private FrameLayout quickRepliesFab;

    public HaikuSettingsActivity() {
        this(SCREEN_MAIN);
    }

    public HaikuSettingsActivity(int screenMode) {
        super();
        this.screenMode = screenMode;
    }

    @Override
    public View createView(Context context) {
        int bgGray = Theme.getColor(Theme.key_windowBackgroundGray);
        int cardBg = Theme.getColor(Theme.key_windowBackgroundWhite);
        int textPrimary = Theme.getColor(Theme.key_windowBackgroundWhiteBlackText);
        int textSecondary = Theme.getColor(Theme.key_windowBackgroundWhiteGrayText);
        int sectionBlue = Theme.getColor(Theme.key_windowBackgroundWhiteBlueHeader);
        int dividerColor = Theme.getColor(Theme.key_divider);

        String title;
        if (screenMode == SCREEN_GENERAL) {
            title = "Общие";
        } else if (screenMode == SCREEN_TOS_BRICK) {
            title = "TOS-брик";
        } else if (screenMode == SCREEN_QUICK_REPLIES) {
            title = "Быстрые ответы";
        } else if (screenMode == SCREEN_TRANSLATE_TARGET_LANG) {
            title = "Целевой язык";
        } else if (screenMode == SCREEN_TRANSLATE_SKIP_LANGS) {
            title = "Не переводить";
        } else if (screenMode == SCREEN_OTHER) {
            title = "Остальное";
        } else {
            title = "Настройки Haiku";
        }

        actionBar.setBackButtonImage(R.drawable.ic_ab_back);
        actionBar.setAllowOverlayTitle(true);
        actionBar.setTitle(title);
        actionBar.setBackgroundColor(bgGray);
        actionBar.setCastShadows(false);
        actionBar.setTitleColor(textPrimary);
        actionBar.setItemsColor(textPrimary, false);
        actionBar.setActionBarMenuOnItemClick(new ActionBar.ActionBarMenuOnItemClick() {
            @Override
            public void onItemClick(int id) {
                if (id == -1) {
                    finishFragment();
                }
            }
        });

        FrameLayout container = new FrameLayout(context);
        container.setBackgroundColor(bgGray);

        ScrollView scrollView = new ScrollView(context);
        scrollView.setBackgroundColor(bgGray);
        scrollView.setFillViewport(true);
        scrollView.setVerticalScrollBarEnabled(false);

        LinearLayout root = new LinearLayout(context);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(
            AndroidUtilities.dp(16),
            AndroidUtilities.dp(12),
            AndroidUtilities.dp(16),
            AndroidUtilities.dp(screenMode == SCREEN_QUICK_REPLIES ? 96 : 36)
        );
        scrollView.addView(root, LayoutHelper.createScroll(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, Gravity.TOP));
        container.addView(scrollView, LayoutHelper.createFrame(LayoutHelper.MATCH_PARENT, LayoutHelper.MATCH_PARENT));

        if (screenMode == SCREEN_GENERAL) {
            buildGeneralScreen(context, root, cardBg, textPrimary, textSecondary, sectionBlue, dividerColor);
        } else if (screenMode == SCREEN_TOS_BRICK) {
            buildTosBrickScreen(context, root, cardBg, textPrimary, textSecondary, sectionBlue, dividerColor);
        } else if (screenMode == SCREEN_QUICK_REPLIES) {
            buildQuickRepliesScreen(context, container, root, cardBg, textPrimary, textSecondary, sectionBlue, dividerColor);
        } else if (screenMode == SCREEN_TRANSLATE_TARGET_LANG) {
            buildTranslateLangScreen(context, root, cardBg, textPrimary, textSecondary, sectionBlue, dividerColor, false);
        } else if (screenMode == SCREEN_TRANSLATE_SKIP_LANGS) {
            buildTranslateLangScreen(context, root, cardBg, textPrimary, textSecondary, sectionBlue, dividerColor, true);
        } else if (screenMode == SCREEN_OTHER) {
            buildOtherScreen(context, root, cardBg, textPrimary, textSecondary, sectionBlue);
        } else {
            buildMainScreen(context, root, cardBg, textPrimary, textSecondary, sectionBlue, dividerColor);
        }

        fragmentView = container;
        return fragmentView;
    }

    @Override
    public void onResume() {
        super.onResume();
        if (idModeValueView != null) {
            idModeValueView.setText(HaikuGramConfig.getIdDisplayModeLabel());
        }
        if (qrModeValueView != null) {
            qrModeValueView.setText(HaikuGramConfig.getQuickRepliesModeLabel());
        }
        if (translateProviderValueView != null) {
            translateProviderValueView.setText(HaikuGramConfig.getTranslateProviderLabel());
        }
        if (translateTargetLangValueView != null) {
            translateTargetLangValueView.setText(HaikuGramConfig.getLanguageName(HaikuGramConfig.getTranslateTargetLang()));
        }
        if (translateSkipLangsValueView != null) {
            translateSkipLangsValueView.setText(HaikuGramConfig.getTranslateSkipLangsSummary());
        }
    }

    private void buildMainScreen(Context context, LinearLayout root, int cardBg, int textPrimary, int textSecondary, int sectionBlue, int dividerColor) {
        // ---- Compact Hero Header (smaller 72dp logo, HaikuGram, version only) ----
        LinearLayout hero = new LinearLayout(context);
        hero.setOrientation(LinearLayout.VERTICAL);
        hero.setGravity(Gravity.CENTER_HORIZONTAL);
        hero.setPadding(AndroidUtilities.dp(16), AndroidUtilities.dp(14), AndroidUtilities.dp(16), AndroidUtilities.dp(22));

        FrameLayout logoFrame = new FrameLayout(context);
        GradientDrawable ring = new GradientDrawable();
        ring.setColor(Color.parseColor("#0D1117"));
        ring.setCornerRadius(AndroidUtilities.dp(22));
        ring.setStroke(AndroidUtilities.dp(1), Color.argb(65, 41, 182, 246));
        logoFrame.setBackground(ring);
        if (android.os.Build.VERSION.SDK_INT >= 21) {
            logoFrame.setElevation(AndroidUtilities.dp(5));
        }
        ImageView logoView = new ImageView(context);
        logoView.setImageDrawable(HaikuGramConfig.createLogoDrawable(20));
        logoView.setContentDescription("Логотип HaikuGram");
        logoFrame.addView(logoView, LayoutHelper.createFrame(72, 72, Gravity.CENTER));
        hero.addView(logoFrame, LayoutHelper.createLinear(76, 76, Gravity.CENTER_HORIZONTAL, 0, 0, 0, 12));

        TextView titleView = new TextView(context);
        titleView.setText("HaikuGram");
        titleView.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 22);
        titleView.setTypeface(Typeface.DEFAULT_BOLD);
        titleView.setTextColor(textPrimary);
        titleView.setGravity(Gravity.CENTER);
        hero.addView(titleView, LayoutHelper.createLinear(LayoutHelper.WRAP_CONTENT, LayoutHelper.WRAP_CONTENT, Gravity.CENTER_HORIZONTAL, 0, 0, 0, 2));

        TextView versionView = new TextView(context);
        versionView.setText(HaikuGramConfig.getVersionString());
        versionView.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13.5f);
        versionView.setTextColor(textSecondary);
        versionView.setGravity(Gravity.CENTER);
        hero.addView(versionView, LayoutHelper.createLinear(LayoutHelper.WRAP_CONTENT, LayoutHelper.WRAP_CONTENT, Gravity.CENTER_HORIZONTAL));

        root.addView(hero, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));

        // ---- Section 1: Категории ----
        addSectionHeader(context, root, "Категории", sectionBlue);

        LinearLayout categoriesCard = createRoundedCard(context, cardBg);

        addNavRow(
            context,
            categoriesCard,
            0xFF3DA5F5,
            0xFF1F7EDB,
            4,
            "Общие",
            "Перевод, ID, секунды, Zalgo, скрытие номера",
            null,
            textPrimary,
            textSecondary,
            () -> presentFragment(new HaikuSettingsActivity(SCREEN_GENERAL))
        );

        addCardDivider(context, categoriesCard, dividerColor);

        addNavRow(
            context,
            categoriesCard,
            0xFFFF5E57,
            0xFFD93025,
            5,
            "TOS-брик",
            "Анти-удаление, призрак, локальный Premium",
            null,
            textPrimary,
            textSecondary,
            () -> presentFragment(new HaikuSettingsActivity(SCREEN_TOS_BRICK))
        );

        addCardDivider(context, categoriesCard, dividerColor);

        addNavRow(
            context,
            categoriesCard,
            0xFF29B6F6,
            0xFF0288D1,
            13,
            "Быстрые ответы",
            "Шаблоны быстрых ответов для чатов",
            null,
            textPrimary,
            textSecondary,
            () -> presentFragment(new HaikuSettingsActivity(SCREEN_QUICK_REPLIES))
        );

        addCardDivider(context, categoriesCard, dividerColor);

        addNavRow(
            context,
            categoriesCard,
            0xFF8E9AAF,
            0xFF64748B,
            6,
            "Остальное",
            "Копировать+",
            null,
            textPrimary,
            textSecondary,
            () -> presentFragment(new HaikuSettingsActivity(SCREEN_OTHER))
        );

        root.addView(categoriesCard, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, 0, 0, 0, 18));

        // ---- Section 2: Ссылки ----
        addSectionHeader(context, root, "Ссылки", sectionBlue);

        LinearLayout linksCard = createRoundedCard(context, cardBg);

        addNavRow(
            context,
            linksCard,
            0xFF30363D,
            0xFF161B22,
            7,
            "GitHub",
            "github.com/haikugrams/android",
            null,
            textPrimary,
            textSecondary,
            () -> HaikuGramConfig.openExternalLink(getParentActivity() != null ? getParentActivity() : context, HaikuGramConfig.URL_GITHUB, null)
        );

        addCardDivider(context, linksCard, dividerColor);

        addNavRow(
            context,
            linksCard,
            0xFF29B6F6,
            0xFF0288D1,
            8,
            "TG Канал",
            "@haikugram_fork",
            null,
            textPrimary,
            textSecondary,
            () -> HaikuGramConfig.openExternalLink(getParentActivity() != null ? getParentActivity() : context, HaikuGramConfig.URL_TG_CHANNEL_DEEP, HaikuGramConfig.URL_TG_CHANNEL_WEB)
        );

        root.addView(linksCard, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, 0, 0, 0, 12));
    }

    private void buildGeneralScreen(Context context, LinearLayout root, int cardBg, int textPrimary, int textSecondary, int sectionBlue, int dividerColor) {
        // ---- Section 1 (very top): Перевод ----
        addSectionHeader(context, root, "Перевод", sectionBlue);

        LinearLayout translateCard = createRoundedCard(context, cardBg);

        addToggleRow(
            context,
            translateCard,
            0xFF29B6F6,
            0xFF0288D1,
            14,
            "Показать кнопку «Перевести»",
            "Добавляет пункт «Перевести» в контекстное меню сообщения",
            HaikuGramConfig.isTranslateButtonEnabled(),
            textPrimary,
            textSecondary,
            HaikuGramConfig::setTranslateButtonEnabled
        );

        addCardDivider(context, translateCard, dividerColor);

        addToggleRow(
            context,
            translateCard,
            0xFF7A6BFF,
            0xFF5A4AD1,
            14,
            "Перевод чатов целиком",
            "Автоматически переводит входящие сообщения на других языках",
            HaikuGramConfig.isTranslateWholeChatEnabled(),
            textPrimary,
            textSecondary,
            HaikuGramConfig::setTranslateWholeChatEnabled
        );

        addCardDivider(context, translateCard, dividerColor);

        translateProviderValueView = addNavRow(
            context,
            translateCard,
            0xFF34C759,
            0xFF249E44,
            15,
            "Сервис перевода",
            "Провайдер для перевода сообщений",
            HaikuGramConfig.getTranslateProviderLabel(),
            textPrimary,
            textSecondary,
            () -> showTranslateProviderDialog(context)
        );

        addCardDivider(context, translateCard, dividerColor);

        translateTargetLangValueView = addNavRow(
            context,
            translateCard,
            0xFF3DA5F5,
            0xFF1F7EDB,
            15,
            "Целевой язык",
            "Язык, на который будут переводиться сообщения",
            HaikuGramConfig.getLanguageName(HaikuGramConfig.getTranslateTargetLang()),
            textPrimary,
            textSecondary,
            () -> presentFragment(new HaikuSettingsActivity(SCREEN_TRANSLATE_TARGET_LANG))
        );

        addCardDivider(context, translateCard, dividerColor);

        translateSkipLangsValueView = addNavRow(
            context,
            translateCard,
            0xFFFF9F0A,
            0xFFD97706,
            16,
            "Не переводить",
            "Языки, которые пропускаются при автопереводе",
            HaikuGramConfig.getTranslateSkipLangsSummary(),
            textPrimary,
            textSecondary,
            () -> presentFragment(new HaikuSettingsActivity(SCREEN_TRANSLATE_SKIP_LANGS))
        );

        root.addView(translateCard, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, 0, 0, 0, 12));

        // ---- Section 2: Отображение и приватность ----
        addSectionHeader(context, root, "Отображение и приватность", sectionBlue);

        LinearLayout card = createRoundedCard(context, cardBg);

        idModeValueView = addNavRow(
            context,
            card,
            0xFF7A6BFF,
            0xFF5A4AD1,
            9,
            "Отображение ID",
            "Показывать ID в профилях юзеров, ботов, чатов и каналов",
            HaikuGramConfig.getIdDisplayModeLabel(),
            textPrimary,
            textSecondary,
            () -> showIdModeDialog(context)
        );

        addCardDivider(context, card, dividerColor);

        addToggleRow(
            context,
            card,
            0xFF29B6F6,
            0xFF0288D1,
            10,
            "Секунды в часах",
            "Показывать секунды во времени сообщений и чатов (ЧЧ:ММ:СС)",
            HaikuGramConfig.isShowSecondsInClockEnabled(),
            textPrimary,
            textSecondary,
            HaikuGramConfig::setShowSecondsInClockEnabled
        );

        addCardDivider(context, card, dividerColor);

        addToggleRow(
            context,
            card,
            0xFF34C759,
            0xFF249E44,
            11,
            "Скрыть номер телефона",
            "Заменяет номер на маску +*** *** **** в настройках, профиле и меню",
            HaikuGramConfig.isHidePhoneNumberEnabled(),
            textPrimary,
            textSecondary,
            HaikuGramConfig::setHidePhoneNumberEnabled
        );

        root.addView(card, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, 0, 0, 0, 12));

        // ---- Section 3: Чаты ----
        addSectionHeader(context, root, "Чаты", sectionBlue);

        LinearLayout chatsCard = createRoundedCard(context, cardBg);

        qrModeValueView = addNavRow(
            context,
            chatsCard,
            0xFFFF9F0A,
            0xFFD97706,
            13,
            "Способ быстрых ответов",
            "Кнопка-молния в поле ввода, секция в меню / или оба способа",
            HaikuGramConfig.getQuickRepliesModeLabel(),
            textPrimary,
            textSecondary,
            () -> showQuickRepliesModeDialog(context)
        );

        addCardDivider(context, chatsCard, dividerColor);

        addToggleRow(
            context,
            chatsCard,
            0xFFFF5E57,
            0xFFD93025,
            17,
            "Фильтр Zalgo",
            "Убирает искажающие диакритические символы, сохраняя обычные акценты и эмодзи",
            HaikuGramConfig.isZalgoFilterEnabled(),
            textPrimary,
            textSecondary,
            HaikuGramConfig::setZalgoFilterEnabled
        );

        root.addView(chatsCard, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, 0, 0, 0, 12));

        TextView foot = new TextView(context);
        foot.setText("Перевод меняет отображаемый текст на месте и позволяет вернуться к оригиналу. Режим ID поддерживает копирование по тапу в блоке «Информация» профиля.");
        foot.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.5f);
        foot.setTextColor(textSecondary);
        foot.setPadding(AndroidUtilities.dp(16), AndroidUtilities.dp(2), AndroidUtilities.dp(16), AndroidUtilities.dp(8));
        foot.setLineSpacing(AndroidUtilities.dp(2), 1.0f);
        root.addView(foot, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
    }

    private void buildTosBrickScreen(Context context, LinearLayout root, int cardBg, int textPrimary, int textSecondary, int sectionBlue, int dividerColor) {
        addSectionHeader(context, root, "Функции высокого риска", sectionBlue);

        LinearLayout featuresCard = createRoundedCard(context, cardBg);

        addToggleRow(
            context,
            featuresCard,
            0xFFFF5E57,
            0xFFE03E3E,
            0,
            "Анти-удаление сообщений",
            "Оставляет удалённые сообщения в чате с прозрачностью 50% и иконкой корзины (SQLite)",
            HaikuGramConfig.isKeepDeletedEnabled(),
            textPrimary,
            textSecondary,
            HaikuGramConfig::setKeepDeletedEnabled
        );

        addCardDivider(context, featuresCard, dividerColor);

        addToggleRow(
            context,
            featuresCard,
            0xFF7A6BFF,
            0xFF5A4AD1,
            1,
            "Режим призрака",
            "Как в AyuGram: всегда оффлайн, скрывает «печатает…» и отметки о прочтении",
            HaikuGramConfig.isGhostModeEnabled(),
            textPrimary,
            textSecondary,
            HaikuGramConfig::setGhostModeEnabled
        );

        addCardDivider(context, featuresCard, dividerColor);

        addToggleRow(
            context,
            featuresCard,
            0xFF29B6F6,
            0xFF0288D1,
            2,
            "Локальный Premium",
            "Выбор и показ кастомных эмодзи для вас (другие видят стандартный эмодзи)",
            HaikuGramConfig.isLocalPremiumEnabled(),
            textPrimary,
            textSecondary,
            HaikuGramConfig::setLocalPremiumEnabled
        );

        root.addView(featuresCard, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, 0, 0, 0, 12));

        TextView foot = new TextView(context);
        foot.setText("Настройки сохраняются мгновенно и работают локально прямо на устройстве.");
        foot.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.5f);
        foot.setTextColor(textSecondary);
        foot.setPadding(AndroidUtilities.dp(16), AndroidUtilities.dp(2), AndroidUtilities.dp(16), AndroidUtilities.dp(8));
        foot.setLineSpacing(AndroidUtilities.dp(2), 1.0f);
        root.addView(foot, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
    }

    private void buildQuickRepliesScreen(
            Context context,
            FrameLayout container,
            LinearLayout root,
            int cardBg,
            int textPrimary,
            int textSecondary,
            int sectionBlue,
            int dividerColor
    ) {
        addSectionHeader(context, root, "Общее", sectionBlue);

        LinearLayout toggleCard = createRoundedCard(context, cardBg);
        boolean enabled = HaikuGramConfig.isQuickRepliesEnabled();

        addToggleRow(
            context,
            toggleCard,
            0xFF29B6F6,
            0xFF0288D1,
            13,
            "Быстрые ответы",
            "Включает список быстрых ответов и добавление новых шаблонов",
            enabled,
            textPrimary,
            textSecondary,
            next -> {
                HaikuGramConfig.setQuickRepliesEnabled(next);
                updateQuickRepliesVisibility(next);
                if (next) {
                    rebuildQuickRepliesList(context, cardBg, textPrimary, textSecondary, dividerColor);
                }
            }
        );

        root.addView(toggleCard, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, 0, 0, 0, 12));

        quickRepliesHintView = new TextView(context);
        quickRepliesHintView.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.5f);
        quickRepliesHintView.setTextColor(textSecondary);
        quickRepliesHintView.setPadding(AndroidUtilities.dp(16), AndroidUtilities.dp(2), AndroidUtilities.dp(16), AndroidUtilities.dp(14));
        quickRepliesHintView.setLineSpacing(AndroidUtilities.dp(2), 1.0f);
        root.addView(quickRepliesHintView, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));

        quickRepliesListSection = new LinearLayout(context);
        quickRepliesListSection.setOrientation(LinearLayout.VERTICAL);

        addSectionHeader(context, quickRepliesListSection, "Список быстрых ответов", sectionBlue);

        quickRepliesCard = createRoundedCard(context, cardBg);
        quickRepliesListSection.addView(quickRepliesCard, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, 0, 0, 0, 12));

        root.addView(quickRepliesListSection, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));

        // Floating "+" button in bottom-right corner
        quickRepliesFab = new FrameLayout(context);
        GradientDrawable fabBg = new GradientDrawable();
        fabBg.setShape(GradientDrawable.OVAL);
        fabBg.setColor(0xFF3E9AF5);
        quickRepliesFab.setBackground(fabBg);
        if (android.os.Build.VERSION.SDK_INT >= 21) {
            quickRepliesFab.setElevation(AndroidUtilities.dp(6));
        }
        quickRepliesFab.setClickable(true);
        quickRepliesFab.setFocusable(true);
        quickRepliesFab.setContentDescription("Добавить быстрый ответ");

        ImageView plusIcon = new ImageView(context);
        plusIcon.setImageDrawable(HaikuGramConfig.createPlusDrawable(Color.WHITE));
        plusIcon.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        quickRepliesFab.addView(plusIcon, LayoutHelper.createFrame(26, 26, Gravity.CENTER));

        quickRepliesFab.setOnClickListener(v -> showQuickReplyBottomSheet(
            context, -1, null, cardBg, textPrimary, textSecondary, dividerColor
        ));

        container.addView(quickRepliesFab, LayoutHelper.createFrame(56, 56, Gravity.BOTTOM | Gravity.END, 0, 0, 20, 24));

        rebuildQuickRepliesList(context, cardBg, textPrimary, textSecondary, dividerColor);
        updateQuickRepliesVisibility(enabled);
    }

    private void updateQuickRepliesVisibility(boolean enabled) {
        if (quickRepliesListSection != null) {
            quickRepliesListSection.setVisibility(enabled ? View.VISIBLE : View.GONE);
        }
        if (quickRepliesFab != null) {
            quickRepliesFab.setVisibility(enabled ? View.VISIBLE : View.GONE);
        }
        if (quickRepliesHintView != null) {
            quickRepliesHintView.setText(enabled
                ? "Нажмите «+» для добавления. В чате: кнопка-молния или ввод / — тап отправляет сразу, удержание вставляет в поле. Способ можно сменить в «Общие»."
                : "Включите переключатель выше, чтобы открыть список и добавлять быстрые ответы.");
        }
    }

    private void rebuildQuickRepliesList(Context context, int cardBg, int textPrimary, int textSecondary, int dividerColor) {
        if (quickRepliesCard == null) {
            return;
        }
        quickRepliesCard.removeAllViews();
        ArrayList<HaikuGramConfig.QuickReply> items = HaikuGramConfig.getQuickReplies();
        if (items.isEmpty()) {
            LinearLayout empty = new LinearLayout(context);
            empty.setOrientation(LinearLayout.VERTICAL);
            empty.setGravity(Gravity.CENTER_HORIZONTAL);
            empty.setPadding(AndroidUtilities.dp(20), AndroidUtilities.dp(26), AndroidUtilities.dp(20), AndroidUtilities.dp(26));

            TextView emptyTitle = new TextView(context);
            emptyTitle.setText("Быстрых ответов пока нет");
            emptyTitle.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15.5f);
            emptyTitle.setTypeface(Typeface.DEFAULT_BOLD);
            emptyTitle.setTextColor(textPrimary);
            emptyTitle.setGravity(Gravity.CENTER);
            empty.addView(emptyTitle, LayoutHelper.createLinear(LayoutHelper.WRAP_CONTENT, LayoutHelper.WRAP_CONTENT, 0, 0, 0, 4));

            TextView emptySub = new TextView(context);
            emptySub.setText("Нажмите «+» в правом нижнем углу");
            emptySub.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13f);
            emptySub.setTextColor(textSecondary);
            emptySub.setGravity(Gravity.CENTER);
            empty.addView(emptySub, LayoutHelper.createLinear(LayoutHelper.WRAP_CONTENT, LayoutHelper.WRAP_CONTENT));

            quickRepliesCard.addView(empty, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
            return;
        }

        for (int i = 0; i < items.size(); i++) {
            final int idx = i;
            final HaikuGramConfig.QuickReply qr = items.get(i);
            if (i > 0) {
                View div = new View(context);
                div.setBackgroundColor(dividerColor);
                quickRepliesCard.addView(div, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, 1, 16, 0, 16, 0));
            }

            LinearLayout row = new LinearLayout(context);
            row.setOrientation(LinearLayout.HORIZONTAL);
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setMinimumHeight(AndroidUtilities.dp(60));
            row.setPadding(AndroidUtilities.dp(16), AndroidUtilities.dp(10), AndroidUtilities.dp(6), AndroidUtilities.dp(10));
            row.setBackground(Theme.getSelectorDrawable(false));
            row.setClickable(true);
            row.setFocusable(true);

            LinearLayout texts = new LinearLayout(context);
            texts.setOrientation(LinearLayout.VERTICAL);

            boolean hasTitle = qr.title != null && !qr.title.isEmpty();
            TextView titleTv = new TextView(context);
            titleTv.setText(hasTitle ? qr.title : qr.text);
            titleTv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15.5f);
            titleTv.setTypeface(Typeface.DEFAULT_BOLD);
            titleTv.setTextColor(textPrimary);
            titleTv.setMaxLines(1);
            titleTv.setEllipsize(TextUtils.TruncateAt.END);
            texts.addView(titleTv, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, 0, 0, 0, hasTitle ? 2 : 0));

            if (hasTitle) {
                TextView bodyTv = new TextView(context);
                bodyTv.setText(qr.text);
                bodyTv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13f);
                bodyTv.setTextColor(textSecondary);
                bodyTv.setMaxLines(2);
                bodyTv.setEllipsize(TextUtils.TruncateAt.END);
                texts.addView(bodyTv, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
            }

            row.addView(texts, LayoutHelper.createLinear(0, LayoutHelper.WRAP_CONTENT, 1.0f, Gravity.CENTER_VERTICAL, 0, 0, 6, 0));

            FrameLayout delBtn = new FrameLayout(context);
            delBtn.setBackground(Theme.getSelectorDrawable(false));
            delBtn.setClickable(true);
            delBtn.setFocusable(true);
            delBtn.setContentDescription("Удалить быстрый ответ");
            ImageView trashIv = new ImageView(context);
            trashIv.setImageDrawable(HaikuGramConfig.createTrashIconDrawable(textSecondary));
            trashIv.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            delBtn.addView(trashIv, LayoutHelper.createFrame(21, 21, Gravity.CENTER));
            delBtn.setOnClickListener(v -> {
                HaikuGramConfig.removeQuickReply(idx);
                rebuildQuickRepliesList(context, cardBg, textPrimary, textSecondary, dividerColor);
            });
            row.addView(delBtn, LayoutHelper.createLinear(48, 48, Gravity.CENTER_VERTICAL));

            row.setOnClickListener(v -> showQuickReplyBottomSheet(
                context, idx, qr, cardBg, textPrimary, textSecondary, dividerColor
            ));

            quickRepliesCard.addView(row, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
        }
    }

    private static int blendDialogColor(int color, int fallback) {
        return Color.alpha(color) == 0 ? fallback : color;
    }

    private static boolean isColorDark(int color) {
        double lum = (0.299 * Color.red(color) + 0.587 * Color.green(color) + 0.114 * Color.blue(color)) / 255.0;
        return lum < 0.5;
    }

    /**
     * Bottom-sheet modal styled after Telegram's "Новый контакт" sheet for creating/editing a quick reply.
     */
    private void showQuickReplyBottomSheet(
            Context context,
            final int editIndex,
            HaikuGramConfig.QuickReply existing,
            int cardBg,
            int textPrimary,
            int textSecondary,
            int dividerColor
    ) {
        Context dialogCtx = getParentActivity() != null ? getParentActivity() : context;
        boolean dark = isColorDark(cardBg);
        int sheetBg = blendDialogColor(Theme.getColor(Theme.key_dialogBackground), dark ? 0xFF1E2024 : Color.WHITE);
        int fgPrimary = blendDialogColor(Theme.getColor(Theme.key_dialogTextBlack), dark ? Color.WHITE : 0xFF1A1A1A);
        int fgMuted = blendDialogColor(Theme.getColor(Theme.key_dialogTextGray), dark ? 0xFF8E969F : 0xFF6B7280);
        int accentBlue = blendDialogColor(Theme.getColor(Theme.key_dialogTextBlue2), 0xFF3E9AF5);
        int strokeIdle = dark ? 0xFF3A3F47 : 0xFFD0D5DD;

        final Dialog dialog = new Dialog(dialogCtx);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);

        LinearLayout sheet = new LinearLayout(dialogCtx);
        sheet.setOrientation(LinearLayout.VERTICAL);
        GradientDrawable sheetBgDrawable = new GradientDrawable();
        sheetBgDrawable.setColor(sheetBg);
        float topR = AndroidUtilities.dp(24);
        sheetBgDrawable.setCornerRadii(new float[]{topR, topR, topR, topR, 0f, 0f, 0f, 0f});
        sheet.setBackground(sheetBgDrawable);
        sheet.setPadding(AndroidUtilities.dp(20), AndroidUtilities.dp(22), AndroidUtilities.dp(20), AndroidUtilities.dp(20));

        TextView titleTv = new TextView(dialogCtx);
        titleTv.setText(editIndex >= 0 ? "Изменить быстрый ответ" : "Новый быстрый ответ");
        titleTv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 20);
        titleTv.setTypeface(Typeface.DEFAULT_BOLD);
        titleTv.setTextColor(fgPrimary);
        sheet.addView(titleTv, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, 0, 0, 0, 18));

        final EditText[] textRef = new EditText[1];
        final EditText[] titleRef = new EditText[1];

        View textFieldBox = createOutlinedInput(
            dialogCtx,
            "Текст ответа (обязательно)",
            "Введите текст ответа...",
            existing != null ? existing.text : "",
            true,
            sheetBg,
            fgPrimary,
            fgMuted,
            accentBlue,
            strokeIdle,
            textRef
        );
        sheet.addView(textFieldBox, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, 0, 0, 0, 14));

        View titleFieldBox = createOutlinedInput(
            dialogCtx,
            "Название (необязательно)",
            "Например: привет",
            existing != null ? existing.title : "",
            false,
            sheetBg,
            fgPrimary,
            fgMuted,
            accentBlue,
            strokeIdle,
            titleRef
        );
        sheet.addView(titleFieldBox, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, 0, 0, 0, 22));

        TextView saveBtn = new TextView(dialogCtx);
        saveBtn.setText(editIndex >= 0 ? "Сохранить ответ" : "Добавить ответ");
        saveBtn.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15.5f);
        saveBtn.setTypeface(Typeface.DEFAULT_BOLD);
        saveBtn.setTextColor(Color.WHITE);
        saveBtn.setGravity(Gravity.CENTER);
        saveBtn.setMinimumHeight(AndroidUtilities.dp(48));
        GradientDrawable btnBg = new GradientDrawable();
        btnBg.setColor(accentBlue);
        btnBg.setCornerRadius(AndroidUtilities.dp(24));
        saveBtn.setBackground(btnBg);
        saveBtn.setClickable(true);
        saveBtn.setFocusable(true);
        saveBtn.setOnClickListener(v -> {
            String body = textRef[0] != null ? textRef[0].getText().toString().trim() : "";
            String label = titleRef[0] != null ? titleRef[0].getText().toString().trim() : "";
            if (body.isEmpty()) {
                Toast.makeText(dialogCtx, "Введите текст ответа", Toast.LENGTH_SHORT).show();
                if (textRef[0] != null) {
                    textRef[0].requestFocus();
                }
                return;
            }
            if (editIndex >= 0) {
                HaikuGramConfig.updateQuickReply(editIndex, label, body);
            } else {
                HaikuGramConfig.addQuickReply(label, body);
            }
            rebuildQuickRepliesList(context, cardBg, textPrimary, textSecondary, dividerColor);
            dialog.dismiss();
        });
        sheet.addView(saveBtn, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, 48));

        dialog.setContentView(sheet);
        Window win = dialog.getWindow();
        if (win != null) {
            win.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
            win.setGravity(Gravity.BOTTOM);
            win.setLayout(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            win.addFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
            WindowManager.LayoutParams lp = win.getAttributes();
            lp.dimAmount = 0.52f;
            win.setAttributes(lp);
            win.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE | WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE);
        }
        dialog.show();

        if (textRef[0] != null) {
            textRef[0].requestFocus();
            textRef[0].setSelection(textRef[0].getText().length());
            textRef[0].post(() -> {
                try {
                    InputMethodManager imm = (InputMethodManager) dialogCtx.getSystemService(Context.INPUT_METHOD_SERVICE);
                    if (imm != null) {
                        imm.showSoftInput(textRef[0], InputMethodManager.SHOW_IMPLICIT);
                    }
                } catch (Throwable ignore) {
                }
            });
        }
    }

    /**
     * Outlined rounded text field with floating border label matching Telegram's "Новый контакт" sheet.
     */
    private View createOutlinedInput(
            Context context,
            String floatingLabel,
            String hint,
            String initialValue,
            boolean multiLine,
            int sheetBg,
            int fgPrimary,
            int fgMuted,
            int accentBlue,
            int strokeIdle,
            EditText[] outRef
    ) {
        FrameLayout wrap = new FrameLayout(context);

        final GradientDrawable boxBg = new GradientDrawable();
        boxBg.setColor(Color.TRANSPARENT);
        boxBg.setCornerRadius(AndroidUtilities.dp(12));
        boxBg.setStroke(AndroidUtilities.dp(1), strokeIdle);

        final EditText et = new EditText(context);
        et.setBackground(boxBg);
        et.setTextColor(fgPrimary);
        et.setHintTextColor(fgMuted);
        et.setHint(hint);
        et.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15.5f);
        et.setPadding(AndroidUtilities.dp(14), AndroidUtilities.dp(14), AndroidUtilities.dp(14), AndroidUtilities.dp(12));
        if (multiLine) {
            et.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
            et.setMinLines(2);
            et.setMaxLines(6);
            et.setGravity(Gravity.TOP | Gravity.START);
        } else {
            et.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
            et.setSingleLine(true);
            et.setGravity(Gravity.CENTER_VERTICAL | Gravity.START);
        }
        if (initialValue != null && !initialValue.isEmpty()) {
            et.setText(initialValue);
        }

        FrameLayout.LayoutParams etLp = new FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.WRAP_CONTENT
        );
        etLp.topMargin = AndroidUtilities.dp(8);
        wrap.addView(et, etLp);

        final TextView lbl = new TextView(context);
        lbl.setText(floatingLabel);
        lbl.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12);
        lbl.setTextColor(fgMuted);
        lbl.setBackgroundColor(sheetBg);
        lbl.setPadding(AndroidUtilities.dp(5), 0, AndroidUtilities.dp(5), 0);
        FrameLayout.LayoutParams lblLp = new FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.WRAP_CONTENT,
            ViewGroup.LayoutParams.WRAP_CONTENT,
            Gravity.TOP | Gravity.START
        );
        lblLp.leftMargin = AndroidUtilities.dp(12);
        wrap.addView(lbl, lblLp);

        et.setOnFocusChangeListener((v, hasFocus) -> {
            boxBg.setStroke(AndroidUtilities.dp(hasFocus ? 2 : 1), hasFocus ? accentBlue : strokeIdle);
            lbl.setTextColor(hasFocus ? accentBlue : fgMuted);
        });

        outRef[0] = et;
        return wrap;
    }

    private void buildOtherScreen(Context context, LinearLayout root, int cardBg, int textPrimary, int textSecondary, int sectionBlue) {
        addSectionHeader(context, root, "Сообщения", sectionBlue);

        LinearLayout card = createRoundedCard(context, cardBg);

        addToggleRow(
            context,
            card,
            0xFF34C759,
            0xFF1F9D45,
            12,
            "Копировать+",
            "Добавляет [ЧЧ:ММ], ответы и теги медиа ([Фото], [GIF]...) при копировании выделенных сообщений",
            HaikuGramConfig.isCopyPlusEnabled(),
            textPrimary,
            textSecondary,
            HaikuGramConfig::setCopyPlusEnabled
        );

        root.addView(card, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, 0, 0, 0, 12));

        TextView foot = new TextView(context);
        foot.setText("Одиночное обычное текстовое сообщение копируется стандартно. При выделении нескольких сообщений, ответов или медиа (включая [Фото], [Видео], [GIF]) добавляются время, автор и теги.");
        foot.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.5f);
        foot.setTextColor(textSecondary);
        foot.setPadding(AndroidUtilities.dp(16), AndroidUtilities.dp(2), AndroidUtilities.dp(16), AndroidUtilities.dp(8));
        foot.setLineSpacing(AndroidUtilities.dp(2), 1.0f);
        root.addView(foot, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
    }

    private interface RadioSelectListener {
        void onSelect(int index);
    }

    private void showIdModeDialog(Context context) {
        final String[] options = new String[]{
            "Скрыть",
            "Telegram API",
            "Bot API"
        };
        showRadioOptionDialog(
            context,
            "Отображение ID",
            options,
            HaikuGramConfig.getIdDisplayMode(),
            idx -> {
                HaikuGramConfig.setIdDisplayMode(idx);
                if (idModeValueView != null) {
                    idModeValueView.setText(HaikuGramConfig.getIdDisplayModeLabel());
                }
            }
        );
    }

    private void showQuickRepliesModeDialog(Context context) {
        final String[] options = new String[]{
            "Кнопка",
            "По /",
            "Оба способа"
        };
        showRadioOptionDialog(
            context,
            "Способ быстрых ответов",
            options,
            HaikuGramConfig.getQuickRepliesMode(),
            idx -> {
                HaikuGramConfig.setQuickRepliesMode(idx);
                if (qrModeValueView != null) {
                    qrModeValueView.setText(HaikuGramConfig.getQuickRepliesModeLabel());
                }
            }
        );
    }

    private void showTranslateProviderDialog(Context context) {
        final String[] options = new String[]{
            "Google",
            "Yandex",
            "Microsoft"
        };
        final String[] keys = new String[]{
            HaikuGramConfig.TRANSLATE_PROVIDER_GOOGLE,
            HaikuGramConfig.TRANSLATE_PROVIDER_YANDEX,
            HaikuGramConfig.TRANSLATE_PROVIDER_MICROSOFT
        };
        showRadioOptionDialog(
            context,
            "Сервис перевода",
            options,
            HaikuGramConfig.getTranslateProviderIndex(),
            idx -> {
                if (idx >= 0 && idx < keys.length) {
                    HaikuGramConfig.setTranslateProvider(keys[idx]);
                }
                if (translateProviderValueView != null) {
                    translateProviderValueView.setText(HaikuGramConfig.getTranslateProviderLabel());
                }
            }
        );
    }

    private void buildTranslateLangScreen(
            Context context,
            LinearLayout root,
            int cardBg,
            int textPrimary,
            int textSecondary,
            int sectionBlue,
            int dividerColor,
            final boolean multiSelect
    ) {
        final int accentBlue = blendDialogColor(Theme.getColor(Theme.key_dialogTextBlue2), 0xFF29B6F6);
        final int mutedStroke = blendDialogColor(Theme.getColor(Theme.key_dialogTextGray), 0xFF7B838D);

        LinearLayout searchCard = createRoundedCard(context, cardBg);
        final EditText searchInput = new EditText(context);
        searchInput.setHint("Поиск языка...");
        searchInput.setHintTextColor(textSecondary);
        searchInput.setTextColor(textPrimary);
        searchInput.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15.5f);
        searchInput.setSingleLine(true);
        searchInput.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        searchInput.setBackground(null);
        searchInput.setPadding(AndroidUtilities.dp(16), AndroidUtilities.dp(12), AndroidUtilities.dp(16), AndroidUtilities.dp(12));
        searchCard.addView(searchInput, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
        root.addView(searchCard, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, 0, 0, 0, 12));

        addSectionHeader(context, root, multiSelect ? "Языки без перевода" : "Выберите целевой язык", sectionBlue);

        final LinearLayout listCard = createRoundedCard(context, cardBg);
        root.addView(listCard, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, 0, 0, 0, 12));

        final ArrayList<String[]> allEntries = new ArrayList<>();
        if (!multiSelect) {
            allEntries.add(new String[]{HaikuGramConfig.TRANSLATE_LANG_APP, "Язык приложения"});
        }
        for (String[] pair : HaikuGramConfig.TELEGRAM_LANGUAGES) {
            if (pair != null && pair.length >= 2) {
                allEntries.add(pair);
            }
        }

        final Runnable[] renderRef = new Runnable[1];
        renderRef[0] = () -> {
            String query = searchInput.getText() != null ? searchInput.getText().toString().trim().toLowerCase() : "";
            listCard.removeAllViews();
            ArrayList<String[]> filtered = new ArrayList<>();
            for (String[] pair : allEntries) {
                if (query.isEmpty()
                        || pair[0].toLowerCase().contains(query)
                        || pair[1].toLowerCase().contains(query)) {
                    filtered.add(pair);
                }
            }
            if (filtered.isEmpty()) {
                TextView emptyTv = new TextView(context);
                emptyTv.setText("Язык не найден");
                emptyTv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15);
                emptyTv.setTextColor(textSecondary);
                emptyTv.setGravity(Gravity.CENTER);
                emptyTv.setPadding(AndroidUtilities.dp(16), AndroidUtilities.dp(24), AndroidUtilities.dp(16), AndroidUtilities.dp(24));
                listCard.addView(emptyTv, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
                return;
            }
            String currentTarget = HaikuGramConfig.getTranslateTargetLang();
            java.util.Set<String> skipSet = HaikuGramConfig.getTranslateSkipLangs();

            for (int i = 0; i < filtered.size(); i++) {
                final String code = filtered.get(i)[0];
                final String label = filtered.get(i)[1];
                final boolean selected = multiSelect ? skipSet.contains(code) : code.equalsIgnoreCase(currentTarget);

                LinearLayout row = new LinearLayout(context);
                row.setOrientation(LinearLayout.HORIZONTAL);
                row.setGravity(Gravity.CENTER_VERTICAL);
                row.setMinimumHeight(AndroidUtilities.dp(52));
                row.setPadding(AndroidUtilities.dp(16), AndroidUtilities.dp(10), AndroidUtilities.dp(16), AndroidUtilities.dp(10));
                row.setBackground(Theme.getSelectorDrawable(false));
                row.setClickable(true);
                row.setFocusable(true);

                LinearLayout texts = new LinearLayout(context);
                texts.setOrientation(LinearLayout.VERTICAL);

                TextView nameTv = new TextView(context);
                nameTv.setText(label);
                nameTv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15.5f);
                nameTv.setTextColor(textPrimary);
                texts.addView(nameTv, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));

                if (!HaikuGramConfig.TRANSLATE_LANG_APP.equals(code)) {
                    TextView codeTv = new TextView(context);
                    codeTv.setText(code);
                    codeTv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12f);
                    codeTv.setTextColor(textSecondary);
                    texts.addView(codeTv, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
                }

                row.addView(texts, LayoutHelper.createLinear(0, LayoutHelper.WRAP_CONTENT, 1.0f, Gravity.CENTER_VERTICAL, 0, 0, 12, 0));

                if (multiSelect) {
                    final CheckIndicatorView checkView = new CheckIndicatorView(context, selected, accentBlue, mutedStroke);
                    row.addView(checkView, LayoutHelper.createLinear(24, 24, Gravity.CENTER_VERTICAL));
                    row.setOnClickListener(v -> {
                        HaikuGramConfig.toggleTranslateSkipLang(code);
                        boolean nowChecked = HaikuGramConfig.getTranslateSkipLangs().contains(code);
                        checkView.setChecked(nowChecked);
                    });
                } else {
                    RadioIndicatorView radio = new RadioIndicatorView(context, selected, accentBlue, mutedStroke);
                    row.addView(radio, LayoutHelper.createLinear(22, 22, Gravity.CENTER_VERTICAL));
                    row.setOnClickListener(v -> {
                        HaikuGramConfig.setTranslateTargetLang(code);
                        finishFragment();
                    });
                }

                listCard.addView(row, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
                if (i + 1 < filtered.size()) {
                    View divider = new View(context);
                    divider.setBackgroundColor(dividerColor);
                    listCard.addView(divider, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, 1, 16, 0, 16, 0));
                }
            }
        };

        searchInput.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int start, int count, int after) {}
            @Override public void onTextChanged(CharSequence s, int start, int before, int count) {}
            @Override public void afterTextChanged(Editable s) {
                renderRef[0].run();
            }
        });
        renderRef[0].run();
    }

    /**
     * Telegram-styled dark/themed rounded radio dialog matching AyuGram/exteraGram.
     */
    private void showRadioOptionDialog(Context context, String dialogTitle, String[] options, int current, RadioSelectListener listener) {
        Context dialogCtx = getParentActivity() != null ? getParentActivity() : context;
        boolean dark = isColorDark(Theme.getColor(Theme.key_windowBackgroundWhite));
        int dialogBg = blendDialogColor(Theme.getColor(Theme.key_dialogBackground), dark ? 0xFF1E2024 : Color.WHITE);
        int fgPrimary = blendDialogColor(Theme.getColor(Theme.key_dialogTextBlack), dark ? Color.WHITE : 0xFF1A1A1A);
        int fgMuted = blendDialogColor(Theme.getColor(Theme.key_dialogTextGray), dark ? 0xFF7B838D : 0xFF6B7280);
        int accentBlue = blendDialogColor(Theme.getColor(Theme.key_dialogTextBlue2), 0xFF3E9AF5);

        final Dialog dialog = new Dialog(dialogCtx);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);

        LinearLayout box = new LinearLayout(dialogCtx);
        box.setOrientation(LinearLayout.VERTICAL);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(dialogBg);
        bg.setCornerRadius(AndroidUtilities.dp(24));
        box.setBackground(bg);
        box.setPadding(0, AndroidUtilities.dp(22), 0, AndroidUtilities.dp(12));

        TextView titleTv = new TextView(dialogCtx);
        titleTv.setText(dialogTitle);
        titleTv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 20);
        titleTv.setTypeface(Typeface.DEFAULT_BOLD);
        titleTv.setTextColor(fgPrimary);
        titleTv.setPadding(AndroidUtilities.dp(24), 0, AndroidUtilities.dp(24), AndroidUtilities.dp(14));
        box.addView(titleTv, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));

        for (int i = 0; i < options.length; i++) {
            final int idx = i;
            LinearLayout row = new LinearLayout(dialogCtx);
            row.setOrientation(LinearLayout.HORIZONTAL);
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setMinimumHeight(AndroidUtilities.dp(50));
            row.setPadding(AndroidUtilities.dp(24), AndroidUtilities.dp(8), AndroidUtilities.dp(24), AndroidUtilities.dp(8));
            row.setBackground(Theme.getSelectorDrawable(false));
            row.setClickable(true);
            row.setFocusable(true);

            RadioIndicatorView radio = new RadioIndicatorView(dialogCtx, idx == current, accentBlue, fgMuted);
            row.addView(radio, LayoutHelper.createLinear(22, 22, Gravity.CENTER_VERTICAL, 0, 0, 20, 0));

            TextView labelTv = new TextView(dialogCtx);
            labelTv.setText(options[i]);
            labelTv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 16);
            labelTv.setTextColor(fgPrimary);
            row.addView(labelTv, LayoutHelper.createLinear(0, LayoutHelper.WRAP_CONTENT, 1.0f, Gravity.CENTER_VERTICAL));

            row.setOnClickListener(v -> {
                if (listener != null) {
                    listener.onSelect(idx);
                }
                dialog.dismiss();
            });

            box.addView(row, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
        }

        LinearLayout footer = new LinearLayout(dialogCtx);
        footer.setOrientation(LinearLayout.HORIZONTAL);
        footer.setGravity(Gravity.END | Gravity.CENTER_VERTICAL);
        footer.setPadding(AndroidUtilities.dp(16), AndroidUtilities.dp(10), AndroidUtilities.dp(16), AndroidUtilities.dp(2));

        TextView cancelBtn = new TextView(dialogCtx);
        cancelBtn.setText("Отмена");
        cancelBtn.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15);
        cancelBtn.setTypeface(Typeface.DEFAULT_BOLD);
        cancelBtn.setTextColor(accentBlue);
        cancelBtn.setGravity(Gravity.CENTER);
        cancelBtn.setMinHeight(AndroidUtilities.dp(48));
        cancelBtn.setPadding(AndroidUtilities.dp(16), 0, AndroidUtilities.dp(16), 0);
        cancelBtn.setBackground(Theme.getSelectorDrawable(false));
        cancelBtn.setClickable(true);
        cancelBtn.setFocusable(true);
        cancelBtn.setOnClickListener(v -> dialog.dismiss());
        footer.addView(cancelBtn, LayoutHelper.createLinear(LayoutHelper.WRAP_CONTENT, LayoutHelper.WRAP_CONTENT));

        box.addView(footer, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));

        dialog.setContentView(box);
        Window win = dialog.getWindow();
        if (win != null) {
            win.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
            win.setGravity(Gravity.CENTER);
            int screenW = dialogCtx.getResources().getDisplayMetrics().widthPixels;
            int targetW = Math.min(screenW - AndroidUtilities.dp(40), AndroidUtilities.dp(360));
            win.setLayout(targetW, ViewGroup.LayoutParams.WRAP_CONTENT);
            win.addFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
            WindowManager.LayoutParams lp = win.getAttributes();
            lp.dimAmount = 0.52f;
            win.setAttributes(lp);
        }
        dialog.show();
    }

    private static final class RadioIndicatorView extends View {
        private final Paint ringPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint dotPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final boolean checked;

        RadioIndicatorView(Context context, boolean checked, int activeColor, int inactiveColor) {
            super(context);
            this.checked = checked;
            ringPaint.setStyle(Paint.Style.STROKE);
            ringPaint.setStrokeWidth(AndroidUtilities.dpf2(2.0f));
            ringPaint.setColor(checked ? activeColor : inactiveColor);
            dotPaint.setStyle(Paint.Style.FILL);
            dotPaint.setColor(activeColor);
        }

        @Override
        protected void onDraw(Canvas canvas) {
            float cx = getWidth() * 0.5f;
            float cy = getHeight() * 0.5f;
            float r = Math.min(getWidth(), getHeight()) * 0.5f - AndroidUtilities.dpf2(1.5f);
            if (r <= 0f) return;
            canvas.drawCircle(cx, cy, r, ringPaint);
            if (checked) {
                canvas.drawCircle(cx, cy, r * 0.52f, dotPaint);
            }
        }
    }

    private static final class CheckIndicatorView extends View {
        private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint ringPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint tickPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private boolean checked;

        CheckIndicatorView(Context context, boolean checked, int activeColor, int inactiveColor) {
            super(context);
            this.checked = checked;
            fillPaint.setStyle(Paint.Style.FILL);
            fillPaint.setColor(activeColor);
            ringPaint.setStyle(Paint.Style.STROKE);
            ringPaint.setStrokeWidth(AndroidUtilities.dpf2(2.0f));
            ringPaint.setColor(inactiveColor);
            tickPaint.setStyle(Paint.Style.STROKE);
            tickPaint.setStrokeWidth(AndroidUtilities.dpf2(2.2f));
            tickPaint.setStrokeCap(Paint.Cap.ROUND);
            tickPaint.setStrokeJoin(Paint.Join.ROUND);
            tickPaint.setColor(Color.WHITE);
        }

        void setChecked(boolean value) {
            this.checked = value;
            invalidate();
        }

        @Override
        protected void onDraw(Canvas canvas) {
            float w = getWidth();
            float h = getHeight();
            float cx = w * 0.5f;
            float cy = h * 0.5f;
            float r = Math.min(w, h) * 0.5f - AndroidUtilities.dpf2(1.5f);
            if (r <= 0f) return;
            if (checked) {
                canvas.drawCircle(cx, cy, r, fillPaint);
                android.graphics.Path p = new android.graphics.Path();
                p.moveTo(cx - r * 0.44f, cy + r * 0.02f);
                p.lineTo(cx - r * 0.12f, cy + r * 0.36f);
                p.lineTo(cx + r * 0.48f, cy - r * 0.32f);
                canvas.drawPath(p, tickPaint);
            } else {
                canvas.drawCircle(cx, cy, r, ringPaint);
            }
        }
    }

    private void addSectionHeader(Context context, LinearLayout parent, String title, int color) {
        TextView header = new TextView(context);
        header.setText(title);
        header.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 14);
        header.setTypeface(Typeface.DEFAULT_BOLD);
        header.setTextColor(color);
        header.setPadding(AndroidUtilities.dp(16), AndroidUtilities.dp(6), AndroidUtilities.dp(16), AndroidUtilities.dp(8));
        parent.addView(header, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
    }

    private LinearLayout createRoundedCard(Context context, int fillColor) {
        LinearLayout card = new LinearLayout(context);
        card.setOrientation(LinearLayout.VERTICAL);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(fillColor);
        bg.setCornerRadius(AndroidUtilities.dp(22));
        card.setBackground(bg);
        if (android.os.Build.VERSION.SDK_INT >= 21) {
            card.setClipToOutline(true);
        }
        return card;
    }

    private void addCardDivider(Context context, LinearLayout card, int dividerColor) {
        View divider = new View(context);
        divider.setBackgroundColor(dividerColor);
        card.addView(divider, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, 1, 66, 0, 16, 0));
    }

    private interface ToggleCallback {
        void onToggle(boolean checked);
    }

    private TextView addNavRow(
            Context context,
            LinearLayout card,
            int badgeTop,
            int badgeBottom,
            int iconKind,
            String title,
            String subtitle,
            String trailingValue,
            int textPrimary,
            int textSecondary,
            Runnable onClick
    ) {
        LinearLayout row = new LinearLayout(context);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setMinimumHeight(AndroidUtilities.dp(60));
        row.setPadding(AndroidUtilities.dp(16), AndroidUtilities.dp(11), AndroidUtilities.dp(14), AndroidUtilities.dp(11));
        row.setBackground(Theme.getSelectorDrawable(false));
        row.setClickable(true);
        row.setFocusable(true);

        ImageView badge = new ImageView(context);
        badge.setImageDrawable(HaikuGramConfig.createBadgeDrawable(badgeTop, badgeBottom, iconKind));
        badge.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        row.addView(badge, LayoutHelper.createLinear(34, 34, Gravity.CENTER_VERTICAL, 0, 0, 16, 0));

        LinearLayout texts = new LinearLayout(context);
        texts.setOrientation(LinearLayout.VERTICAL);

        TextView titleTv = new TextView(context);
        titleTv.setText(title);
        titleTv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 16);
        titleTv.setTypeface(Typeface.DEFAULT_BOLD);
        titleTv.setTextColor(textPrimary);
        texts.addView(titleTv, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, 0, 0, 0, 2));

        TextView subTv = new TextView(context);
        subTv.setText(subtitle);
        subTv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.8f);
        subTv.setTextColor(textSecondary);
        subTv.setLineSpacing(AndroidUtilities.dp(1.5f), 1.0f);
        texts.addView(subTv, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));

        row.addView(texts, LayoutHelper.createLinear(0, LayoutHelper.WRAP_CONTENT, 1.0f, Gravity.CENTER_VERTICAL, 0, 0, 10, 0));

        TextView valueTv = null;
        if (trailingValue != null) {
            valueTv = new TextView(context);
            valueTv.setText(trailingValue);
            valueTv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 14);
            valueTv.setTextColor(Color.parseColor("#29B6F6"));
            valueTv.setGravity(Gravity.END);
            row.addView(valueTv, LayoutHelper.createLinear(LayoutHelper.WRAP_CONTENT, LayoutHelper.WRAP_CONTENT, Gravity.CENTER_VERTICAL, 0, 0, 6, 0));
        }

        ImageView chevron = new ImageView(context);
        chevron.setImageDrawable(HaikuGramConfig.createChevronDrawable(textSecondary));
        chevron.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        row.addView(chevron, LayoutHelper.createLinear(18, 18, Gravity.CENTER_VERTICAL));

        row.setOnClickListener(v -> {
            if (onClick != null) {
                onClick.run();
            }
        });

        card.addView(row, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
        return valueTv;
    }

    private void addToggleRow(
            Context context,
            LinearLayout card,
            int badgeTop,
            int badgeBottom,
            int iconKind,
            String title,
            String subtitle,
            boolean initialValue,
            int textPrimary,
            int textSecondary,
            ToggleCallback callback
    ) {
        LinearLayout row = new LinearLayout(context);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setMinimumHeight(AndroidUtilities.dp(64));
        row.setPadding(AndroidUtilities.dp(16), AndroidUtilities.dp(12), AndroidUtilities.dp(16), AndroidUtilities.dp(12));
        row.setBackground(Theme.getSelectorDrawable(false));
        row.setClickable(true);
        row.setFocusable(true);

        ImageView badge = new ImageView(context);
        badge.setImageDrawable(HaikuGramConfig.createBadgeDrawable(badgeTop, badgeBottom, iconKind));
        badge.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        row.addView(badge, LayoutHelper.createLinear(34, 34, Gravity.CENTER_VERTICAL, 0, 0, 16, 0));

        LinearLayout texts = new LinearLayout(context);
        texts.setOrientation(LinearLayout.VERTICAL);

        TextView titleTv = new TextView(context);
        titleTv.setText(title);
        titleTv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 16);
        titleTv.setTypeface(Typeface.DEFAULT_BOLD);
        titleTv.setTextColor(textPrimary);
        texts.addView(titleTv, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, 0, 0, 0, 2));

        TextView subTv = new TextView(context);
        subTv.setText(subtitle);
        subTv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12.8f);
        subTv.setTextColor(textSecondary);
        subTv.setLineSpacing(AndroidUtilities.dp(1.5f), 1.0f);
        texts.addView(subTv, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));

        row.addView(texts, LayoutHelper.createLinear(0, LayoutHelper.WRAP_CONTENT, 1.0f, Gravity.CENTER_VERTICAL, 0, 0, 12, 0));

        final HaikuSwitchView toggle = new HaikuSwitchView(context);
        toggle.setChecked(initialValue, false);
        row.addView(toggle, LayoutHelper.createLinear(50, 30, Gravity.CENTER_VERTICAL));

        row.setOnClickListener(v -> {
            boolean next = !toggle.isChecked();
            toggle.setChecked(next, true);
            callback.onToggle(next);
        });

        card.addView(row, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
    }

    /**
     * Smooth iOS-style animated pill switch (zero external library dependencies).
     */
    private static final class HaikuSwitchView extends View {
        private final Paint trackPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint thumbPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF trackRect = new RectF();
        private boolean checked = false;
        private float progress = 0f;
        private ValueAnimator animator;

        HaikuSwitchView(Context context) {
            super(context);
            thumbPaint.setColor(Color.WHITE);
        }

        boolean isChecked() {
            return checked;
        }

        void setChecked(boolean value, boolean animated) {
            checked = value;
            float target = value ? 1f : 0f;
            if (animator != null) {
                animator.cancel();
            }
            if (!animated) {
                progress = target;
                invalidate();
                return;
            }
            animator = ValueAnimator.ofFloat(progress, target);
            animator.setDuration(200);
            animator.setInterpolator(new DecelerateInterpolator());
            animator.addUpdateListener(a -> {
                progress = (Float) a.getAnimatedValue();
                invalidate();
            });
            animator.start();
        }

        @Override
        protected void onDraw(Canvas canvas) {
            float w = getWidth();
            float h = getHeight();
            if (w <= 0 || h <= 0) return;

            int offColor = Color.argb(120, 130, 144, 160);
            int onColor = Color.parseColor("#29B6F6");
            int r = (int) (Color.red(offColor) + (Color.red(onColor) - Color.red(offColor)) * progress);
            int g = (int) (Color.green(offColor) + (Color.green(onColor) - Color.green(offColor)) * progress);
            int b = (int) (Color.blue(offColor) + (Color.blue(onColor) - Color.blue(offColor)) * progress);
            int a = (int) (Color.alpha(offColor) + (Color.alpha(onColor) - Color.alpha(offColor)) * progress);
            trackPaint.setColor(Color.argb(a, r, g, b));

            trackRect.set(0, 0, w, h);
            float trackRadius = h * 0.5f;
            canvas.drawRoundRect(trackRect, trackRadius, trackRadius, trackPaint);

            float pad = h * 0.11f;
            float thumbR = (h - pad * 2f) * 0.5f;
            float cxStart = pad + thumbR;
            float cxEnd = w - pad - thumbR;
            float cx = cxStart + (cxEnd - cxStart) * progress;
            float cy = h * 0.5f;

            thumbPaint.setColor(Color.argb(45, 0, 0, 0));
            canvas.drawCircle(cx, cy + h * 0.03f, thumbR, thumbPaint);
            thumbPaint.setColor(Color.WHITE);
            canvas.drawCircle(cx, cy, thumbR, thumbPaint);
        }
    }
}
'''


# ---------------------------------------------------------------------------
# Comment/string-aware Java brace matcher
# ---------------------------------------------------------------------------
def find_matching_brace(code: str, open_idx: int) -> int:
    """Return index of matching '}' for '{' at open_idx, ignoring strings and comments."""
    n = len(code)
    depth = 0
    i = open_idx
    while i < n:
        ch = code[i]
        if ch == '/' and i + 1 < n:
            nxt = code[i + 1]
            if nxt == '/':
                end = code.find('\n', i + 2)
                i = n if end == -1 else end + 1
                continue
            elif nxt == '*':
                end = code.find('*/', i + 2)
                i = n if end == -1 else end + 2
                continue
        elif ch == '"' or ch == "'":
            quote = ch
            i += 1
            while i < n:
                if code[i] == '\\':
                    i += 2
                    continue
                if code[i] == quote:
                    i += 1
                    break
                i += 1
            continue
        elif ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def find_method_block(code: str, signature_regex: str) -> Optional[Tuple[int, int, int, re.Match]]:
    """Find method matching signature_regex and return (match_start, open_brace, close_brace, match)."""
    for m in re.finditer(signature_regex, code, re.MULTILINE):
        brace_idx = code.find('{', m.end() - 1)
        if brace_idx == -1:
            continue
        between = code[m.end():brace_idx]
        if ';' in between:
            continue
        close_idx = find_matching_brace(code, brace_idx)
        if close_idx != -1:
            return m.start(), brace_idx, close_idx, m
    return None


def _sd_rounded_box(px: float, py: float, cx: float, cy: float, hw: float, hh: float, r: float) -> float:
    dx = abs(px - cx) - (hw - r)
    dy = abs(py - cy) - (hh - r)
    ox = max(dx, 0.0)
    oy = max(dy, 0.0)
    return math.hypot(ox, oy) + min(max(dx, dy), 0.0) - r


def _blend(dst: Tuple[float, float, float, float], src: Tuple[int, int, int], cov: float) -> Tuple[float, float, float, float]:
    sa = max(0.0, min(1.0, cov))
    if sa <= 0.0:
        return dst
    dr, dg, db, da = dst
    oa = sa + da * (1.0 - sa)
    if oa <= 1e-6:
        return (0.0, 0.0, 0.0, 0.0)
    or_ = (src[0] * sa + dr * da * (1.0 - sa)) / oa
    og_ = (src[1] * sa + dg * da * (1.0 - sa)) / oa
    ob_ = (src[2] * sa + db * da * (1.0 - sa)) / oa
    return (or_, og_, ob_, oa)


def render_haiku_png(size: int, is_round: bool = False) -> bytes:
    """Render an anti-aliased RGBA PNG of the dark 5-7-5 haiku icon (white/cyan/white)."""
    size = max(16, min(size, 512))
    bg = (0x0D, 0x11, 0x17)
    white = (0xFF, 0xFF, 0xFF)
    cyan = (0x29, 0xB6, 0xF6)
    aa = 1.25 / size  # smooth ~1.25px SDF feather

    cx = 0.5
    cy = 0.5
    # 5-7-5 pill geometry in normalized [0..1] coordinates
    bar_h = 0.088
    bar_hh = bar_h * 0.5
    bar_r = bar_hh
    gap = 0.095
    w5_hw = 0.195
    w7_hw = 0.295
    y1 = cy - bar_h - gap
    y2 = cy
    y3 = cy + bar_h + gap

    raw = bytearray()
    for y in range(size):
        raw.append(0)  # PNG filter type None
        py = (y + 0.5) / size
        for x in range(size):
            px = (x + 0.5) / size
            if is_round:
                d_bg = math.hypot(px - cx, py - cy) - 0.46
            else:
                d_bg = _sd_rounded_box(px, py, cx, cy, 0.45, 0.45, 0.12)
            cov_bg = max(0.0, min(1.0, 0.5 - d_bg / aa))
            px_rgba = (0.0, 0.0, 0.0, 0.0)
            if cov_bg > 0.0:
                px_rgba = _blend(px_rgba, bg, cov_bg)
                d1 = _sd_rounded_box(px, py, cx, y1, w5_hw, bar_hh, bar_r)
                d2 = _sd_rounded_box(px, py, cx, y2, w7_hw, bar_hh, bar_r)
                d3 = _sd_rounded_box(px, py, cx, y3, w5_hw, bar_hh, bar_r)
                px_rgba = _blend(px_rgba, white, max(0.0, min(1.0, 0.5 - d1 / aa)) * cov_bg)
                px_rgba = _blend(px_rgba, cyan, max(0.0, min(1.0, 0.5 - d2 / aa)) * cov_bg)
                px_rgba = _blend(px_rgba, white, max(0.0, min(1.0, 0.5 - d3 / aa)) * cov_bg)
            raw.extend((
                int(max(0, min(255, round(px_rgba[0])))),
                int(max(0, min(255, round(px_rgba[1])))),
                int(max(0, min(255, round(px_rgba[2])))),
                int(max(0, min(255, round(px_rgba[3] * 255.0)))),
            ))

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")


def _density_icon_size(dir_name: str) -> int:
    name = dir_name.lower()
    if "xxxhdpi" in name:
        return 192
    if "xxhdpi" in name:
        return 144
    if "xhdpi" in name:
        return 96
    if "hdpi" in name:
        return 72
    if "mdpi" in name:
        return 48
    return 192


def patch_logo(root: Path) -> None:
    """Replace Telegram launcher & splash icons (XML + raster PNG/WEBP + splash styles) with dark 5-7-5 haiku logo."""
    written_drawables = 0
    overridden_launchers = 0
    overridden_rasters = 0
    overridden_splash = 0
    png_cache: dict[tuple[int, bool], bytes] = {}

    def get_png(size: int, is_round: bool) -> bytes:
        key = (size, is_round)
        if key not in png_cache:
            png_cache[key] = render_haiku_png(size, is_round)
        return png_cache[key]

    launcher_raster_re = re.compile(
        r'^(?:ic_launcher(?:_beta|_round|_dr|_legacy|_background|_foreground)?|splash_icon|ic_splash|logo_large|logo_middle)\.(png|webp)$',
        re.IGNORECASE,
    )
    fg_xml_names = {"ic_launcher_foreground.xml", "ic_launcher_fg.xml", "ic_launcher_beta_foreground.xml"}
    bg_xml_names = {"ic_launcher_background.xml", "ic_launcher_bg.xml", "ic_launcher_beta_background.xml"}
    mono_xml_names = {"ic_launcher_monochrome.xml", "ic_launcher_beta_monochrome.xml"}
    full_xml_re = re.compile(
        r'^(?:ic_launcher_dr|ic_launcher_round|ic_launcher|ic_launcher_beta|logo_middle|logo_large|ic_logo_sp|telegram_logo|ic_telegram_logo)\.xml$',
        re.IGNORECASE,
    )
    splash_xml_re = re.compile(r'^(?:splash.*|ic_splash.*)\.xml$', re.IGNORECASE)

    for res_dir in sorted(root.glob("TMessagesProj*/src/main/res")):
        if not res_dir.is_dir():
            continue
        drawable_dir = res_dir / "drawable"
        drawable_dir.mkdir(parents=True, exist_ok=True)
        (drawable_dir / "ic_haiku_logo_bg.xml").write_text(HAIKU_LOGO_BG_XML, encoding="utf-8")
        (drawable_dir / "ic_haiku_logo_fg.xml").write_text(HAIKU_LOGO_FG_XML, encoding="utf-8")
        (drawable_dir / "ic_haiku_logo_monochrome.xml").write_text(HAIKU_LOGO_MONO_XML, encoding="utf-8")
        (drawable_dir / "ic_haiku_settings.xml").write_text(HAIKU_SETTINGS_ICON_XML, encoding="utf-8")
        (drawable_dir / "ic_haiku_splash.xml").write_text(HAIKU_SPLASH_ICON_XML, encoding="utf-8")
        written_drawables += 1

        # 1. Override adaptive icon XMLs under any mipmap-anydpi* directory
        for anydpi_dir in sorted(res_dir.glob("mipmap-anydpi*")):
            if not anydpi_dir.is_dir():
                continue
            for xml_file in sorted(anydpi_dir.glob("ic_launcher*.xml")):
                xml_file.write_text(HAIKU_ADAPTIVE_ICON_XML, encoding="utf-8")
                overridden_launchers += 1
        default_anydpi = res_dir / "mipmap-anydpi-v26"
        if not default_anydpi.exists() and res_dir.parent.parent.name in ("TMessagesProj", "TMessagesProj_App"):
            default_anydpi.mkdir(parents=True, exist_ok=True)
            (default_anydpi / "ic_launcher.xml").write_text(HAIKU_ADAPTIVE_ICON_XML, encoding="utf-8")
            (default_anydpi / "ic_launcher_round.xml").write_text(HAIKU_ADAPTIVE_ICON_XML, encoding="utf-8")
            overridden_launchers += 2

        # 2. Override raster launcher/splash PNG/WEBP files across mipmap-* and drawable-*
        for sub in sorted(res_dir.iterdir()):
            if not sub.is_dir():
                continue
            is_mipmap = sub.name.startswith("mipmap-") and "anydpi" not in sub.name
            is_drawable = sub.name.startswith("drawable")
            if not (is_mipmap or is_drawable):
                continue
            for asset in sorted(sub.iterdir()):
                if not asset.is_file():
                    continue
                if is_drawable and asset.suffix.lower() == ".xml":
                    if asset.name in fg_xml_names:
                        asset.write_text(HAIKU_LOGO_FG_XML, encoding="utf-8")
                        overridden_splash += 1
                    elif asset.name in bg_xml_names:
                        asset.write_text(HAIKU_LOGO_BG_XML, encoding="utf-8")
                        overridden_splash += 1
                    elif asset.name in mono_xml_names:
                        asset.write_text(HAIKU_LOGO_MONO_XML, encoding="utf-8")
                        overridden_splash += 1
                    elif splash_xml_re.match(asset.name):
                        asset.write_text(HAIKU_SPLASH_ICON_XML, encoding="utf-8")
                        overridden_splash += 1
                    elif full_xml_re.match(asset.name):
                        asset.write_text(HAIKU_SPLASH_ICON_XML if "dr" in asset.name or "round" in asset.name else HAIKU_LOGO_FULL_XML, encoding="utf-8")
                        overridden_splash += 1
                elif launcher_raster_re.match(asset.name):
                    sz = _density_icon_size(sub.name)
                    lname = asset.name.lower()
                    target_png = asset.with_suffix(".png")
                    if "background" in lname:
                        # Solid dark #0D1117 PNG so layered foregrounds never double-draw bars
                        raw_bg = bytearray()
                        row = b"\x00" + (b"\x0d\x11\x17\xff" * sz)
                        for _ in range(sz):
                            raw_bg.extend(row)
                        ihdr = struct.pack(">IIBBBBB", sz, sz, 8, 6, 0, 0, 0)
                        def _chk(tag: bytes, data: bytes) -> bytes:
                            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
                        target_png.write_bytes(b"\x89PNG\r\n\x1a\n" + _chk(b"IHDR", ihdr) + _chk(b"IDAT", zlib.compress(bytes(raw_bg), 9)) + _chk(b"IEND", b""))
                    else:
                        is_rnd = "round" in lname or "splash" in lname or "_dr" in lname
                        target_png.write_bytes(get_png(sz, is_rnd))
                    if asset.suffix.lower() == ".webp" and asset.exists():
                        asset.unlink()
                    overridden_rasters += 1

        # 3. Override Android 12+ windowSplashScreenAnimatedIcon in styles/themes XMLs
        for values_dir in sorted(res_dir.glob("values*")):
            if not values_dir.is_dir():
                continue
            for st in sorted(values_dir.glob("*.xml")):
                if "style" not in st.name.lower() and "theme" not in st.name.lower():
                    continue
                st_text = st.read_text(encoding="utf-8")
                if "windowSplashScreenAnimatedIcon" in st_text:
                    new_st = re.sub(
                        r'(<item\s+name="(?:android:)?windowSplashScreenAnimatedIcon"[^>]*>)[^<]+(</item>)',
                        r'\g<1>@drawable/ic_haiku_splash\g<2>',
                        st_text,
                    )
                    if new_st != st_text:
                        st.write_text(new_st, encoding="utf-8")
                        overridden_splash += 1
                        print(f"[HaikuGram] Updated splash icon theme ref in {st.relative_to(root)}")

    print(
        f"[HaikuGram] Installed 5-7-5 haiku logo in {written_drawables} res dir(s) "
        f"(adaptive XML={overridden_launchers}, rasters={overridden_rasters}, splash/vector={overridden_splash})."
    )


def patch_abi_filters(root: Path, single_abi: Optional[str]) -> None:
    if not single_abi or single_abi.lower() == "all":
        print("[HaikuGram] Keeping all ABI filters (full multi-arch build).")
        return
    for gf in sorted(root.glob("TMessagesProj*/build.gradle*")):
        if not gf.is_file():
            continue
        text = gf.read_text(encoding="utf-8")
        new_text = re.sub(
            r'(abiFilters\s+)[^\r\n{}()]+',
            rf'\g<1>"{single_abi}"',
            text,
        )
        nested_args = r'(?:\([^)]*\)|[^()])*'
        if gf.suffix == ".kts":
            new_text = re.sub(
                rf'(abiFilters\.addAll\s*\(){nested_args}(\))',
                rf'\g<1>listOf("{single_abi}")\g<2>',
                new_text,
                flags=re.DOTALL,
            )
            new_text = re.sub(
                rf'(abiFilters(?:\.add)?\s*\(){nested_args}(\))',
                rf'\g<1>"{single_abi}"\g<2>',
                new_text,
                flags=re.DOTALL,
            )
        else:
            new_text = re.sub(
                rf'(abiFilters\.addAll\s*\(){nested_args}(\))',
                rf'\g<1>["{single_abi}"]\g<2>',
                new_text,
                flags=re.DOTALL,
            )
            new_text = re.sub(
                rf'(abiFilters(?:\.add)?\s*\(){nested_args}(\))',
                rf'\g<1>"{single_abi}"\g<2>',
                new_text,
                flags=re.DOTALL,
            )
        new_text = re.sub(
            r'(include\s+)(?:["\'](?:armeabi-v7a|arm64-v8a|x86|x86_64)["\'](?:\s*,\s*)?)+',
            rf'\g<1>"{single_abi}"',
            new_text,
            flags=re.DOTALL,
        )
        new_text = re.sub(
            r'["\']armeabi-v7a["\']\s*,\s*["\']arm64-v8a["\'](?:\s*,\s*["\'](?:x86|x86_64)["\'])*',
            f'"{single_abi}"',
            new_text,
        )
        new_text = re.sub(
            r'["\']x86["\']\s*,\s*["\']x86_64["\']\s*,\s*["\']armeabi-v7a["\']\s*,\s*["\']arm64-v8a["\']',
            f'"{single_abi}"',
            new_text,
        )
        if new_text != text:
            gf.write_text(new_text, encoding="utf-8")
            print(f"[HaikuGram] Restricted ABI config in {gf.relative_to(root)} -> {single_abi}")

    # Disable multi-GB DWARF debug symbols in native CMakeLists to save disk & speed up compiling/linking.
    cmake = root / "TMessagesProj/jni/CMakeLists.txt"
    if cmake.exists():
        ctext = cmake.read_text(encoding="utf-8")
        if "HAIKUGRAM_STRIP_DEBUG" not in ctext:
            snippet = (
                "\n# HAIKUGRAM_STRIP_DEBUG: keep native .cxx build lean and faster on CI runners\n"
                "set(CMAKE_C_FLAGS \"${CMAKE_C_FLAGS} -g0\")\n"
                "set(CMAKE_CXX_FLAGS \"${CMAKE_CXX_FLAGS} -g0\")\n"
                "set(CMAKE_C_FLAGS_DEBUG \"${CMAKE_C_FLAGS_DEBUG} -g0\")\n"
                "set(CMAKE_CXX_FLAGS_DEBUG \"${CMAKE_CXX_FLAGS_DEBUG} -g0\")\n"
                "add_compile_options(-g0)\n"
            )
            anchor = re.search(r'(?m)^[ \t]*project\s*\([^)]*\)[ \t]*$', ctext)
            if not anchor:
                anchor = re.search(r'(?m)^[ \t]*cmake_minimum_required\s*\([^)]*\)[ \t]*$', ctext)
            if anchor:
                new_ctext = ctext[:anchor.end()] + "\n" + snippet + ctext[anchor.end():]
            else:
                new_ctext = snippet + "\n" + ctext
            cmake.write_text(new_ctext, encoding="utf-8")
            print("[HaikuGram] Added -g0 flags to TMessagesProj/jni/CMakeLists.txt (post-project override)")


def patch_branding(root: Path, app_name: str) -> int:
    """Replace 'Telegram'/'Телеграм' with app_name (default: 'haiku') across ALL strings.xml and UI literals."""
    safe_name = xml_escape(app_name)
    patched = 0
    exact_app_keys = ("AppName", "Page1Title")
    tg_word_re = re.compile(r'(?<![.@/a-zA-Z0-9_])(?:Telegram|TELEGRAM|Телеграм|телеграм)(?![.@/a-zA-Z0-9_])')

    def replace_tg_in_value(val: str) -> str:
        # Preserve URLs, t.me links, telegram.org/me, email addresses, @mentions, and inline XML/HTML tags
        parts = re.split(r'(https?://\S+|t\.me/\S+|telegram\.(?:org|me)\S*|[\w.+-]+@[\w.-]+\.\w+|@[A-Za-z0-9_]+|<[^>]+>)', val)
        return ''.join(
            p if (
                p.startswith(('http://', 'https://', 't.me/', 'telegram.', '<', '@'))
                or ('@' in p and '.' in p)
            )
            else tg_word_re.sub(safe_name, p)
            for p in parts
        )

    string_tag_re = re.compile(
        r'(<string\s+name="([^"]+)"(?:\s+[^>]*)?>)(.*?)(</string>)',
        re.DOTALL,
    )

    for xml_path in sorted(root.glob("TMessagesProj*/src/main/res/values*/strings.xml")):
        text = xml_path.read_text(encoding="utf-8")

        def _repl(m: re.Match) -> str:
            open_tag, key, body, close_tag = m.group(1), m.group(2), m.group(3), m.group(4)
            if key in exact_app_keys:
                return f"{open_tag}{safe_name}{close_tag}"
            if key == "AppNameBeta":
                return f"{open_tag}{safe_name} Beta{close_tag}"
            if any(tok in body for tok in ("Telegram", "TELEGRAM", "Телеграм", "телеграм")):
                return f"{open_tag}{replace_tg_in_value(body)}{close_tag}"
            return m.group(0)

        new_text = string_tag_re.sub(_repl, text)
        if new_text != text:
            xml_path.write_text(new_text, encoding="utf-8")
            patched += 1

    # Also patch known hardcoded UI string literals (footer/title) in Java files
    java_targets = [
        root / "TMessagesProj/src/main/java/org/telegram/ui/SettingsActivity.java",
        root / "TMessagesProj/src/main/java/org/telegram/ui/DialogsActivity.java",
        root / "TMessagesProj/src/main/java/org/telegram/ui/LaunchActivity.java",
    ]
    java_patched = 0
    for jf in java_targets:
        if not jf.exists():
            continue
        jt = jf.read_text(encoding="utf-8")
        new_jt = jt.replace('"Telegram for Android', f'"{app_name} for Android')
        new_jt = new_jt.replace('"Telegram для Android', f'"{app_name} для Android')
        new_jt = new_jt.replace('"Telegram Desktop', f'"{app_name} Desktop')
        if new_jt != jt:
            jf.write_text(new_jt, encoding="utf-8")
            java_patched += 1

    print(
        f"[HaikuGram] Branding updated ('Telegram' -> '{app_name}') in {patched} strings.xml file(s) "
        f"and {java_patched} Java UI file(s)."
    )
    return patched


def patch_locale_controller(root: Path) -> None:
    """Intercept LocaleController string getters ('haiku' branding) and getFormatterDay() (seconds in clock)."""
    path = root / "TMessagesProj/src/main/java/org/telegram/messenger/LocaleController.java"
    if not path.exists():
        print("[HaikuGram] Warning: LocaleController.java not found — runtime branding & clock seconds skipped.")
        return
    text = path.read_text(encoding="utf-8")
    changed = False

    # 1) Runtime branding wrappers (independent idempotency check)
    if "getStringInternalHaikuRaw" in text or "brandText(" in text:
        print("[HaikuGram] LocaleController.java already patched for runtime branding.")
    else:
        ann = r'(?:@[\w.]+(?:\s*\([^)]*\))?\s+)*'
        wrappers = [
            (
                rf'public\s+static\s+String\s+getStringInternal\s*\(\s*{ann}(?:final\s+)?String\s+(\w+)\s*,\s*{ann}(?:final\s+)?int\s+(\w+)\s*\)\s*\{{',
                "getStringInternal",
                "getStringInternalHaikuRaw",
                lambda p1, p2: f"public static String getStringInternal(String {p1}, int {p2}) {{ return org.telegram.messenger.HaikuGramConfig.brandText(getStringInternalHaikuRaw({p1}, {p2})); }}",
                True,
            ),
            (
                rf'public\s+static\s+String\s+getServerString\s*\(\s*{ann}(?:final\s+)?String\s+(\w+)\s*\)\s*\{{',
                "getServerString",
                "getServerStringHaikuRaw",
                lambda p1, _: f"public static String getServerString(String {p1}) {{ return org.telegram.messenger.HaikuGramConfig.brandText(getServerStringHaikuRaw({p1})); }}",
                True,
            ),
            (
                rf'private\s+String\s+getStringInternal\s*\(\s*{ann}(?:final\s+)?String\s+(\w+)\s*,\s*{ann}(?:final\s+)?int\s+(\w+)\s*\)\s*\{{',
                "getStringInternal",
                "getStringInternalHaikuRaw",
                lambda p1, p2: f"private String getStringInternal(String {p1}, int {p2}) {{ return org.telegram.messenger.HaikuGramConfig.brandText(getStringInternalHaikuRaw({p1}, {p2})); }}",
                False,
            ),
            (
                rf'private\s+String\s+getStringInternal\s*\(\s*{ann}(?:final\s+)?String\s+(\w+)\s*,\s*{ann}(?:final\s+)?String\s+(\w+)\s*,\s*{ann}(?:final\s+)?int\s+(\w+)\s*\)\s*\{{',
                "getStringInternal",
                "getStringInternalHaikuRaw",
                None,
                False,
            ),
            (
                rf'public\s+static\s+String\s+getString\s*\(\s*{ann}(?:final\s+)?int\s+(\w+)\s*\)\s*\{{',
                "getString",
                "getStringIntHaikuRaw",
                lambda p1, _: f"public static String getString(int {p1}) {{ return org.telegram.messenger.HaikuGramConfig.brandText(getStringIntHaikuRaw({p1})); }}",
                True,
            ),
            (
                rf'public\s+static\s+String\s+getString\s*\(\s*{ann}(?:final\s+)?String\s+(\w+)\s*,\s*{ann}(?:final\s+)?int\s+(\w+)\s*\)\s*\{{',
                "getString",
                "getStringKeyIntHaikuRaw",
                lambda p1, p2: f"public static String getString(String {p1}, int {p2}) {{ return org.telegram.messenger.HaikuGramConfig.brandText(getStringKeyIntHaikuRaw({p1}, {p2})); }}",
                True,
            ),
            (
                rf'public\s+static\s+String\s+getString\s*\(\s*{ann}(?:final\s+)?String\s+(\w+)\s*\)\s*\{{',
                "getString",
                "getStringKeyHaikuRaw",
                lambda p1, _: f"public static String getString(String {p1}) {{ return org.telegram.messenger.HaikuGramConfig.brandText(getStringKeyHaikuRaw({p1})); }}",
                True,
            ),
        ]

        branding_changed = False
        for sig, orig_name, raw_name, builder, is_static in wrappers:
            blk = find_method_block(text, sig)
            if not blk:
                continue
            start_idx, _, _, m = blk
            if builder is not None:
                p1 = m.group(1)
                p2 = m.group(2) if m.lastindex and m.lastindex >= 2 else ""
                header = m.group(0)
                renamed = re.sub(rf'\b{orig_name}\s*\(', f'{raw_name}(', header, count=1)
                if is_static:
                    renamed = re.sub(r'\bpublic\s+static\b', 'private static', renamed, count=1)
                wrapper_code = builder(p1, p2) + "\n\n    "
                text = text[:start_idx] + wrapper_code + renamed + text[m.end():]
            else:
                p1, p2, p3 = m.group(1), m.group(2), m.group(3)
                header = m.group(0)
                renamed = re.sub(rf'\b{orig_name}\s*\(', f'{raw_name}(', header, count=1)
                wrapper_code = (
                    f"private String getStringInternal(String {p1}, String {p2}, int {p3}) {{ "
                    f"return org.telegram.messenger.HaikuGramConfig.brandText({raw_name}({p1}, {p2}, {p3})); }}\n\n    "
                )
                text = text[:start_idx] + wrapper_code + renamed + text[m.end():]
            branding_changed = True
            changed = True
            print(f"[HaikuGram] LocaleController: wrapped {orig_name}() for runtime 'haiku' branding")

        if not branding_changed:
            print("[HaikuGram] Warning: LocaleController string getter anchors not matched.")

    # 2) Seconds-in-clock hook inside getFormatterDay() (independent idempotency check)
    if "isShowSecondsInClockEnabled" in text:
        print("[HaikuGram] LocaleController.java already patched for seconds-in-clock.")
    elif "getFormatterDayWithSeconds(" in text:
        fmt_blk = find_method_block(text, r'public\s+FastDateFormat\s+getFormatterDay\s*\(\s*\)\s*\{')
        if fmt_blk:
            _, open_idx, _, _ = fmt_blk
            inject = (
                "\n        if (org.telegram.messenger.HaikuGramConfig.isShowSecondsInClockEnabled()) {\n"
                "            return getFormatterDayWithSeconds();\n"
                "        }\n"
            )
            text = text[:open_idx + 1] + inject + text[open_idx + 1:]
            changed = True
            print("[HaikuGram] LocaleController: hooked getFormatterDay() -> getFormatterDayWithSeconds()")
        else:
            print("[HaikuGram] Warning: LocaleController.getFormatterDay() anchor not matched.")
    else:
        print("[HaikuGram] Warning: LocaleController.getFormatterDayWithSeconds() not found — clock seconds skipped.")

    if changed:
        path.write_text(text, encoding="utf-8")


def patch_action_bar(root: Path) -> None:
    """Brand ActionBar setTitle/setTitleOverlayText overloads so top headers show 'haiku' instead of 'Telegram'."""
    path = root / "TMessagesProj/src/main/java/org/telegram/ui/ActionBar/ActionBar.java"
    if not path.exists():
        print("[HaikuGram] Warning: ActionBar.java not found — header branding skipped.")
        return
    text = path.read_text(encoding="utf-8")
    if "HAIKU_ACTIONBAR_BRAND_V2" in text:
        print("[HaikuGram] ActionBar.java already patched for header branding (v2).")
        return

    ann = r'(?:@[\w.]+(?:\s*\([^)]*\))?\s+)*'
    patterns = [
        ("CharSequence", rf'public\s+void\s+setTitle\s*\(\s*{ann}(?:final\s+)?CharSequence\s+(\w+)(?:\s*,[^)]*)?\)\s*\{{'),
        ("String", rf'public\s+void\s+setTitle\s*\(\s*{ann}(?:final\s+)?String\s+(\w+)(?:\s*,[^)]*)?\)\s*\{{'),
        ("String", rf'public\s+void\s+setTitleOverlayText\w*\s*\(\s*{ann}(?:final\s+)?String\s+(\w+)(?:\s*,[^)]*)?\)\s*\{{'),
        ("CharSequence", rf'public\s+void\s+setTitleOverlayText\w*\s*\(\s*{ann}(?:final\s+)?CharSequence\s+(\w+)(?:\s*,[^)]*)?\)\s*\{{'),
    ]
    seen_opens = set()
    edits = []
    for ptype, sig in patterns:
        for _, open_brace, close_brace, m in _find_all_method_blocks(text, sig):
            if open_brace in seen_opens:
                continue
            seen_opens.add(open_brace)
            body = text[open_brace:close_brace]
            if "brandCharSequence(" in body:
                continue
            var = m.group(1)
            if ptype == "String":
                stmt = (
                    f"\n        // HAIKU_ACTIONBAR_BRAND_V2\n"
                    f"        if ({var} != null) {{\n"
                    f"            CharSequence _hgBr = org.telegram.messenger.HaikuGramConfig.brandCharSequence({var});\n"
                    f"            if (_hgBr != null) {{ {var} = _hgBr.toString(); }}\n"
                    f"        }}\n"
                )
            else:
                stmt = (
                    f"\n        // HAIKU_ACTIONBAR_BRAND_V2\n"
                    f"        {var} = org.telegram.messenger.HaikuGramConfig.brandCharSequence({var});\n"
                )
            edits.append((open_brace + 1, stmt))

    if not edits:
        if "brandCharSequence(" in text:
            print("[HaikuGram] ActionBar.java: existing branding hooks already present.")
            return
        print("[HaikuGram] Warning: ActionBar.setTitle() anchors not matched.")
        return

    for offset, snippet in sorted(edits, key=lambda x: x[0], reverse=True):
        text = text[:offset] + snippet + text[offset:]
    path.write_text(text, encoding="utf-8")
    print(f"[HaikuGram] ActionBar.java: hooked {len(edits)} setTitle/setTitleOverlayText overload(s) for 'haiku' branding (v2)")


def patch_dialogs_activity_header(root: Path) -> None:
    """Ensure the main chat list header always renders 'haiku' instead of 'Telegram'."""
    path = root / "TMessagesProj/src/main/java/org/telegram/ui/DialogsActivity.java"
    if not path.exists():
        print("[HaikuGram] Warning: DialogsActivity.java not found — header check skipped.")
        return
    text = path.read_text(encoding="utf-8")
    if "ensureHeaderBranded(" in text:
        print("[HaikuGram] DialogsActivity.java already patched for header branding.")
        return

    changed = False
    new_text = re.sub(
        r'(setTitle\s*\(\s*)"(?:Telegram|Телеграм)"(\s*\))',
        r'\1"haiku"\2',
        text,
    )
    new_text = re.sub(
        r'(setText\s*\(\s*)"(?:Telegram|Телеграм)"(\s*(?:,|\)))',
        r'\1"haiku"\2',
        new_text,
    )
    if new_text != text:
        text = new_text
        changed = True

    edits = []
    res_blk = find_method_block(text, r'(?:public|protected)\s+void\s+onResume\s*\(\s*\)\s*\{')
    if res_blk:
        _, res_open, res_close, _ = res_blk
        res_body = text[res_open + 1:res_close]
        sup_m = re.search(r'super\.onResume\s*\(\s*\)\s*;', res_body)
        ins_pos = (res_open + 1 + sup_m.end()) if sup_m else (res_open + 1)
        edits.append((
            ins_pos,
            "\n        org.telegram.messenger.HaikuGramConfig.ensureHeaderBranded(actionBar);\n"
            "        org.telegram.messenger.HaikuGramConfig.ensureFragmentTopHeaderBranded(fragmentView);\n",
        ))
    cv_blk = find_method_block(text, r'(?:public|protected)\s+View\s+createView\s*\(\s*(?:final\s+)?Context\s+\w+\s*\)\s*\{')
    if cv_blk:
        _, cv_open, cv_close, _ = cv_blk
        cv_body = text[cv_open + 1:cv_close]
        idx = cv_body.rfind("return fragmentView;")
        if idx != -1:
            edits.append((
                cv_open + 1 + idx,
                "org.telegram.messenger.HaikuGramConfig.ensureHeaderBranded(actionBar);\n"
                "        org.telegram.messenger.HaikuGramConfig.ensureFragmentTopHeaderBranded(fragmentView);\n        ",
            ))

    if edits:
        for offset, snippet in sorted(edits, key=lambda x: x[0], reverse=True):
            text = text[:offset] + snippet + text[offset:]
        changed = True

    if changed:
        path.write_text(text, encoding="utf-8")
        print("[HaikuGram] DialogsActivity.java: patched main top header to 'haiku' (actionBar + fragmentView)")
    else:
        print("[HaikuGram] Warning: DialogsActivity.java header anchors not matched.")

    # Compact diagnostic for CI logs
    shown = 0
    for ln, line in enumerate(text.splitlines(), 1):
        if any(k in line for k in ("setTitle(", "AppName", "titleTextView")):
            print(f"[HaikuGram]   DialogsActivity:{ln}: {line.strip()[:140]}")
            shown += 1
            if shown >= 15:
                break


def patch_package_id(root: Path, package_id: str) -> None:
    for gf in sorted(root.glob("TMessagesProj*/build.gradle*")):
        if not gf.is_file():
            continue
        text = gf.read_text(encoding="utf-8")
        new_text = re.sub(
            r'(applicationId\s*=?\s*["\'])org\.telegram\.messenger(?:\.web|\.beta)?(["\'])',
            rf'\g<1>{package_id}\g<2>',
            text,
        )
        if new_text != text:
            gf.write_text(new_text, encoding="utf-8")
            print(f"[HaikuGram] Updated applicationId in {gf.relative_to(root)} -> {package_id}")

    for gs_path in root.glob("TMessagesProj*/google-services.json"):
        try:
            data = json.loads(gs_path.read_text(encoding="utf-8"))
            clients = data.get("client", [])
            changed = False
            existing_pkgs = set()
            for c in clients:
                pkg = c.get("client_info", {}).get("android_client_info", {}).get("package_name")
                if pkg:
                    existing_pkgs.add(pkg)
            if package_id not in existing_pkgs and clients:
                clone = copy.deepcopy(clients[0])
                clone.setdefault("client_info", {}).setdefault("android_client_info", {})["package_name"] = package_id
                clients.append(clone)
                changed = True
            beta_pkg = f"{package_id}.beta"
            if beta_pkg not in existing_pkgs and clients:
                clone_b = copy.deepcopy(clients[0])
                clone_b.setdefault("client_info", {}).setdefault("android_client_info", {})["package_name"] = beta_pkg
                clients.append(clone_b)
                changed = True
            if changed:
                gs_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
                print(f"[HaikuGram] Added {package_id} client entry to {gs_path.relative_to(root)}")
        except Exception as exc:
            print(f"[HaikuGram] Warning: could not update {gs_path.relative_to(root)}: {exc}")


def patch_build_vars(root: Path, api_id: Optional[str], api_hash: Optional[str]) -> None:
    clean_id = (api_id or "").strip()
    clean_hash = (api_hash or "").strip()
    if not clean_id or not clean_hash:
        print(
            "[HaikuGram] WARNING: TELEGRAM_API_ID / TELEGRAM_API_HASH not provided! "
            "Upstream BuildVars.java uses a published test key which causes API_ID_PUBLISHED_FLOOD on login. "
            "Set GitHub Actions Secrets TELEGRAM_API_ID & TELEGRAM_API_HASH (or workflow_dispatch inputs).",
            file=sys.stderr,
        )
        return
    if not clean_id.isdigit():
        print(f"[HaikuGram] ERROR: TELEGRAM_API_ID must be numeric (got length {len(clean_id)}).", file=sys.stderr)
        sys.exit(1)
    if len(clean_hash) < 16:
        print(f"[HaikuGram] ERROR: TELEGRAM_API_HASH looks too short (length {len(clean_hash)}).", file=sys.stderr)
        sys.exit(1)

    bv = root / "TMessagesProj/src/main/java/org/telegram/messenger/BuildVars.java"
    if not bv.exists():
        print("[HaikuGram] WARNING: BuildVars.java not found — skipping API credentials injection.", file=sys.stderr)
        return

    text = bv.read_text(encoding="utf-8")
    new_text, id_count = re.subn(
        r'((?:public\s+static\s+(?:final\s+)?int\s+)?\bAPP_ID\s*=\s*)[^;\r\n]+(\s*;)',
        rf'\g<1>{clean_id}\g<2>',
        text,
    )
    new_text, hash_count = re.subn(
        r'((?:public\s+static\s+(?:final\s+)?String\s+)?\bAPP_HASH\s*=\s*)[^;\r\n]+(\s*;)',
        rf'\g<1>"{clean_hash}"\g<2>',
        new_text,
    )
    if id_count == 0 or hash_count == 0:
        print(
            f"[HaikuGram] WARNING: BuildVars.java replacement incomplete (APP_ID matches={id_count}, APP_HASH matches={hash_count}).",
            file=sys.stderr,
        )
    else:
        print(f"[HaikuGram] Injected custom APP_ID ({id_count} site) and APP_HASH ({hash_count} site) into BuildVars.java")
    bv.write_text(new_text, encoding="utf-8")


def write_haiku_classes(root: Path, app_name: str = "haiku") -> None:
    escaped_brand = app_name.replace("\\", "\\\\").replace('"', '\\"')
    cfg_java = HAIKUGRAM_CONFIG_JAVA.replace("__HAIKU_APP_BRAND__", escaped_brand)
    cfg = root / "TMessagesProj/src/main/java/org/telegram/messenger/HaikuGramConfig.java"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(cfg_java, encoding="utf-8")
    print(f"[HaikuGram] Wrote {cfg.relative_to(root)} (APP_BRAND={app_name})")

    act = root / "TMessagesProj/src/main/java/org/telegram/ui/HaikuSettingsActivity.java"
    act.parent.mkdir(parents=True, exist_ok=True)
    act.write_text(HAIKU_SETTINGS_ACTIVITY_JAVA, encoding="utf-8")
    print(f"[HaikuGram] Wrote {act.relative_to(root)}")


def patch_message_object(root: Path) -> None:
    path = root / "TMessagesProj/src/main/java/org/telegram/messenger/MessageObject.java"
    if not path.exists():
        print("[HaikuGram] ERROR: MessageObject.java not found!", file=sys.stderr)
        sys.exit(1)
    text = path.read_text(encoding="utf-8")
    changed = False

    if "isHaikuDeleted()" not in text:
        anchor = re.search(r'public\s+class\s+MessageObject\s*\{', text)
        if not anchor:
            print("[HaikuGram] ERROR: Could not locate class MessageObject.", file=sys.stderr)
            sys.exit(1)
        injection = (
            "\n    // HaikuGram: local soft-deletion state\n"
            "    public boolean haikuDeleted = false;\n"
            "    public boolean isHaikuDeleted() {\n"
            "        return haikuDeleted || org.telegram.messenger.HaikuGramConfig.isDeleted(currentAccount, getDialogId(), getId());\n"
            "    }\n"
        )
        text = text[:anchor.end()] + injection + text[anchor.end():]
        changed = True
        print("[HaikuGram] Patched MessageObject.java (added haikuDeleted + isHaikuDeleted())")

    if "restoreLocalCustomEmoji" not in text:
        # Restore sender's local custom emojis right after messageOwner is assigned inside a constructor/method
        pattern = re.compile(r'(\bthis\.messageOwner\s*=\s*message\s*;|\bmessageOwner\s*=\s*message\s*;)')
        for m in pattern.finditer(text):
            ctx_before = text[max(0, m.start() - 500):m.start()]
            if "static " in ctx_before.splitlines()[-1] if ctx_before.splitlines() else False:
                continue
            hook = (
                "\n        if (messageOwner != null) {\n"
                "            try { org.telegram.messenger.HaikuGramConfig.restoreLocalCustomEmoji(currentAccount, getDialogId(), messageOwner); } catch (Throwable ignore) {}\n"
                "        }"
            )
            text = text[:m.end()] + hook + text[m.end():]
            changed = True
            print("[HaikuGram] Patched MessageObject.java (restores local custom emoji on load)")
            break
        else:
            print("[HaikuGram] Warning: Could not find messageOwner assignment in MessageObject.java for local emoji.")

    if "HAIKU_ZALGO_HOOK" not in text:
        anchor = re.search(r'public\s+class\s+MessageObject\s*\{', text)
        if anchor:
            helper = (
                "\n    // HAIKU_ZALGO_HOOK: strip excessive combining marks from displayed messageText without mutating messageOwner.message\n"
                "    private void haikuSanitizeZalgoText() {\n"
                "        try {\n"
                "            if (org.telegram.messenger.HaikuGramConfig.isZalgoFilterEnabled() && messageText != null && messageText.length() > 0) {\n"
                "                CharSequence _hz = org.telegram.messenger.HaikuGramConfig.stripZalgoCharSequence(messageText);\n"
                "                if (_hz != null && _hz != messageText) {\n"
                "                    messageText = _hz;\n"
                "                }\n"
                "            }\n"
                "        } catch (Throwable ignore) {}\n"
                "    }\n"
            )
            text = text[:anchor.end()] + helper + text[anchor.end():]
            zalgo_edits = []
            for _, open_b, close_b, _ in _find_all_method_blocks(
                text,
                r'\b(?:public|protected|private)\s+void\s+generateLayout\s*\([^)]*\)\s*\{',
            ):
                if "haikuSanitizeZalgoText(" not in text[open_b:close_b]:
                    zalgo_edits.append((open_b + 1, "\n        haikuSanitizeZalgoText();\n"))
            for offset, snippet in sorted(zalgo_edits, key=lambda x: x[0], reverse=True):
                text = text[:offset] + snippet + text[offset:]
            changed = True
            print(f"[HaikuGram] Patched MessageObject.java (Zalgo filter hook, {len(zalgo_edits)} generateLayout overload(s))")

    if changed:
        path.write_text(text, encoding="utf-8")


def patch_messages_storage(root: Path) -> None:
    path = root / "TMessagesProj/src/main/java/org/telegram/messenger/MessagesStorage.java"
    if not path.exists():
        print("[HaikuGram] ERROR: MessagesStorage.java not found!", file=sys.stderr)
        sys.exit(1)
    text = path.read_text(encoding="utf-8")
    if "HaikuGramConfig." in text:
        print("[HaikuGram] MessagesStorage.java already patched.")
        return

    changed = False
    open_db = find_method_block(text, r'public\s+void\s+openDatabase\s*\([^)]*\)\s*\{')
    if open_db:
        _, open_brace, close_brace, _ = open_db
        body = text[open_brace:close_brace]
        hook = "\n        try { org.telegram.messenger.HaikuGramConfig.ensureTable(database, currentAccount); } catch (Throwable ignore) {}\n"
        if "ensureTable" not in body:
            text = text[:close_brace] + hook + text[close_brace:]
            changed = True
            print("[HaikuGram] MessagesStorage: hooked ensureTable() in openDatabase()")

    for sig in [
        r'(?:private|public)\s+(?:ArrayList<Long>|void)\s+markMessagesAsDeletedInternal\s*\(([^)]*)\)\s*\{',
        r'(?:private|public)\s+(?:ArrayList<Long>|void)\s+markMessagesAsDeleted\s*\(([^)]*)\)\s*\{',
    ]:
        block = find_method_block(text, sig)
        if not block:
            continue
        _, open_brace, close_brace, m = block
        params = m.group(1)
        body = text[open_brace:close_brace]
        if "HaikuGramConfig.recordDeleted" in body:
            continue

        dialog_match = re.search(r'\blong\s+(\w+)', params)
        list_match = re.search(r'(?:ArrayList|List)<Integer>\s+(\w+)', params)
        if not list_match:
            continue
        dialog_var = dialog_match.group(1) if dialog_match else "0L"
        list_var = list_match.group(1)
        is_void = "void " in m.group(0)
        return_stmt = "return;" if is_void else "return new ArrayList<>();"

        guard = (
            "\n        // HaikuGram: intercept permanent deletion and mark locally in SQLite instead\n"
            f"        if (org.telegram.messenger.HaikuGramConfig.isKeepDeletedEnabled() && {list_var} != null && !{list_var}.isEmpty()) {{\n"
            f"            org.telegram.messenger.HaikuGramConfig.recordDeleted(database, currentAccount, {dialog_var}, {list_var});\n"
            f"            {return_stmt}\n"
            "        }\n"
        )
        text = text[:open_brace + 1] + guard + text[open_brace + 1:]
        changed = True
        print(f"[HaikuGram] MessagesStorage: intercepted deletion method ({m.group(0).strip()})")

    if changed:
        path.write_text(text, encoding="utf-8")
    else:
        print("[HaikuGram] Warning: Could not match standard deletion signatures in MessagesStorage.java.")


def patch_connections_manager(root: Path) -> None:
    """Hook ConnectionsManager.sendRequestInternal to enforce Ghost Mode (offline + no typing/read receipts)."""
    path = root / "TMessagesProj/src/main/java/org/telegram/tgnet/ConnectionsManager.java"
    if not path.exists():
        print("[HaikuGram] Warning: ConnectionsManager.java not found — Ghost Mode hook skipped.")
        return
    text = path.read_text(encoding="utf-8")
    if "shouldDropGhostRequest" in text:
        if "new org.telegram.tgnet.TLRPC.TL_boolTrue()" in text:
            upgraded = re.sub(
                r'try\s*\{\s*(\w+)\.run\(new org\.telegram\.tgnet\.TLRPC\.TL_boolTrue\(\),\s*null\);\s*\}\s*catch\s*\(Throwable ignore\)\s*\{\}',
                r'try { org.telegram.tgnet.TLObject haikuBt = org.telegram.messenger.HaikuGramConfig.createBoolTrue(); if (haikuBt != null) { \1.run(haikuBt, null); } } catch (Throwable ignore) {}',
                text,
            )
            if upgraded != text:
                path.write_text(upgraded, encoding="utf-8")
                print("[HaikuGram] ConnectionsManager.java: upgraded TL_boolTrue callback to reflection helper")
                return
        print("[HaikuGram] ConnectionsManager.java already patched for Ghost Mode.")
        return

    block = find_method_block(
        text,
        r'private\s+void\s+sendRequestInternal\s*\(\s*(?:final\s+)?(?:TLObject|TLMethod(?:<[^>]*>)?)\s+(\w+)\s*,\s*(?:final\s+)?RequestDelegate\s+(\w+)[^)]*\)\s*\{',
    )
    if not block:
        print("[HaikuGram] Warning: Could not locate sendRequestInternal in ConnectionsManager.java.")
        return

    _, open_brace, _, m = block
    obj_var = m.group(1)
    cb_var = m.group(2)
    guard = (
        "\n        // HaikuGram: Ghost Mode request filter (fully qualified, no brittle TLRPC subclass imports)\n"
        f"        if (org.telegram.messenger.HaikuGramConfig.shouldDropGhostRequest({obj_var})) {{\n"
        f"            if ({cb_var} != null && org.telegram.messenger.HaikuGramConfig.shouldSendBoolTrueOnDrop({obj_var})) {{\n"
        f"                try {{ org.telegram.tgnet.TLObject haikuBt = org.telegram.messenger.HaikuGramConfig.createBoolTrue(); if (haikuBt != null) {{ {cb_var}.run(haikuBt, null); }} }} catch (Throwable ignore) {{}}\n"
        "            }\n"
        "            return;\n"
        "        }\n"
    )
    text = text[:open_brace + 1] + guard + text[open_brace + 1:]
    path.write_text(text, encoding="utf-8")
    print("[HaikuGram] ConnectionsManager.java: hooked Ghost Mode request filter")


def patch_user_config(root: Path) -> None:
    """Allow local custom emoji selection when Local Premium is enabled."""
    path = root / "TMessagesProj/src/main/java/org/telegram/messenger/UserConfig.java"
    if not path.exists():
        print("[HaikuGram] Warning: UserConfig.java not found — Local Premium hook skipped.")
        return
    text = path.read_text(encoding="utf-8")
    if "isLocalPremiumEnabled" in text:
        print("[HaikuGram] UserConfig.java already patched for Local Premium.")
        return

    block = find_method_block(text, r'public\s+boolean\s+isPremium\s*\(\s*\)\s*\{')
    if not block:
        print("[HaikuGram] Warning: Could not locate isPremium() in UserConfig.java.")
        return

    _, open_brace, _, _ = block
    guard = (
        "\n        if (org.telegram.messenger.HaikuGramConfig.isLocalPremiumEnabled()) {\n"
        "            return true;\n"
        "        }\n"
    )
    text = text[:open_brace + 1] + guard + text[open_brace + 1:]
    path.write_text(text, encoding="utf-8")
    print("[HaikuGram] UserConfig.java: hooked isPremium() for Local Premium")


def patch_send_messages_helper(root: Path) -> None:
    """Capture outgoing TL_messageEntityCustomEmoji so the sender keeps seeing them locally."""
    path = root / "TMessagesProj/src/main/java/org/telegram/messenger/SendMessagesHelper.java"
    if not path.exists():
        print("[HaikuGram] Warning: SendMessagesHelper.java not found — outgoing local emoji hook skipped.")
        return
    text = path.read_text(encoding="utf-8")
    if "capturePendingCustomEmoji" in text:
        print("[HaikuGram] SendMessagesHelper.java already patched.")
        return

    # Hook sendMessage(SendMessageParams) only where params.peer, params.message, params.entities exist
    pattern = re.compile(r'(reqSend\.entities\s*=\s*params\.entities\s*;)')
    m = pattern.search(text)
    if m:
        window = text[max(0, m.start() - 2500):min(len(text), m.end() + 1000)]
        if "params.peer" in window and "params.message" in window and "currentAccount" in text:
            text = (
                text[:m.end()]
                + "\n                try { org.telegram.messenger.HaikuGramConfig.capturePendingCustomEmoji(currentAccount, params.peer, params.message, params.entities); } catch (Throwable ignore) {}"
                + text[m.end():]
            )
            path.write_text(text, encoding="utf-8")
            print("[HaikuGram] SendMessagesHelper.java: hooked outgoing custom emoji capture")
            return
        print("[HaikuGram] Warning: SendMessagesHelper params context incomplete; local emoji capture skipped.")
        return

    print("[HaikuGram] Warning: SendMessagesHelper.java send anchor not matched; local emoji capture skipped.")


def patch_chat_message_cell(root: Path) -> None:
    path = root / "TMessagesProj/src/main/java/org/telegram/ui/Cells/ChatMessageCell.java"
    if not path.exists():
        print("[HaikuGram] ERROR: ChatMessageCell.java not found!", file=sys.stderr)
        sys.exit(1)
    text = path.read_text(encoding="utf-8")
    changed = False

    # 1) Wrap onDraw(Canvas) with 50% opacity for deleted messages
    if "onDrawHaikuInner" in text:
        print("[HaikuGram] ChatMessageCell.java already wrapped onDraw().")
    else:
        on_draw = find_method_block(
            text,
            r'(@Override\s+)?protected\s+void\s+onDraw\s*\(\s*Canvas\s+(\w+)\s*\)\s*\{',
        )
        if on_draw:
            start_idx, _, _, m = on_draw
            canvas_var = m.group(2)
            orig_header = m.group(0)
            renamed_header = re.sub(
                r'(@Override\s+)?protected\s+void\s+onDraw',
                'private void onDrawHaikuInner',
                orig_header,
            )
            wrapper = (
                "@Override\n"
                f"    protected void onDraw(Canvas {canvas_var}) {{\n"
                "        if (currentMessageObject != null && currentMessageObject.isHaikuDeleted()) {\n"
                f"            int _hgSave = {canvas_var}.saveLayerAlpha(0, 0, getWidth(), getHeight(), 128);\n"
                "            try {\n"
                f"                onDrawHaikuInner({canvas_var});\n"
                "            } finally {\n"
                f"                {canvas_var}.restoreToCount(_hgSave);\n"
                "            }\n"
                "        } else {\n"
                f"            onDrawHaikuInner({canvas_var});\n"
                "        }\n"
                "    }\n\n"
                "    "
            )
            text = text[:start_idx] + wrapper + renamed_header + text[m.end():]
            changed = True
            print("[HaikuGram] ChatMessageCell: wrapped onDraw(Canvas) with 50% opacity for deleted messages")
        else:
            print("[HaikuGram] Warning: Could not locate onDraw(Canvas) in ChatMessageCell.java")

    # 2) Wrap measureTime(...) to reserve horizontal width for the trash icon so text NEVER overlaps it
    has_time_fields = bool(re.search(r'\btimeWidth\b', text) and re.search(r'\btimeTextWidth\b', text))
    measure_wrapped = "measureTimeHaikuInner" in text
    if measure_wrapped:
        print("[HaikuGram] ChatMessageCell.java already wrapped measureTime().")
    elif has_time_fields:
        mt_blk = find_method_block(
            text,
            r'((?:(?:private|protected|public)\s+)?void\s+measureTime\s*\(\s*([^)]*)\)\s*\{)',
        )
        if mt_blk:
            mt_start, _, _, mt_m = mt_blk
            mt_header = mt_m.group(1)
            mt_params = mt_m.group(2)
            msg_param = re.search(r'\bMessageObject\s+(\w+)', mt_params)
            # Extract argument names to forward to measureTimeHaikuInner(...)
            arg_names = []
            for part in _split_top_level_args(mt_params):
                part = part.strip()
                if not part:
                    continue
                toks = re.findall(r'[A-Za-z_]\w*', part)
                if toks:
                    arg_names.append(toks[-1])
            if msg_param and arg_names:
                msg_var = msg_param.group(1)
                fwd_args = ", ".join(arg_names)
                renamed_mt = re.sub(
                    r'(?:(?:private|protected|public)\s+)?void\s+measureTime\b',
                    'private void measureTimeHaikuInner',
                    mt_header,
                    count=1,
                )
                vis_match = re.match(r'(private|protected|public)\b', mt_header)
                vis = f"{vis_match.group(1)} " if vis_match else ""
                mt_wrapper = (
                    "private boolean haikuMeasuredDeleted = false;\n\n"
                    f"    {vis}void measureTime({mt_params}) {{\n"
                    f"        measureTimeHaikuInner({fwd_args});\n"
                    f"        boolean _hgDel = {msg_var} != null && {msg_var}.isHaikuDeleted();\n"
                    "        haikuMeasuredDeleted = _hgDel;\n"
                    "        if (_hgDel) {\n"
                    "            int _hgPad = org.telegram.messenger.HaikuGramConfig.getTrashReserveWidthPx();\n"
                    "            timeTextWidth += _hgPad;\n"
                    "            timeWidth += _hgPad;\n"
                    "        }\n"
                    "    }\n\n"
                    "    "
                )
                text = text[:mt_start] + mt_wrapper + renamed_mt + text[mt_m.end():]
                measure_wrapped = True
                changed = True
                print("[HaikuGram] ChatMessageCell: wrapped measureTime() to reserve trash icon width")
            else:
                print("[HaikuGram] Warning: Could not parse measureTime() MessageObject parameter in ChatMessageCell.java")
        else:
            print("[HaikuGram] Warning: Could not locate measureTime() in ChatMessageCell.java")
    else:
        print("[HaikuGram] Warning: ChatMessageCell.java missing timeWidth/timeTextWidth — trash width reserve skipped")

    # 3) Draw trash icon inside reserved slot and translate timeLayout right so text & checkmarks NEVER overlap
    if "haikuTrashDrawV2" in text:
        print("[HaikuGram] ChatMessageCell.java already patched for v2 trash layout.")
    else:
        time_draw_pattern = re.compile(r'(\btimeLayout\.draw\s*\(\s*(\w+)\s*\)\s*;)')
        matches = list(time_draw_pattern.finditer(text))
        if matches:
            paint_expr = "org.telegram.ui.ActionBar.Theme.chat_timePaint"
            offset = 0
            for dm in matches:
                cvar = dm.group(2)
                if measure_wrapped:
                    trash_code = (
                        "// haikuTrashDrawV2\n"
                        "        if (currentMessageObject != null && currentMessageObject.isHaikuDeleted()) {\n"
                        "            float _hgSize = org.telegram.messenger.HaikuGramConfig.getTrashIconSizePx();\n"
                        "            float _hgTop = timeLayout != null ? (timeLayout.getHeight() - _hgSize) * 0.5f : org.telegram.messenger.AndroidUtilities.dpf2(1.5f);\n"
                        "            if (haikuMeasuredDeleted) {\n"
                        "                int _hgPad = org.telegram.messenger.HaikuGramConfig.getTrashReserveWidthPx();\n"
                        f"                org.telegram.messenger.HaikuGramConfig.drawTrashIcon({cvar}, 0f, _hgTop, _hgSize, {paint_expr});\n"
                        f"                {cvar}.save();\n"
                        f"                {cvar}.translate(_hgPad, 0f);\n"
                        f"                timeLayout.draw({cvar});\n"
                        f"                {cvar}.restore();\n"
                        "            } else {\n"
                        f"                org.telegram.messenger.HaikuGramConfig.drawTrashIcon({cvar}, -_hgSize - org.telegram.messenger.AndroidUtilities.dpf2(2.5f), _hgTop, _hgSize, {paint_expr});\n"
                        f"                timeLayout.draw({cvar});\n"
                        "            }\n"
                        "        } else {\n"
                        f"            timeLayout.draw({cvar});\n"
                        "        }"
                    )
                else:
                    trash_code = (
                        "// haikuTrashDrawV2\n"
                        "        if (currentMessageObject != null && currentMessageObject.isHaikuDeleted()) {\n"
                        "            float _hgSize = org.telegram.messenger.HaikuGramConfig.getTrashIconSizePx();\n"
                        "            float _hgTop = timeLayout != null ? (timeLayout.getHeight() - _hgSize) * 0.5f : org.telegram.messenger.AndroidUtilities.dpf2(1.5f);\n"
                        f"            org.telegram.messenger.HaikuGramConfig.drawTrashIcon({cvar}, -_hgSize - org.telegram.messenger.AndroidUtilities.dpf2(2.5f), _hgTop, _hgSize, {paint_expr});\n"
                        "        }\n"
                        f"        timeLayout.draw({cvar});"
                    )
                pos_s = dm.start() + offset
                pos_e = dm.end() + offset
                text = text[:pos_s] + trash_code + text[pos_e:]
                offset += len(trash_code) - (dm.end() - dm.start())
            changed = True
            print(f"[HaikuGram] ChatMessageCell: added v2 non-overlapping trash icon ({len(matches)} draw site(s), measure_wrapped={measure_wrapped})")
        else:
            print("[HaikuGram] Warning: timeLayout.draw(canvas) not found in ChatMessageCell.java")

    # 4) Hook setMessageObject(...) for whole-chat auto-translation
    if "HAIKU_AUTO_TRANSLATE_HOOK" in text:
        print("[HaikuGram] ChatMessageCell.java already hooked for auto-translation.")
    else:
        sm_blk = find_method_block(
            text,
            r'public\s+void\s+setMessageObject\s*\(\s*MessageObject\s+(\w+)[^)]*\)\s*\{',
        )
        if sm_blk:
            _, sm_open, _, sm_m = sm_blk
            msg_var = sm_m.group(1)
            hook = (
                "\n        // HAIKU_AUTO_TRANSLATE_HOOK\n"
                f"        try {{ org.telegram.messenger.HaikuGramConfig.maybeAutoTranslateMessage({msg_var}, this); }} catch (Throwable ignore) {{}}\n"
            )
            text = text[:sm_open + 1] + hook + text[sm_open + 1:]
            changed = True
            print("[HaikuGram] ChatMessageCell: hooked setMessageObject() for whole-chat auto-translation")
        else:
            print("[HaikuGram] Warning: Could not locate setMessageObject() in ChatMessageCell.java")

    if changed:
        path.write_text(text, encoding="utf-8")


def _find_all_method_blocks(code: str, signature_regex: str) -> list:
    """Find all methods matching signature_regex and return list of (match_start, open_brace, close_brace, match)."""
    results = []
    for m in re.finditer(signature_regex, code, re.MULTILINE):
        brace_idx = code.find('{', m.end() - 1)
        if brace_idx == -1:
            continue
        between = code[m.end():brace_idx]
        if ';' in between:
            continue
        close_idx = find_matching_brace(code, brace_idx)
        if close_idx != -1:
            results.append((m.start(), brace_idx, close_idx, m))
    return results


def _is_inside_static_nested_class(code: str, pos: int) -> bool:
    """Best-effort check whether pos is inside a 'static class' declaration nested below the outer class."""
    for m in re.finditer(r'\bstatic\s+(?:final\s+|abstract\s+)?class\s+\w+[^{;]*\{', code[:pos]):
        open_b = code.find('{', m.start())
        if open_b != -1 and open_b < pos:
            close_b = find_matching_brace(code, open_b)
            if close_b == -1 or close_b > pos:
                return True
    return False


def _find_messages_deleted_branches(method_body: str, id_var: str) -> list:
    """Return list of (rel_insert_pos, exit_stmt, needs_id_check, label) inside a didReceivedNotification body."""
    found = []
    id_esc = re.escape(id_var)
    token = r'(?:NotificationCenter\.)?messagesDeleted\b'
    cond_match = rf'(?:{id_esc}\s*==\s*{token}|{token}\s*==\s*{id_esc})'

    # 1) if / else if (...) { — inspect condition safely using balanced paren matching
    for m in re.finditer(r'(?:\belse\s+)?\bif\s*\(', method_body):
        open_p = m.end() - 1
        close_p = _find_matching_paren(method_body, open_p)
        if close_p == -1:
            continue
        cond = method_body[open_p + 1:close_p]
        if not re.search(cond_match, cond):
            continue
        # Ensure it's followed by '{'
        after = method_body[close_p + 1:]
        ws_brace = re.match(r'\s*\{', after)
        if not ws_brace:
            continue
        insert_rel = close_p + 1 + ws_brace.end()
        needs_id_check = bool(re.search(r'\|\|', cond))
        label = "if-or" if needs_id_check else ("if-and" if "&&" in cond else "if-eq")
        found.append((insert_rel, "return;", needs_id_check, label))

    # 2) switch case NotificationCenter.messagesDeleted:
    for bm in re.finditer(rf'\bcase\s+{token}\s*:', method_body):
        found.append((bm.end(), "break;", False, "case"))

    return found


def patch_chat_activity(root: Path) -> None:
    """Stop Thanos dust deletion animation & in-memory removal in ChatActivity when Anti-Delete is enabled."""
    path = root / "TMessagesProj/src/main/java/org/telegram/ui/ChatActivity.java"
    if not path.exists():
        print("[HaikuGram] Warning: ChatActivity.java not found — Thanos anti-delete hook skipped.")
        return
    text = path.read_text(encoding="utf-8")
    if "HAIKU_ANTI_DELETE_GUARD" in text:
        print("[HaikuGram] ChatActivity.java already patched for Anti-Delete.")
        return

    ann = r'(?:@\w+(?:\s*\([^)]*\))?\s+)*'
    sig_re = (
        rf'\b(?:public|protected|private)\s+void\s+didReceivedNotification\w*\s*\(\s*'
        rf'{ann}(?:final\s+)?int\s+(\w+)\s*,\s*'
        rf'{ann}(?:final\s+)?int\s+(\w+)\s*,\s*'
        rf'{ann}(?:final\s+)?Object\s*(?:\.\.\.|\[\])\s*(\w+)\s*\)\s*\{{'
    )
    did_blocks = _find_all_method_blocks(text, sig_re)
    if not did_blocks:
        print("[HaikuGram] WARNING: Could not locate any didReceivedNotification* method in ChatActivity.java.")
        for ln, line in enumerate(text.splitlines(), 1):
            if "didReceivedNotification" in line or "messagesDeleted" in line:
                print(f"[HaikuGram]   ChatActivity:{ln}: {line.strip()[:140]}")
        return

    candidates = []
    for start_idx, open_b, close_b, dm in did_blocks:
        body = text[open_b:close_b]
        id_var, acc_var, args_var = dm.group(1), dm.group(2), dm.group(3)
        line_no = text.count("\n", 0, start_idx) + 1
        branches = _find_messages_deleted_branches(body, id_var)
        is_static = _is_inside_static_nested_class(text, start_idx)
        print(
            f"[HaikuGram]   ChatActivity didReceivedNotification@{line_no} "
            f"(len={close_b - open_b}, static_nested={is_static}, branches={len(branches)})"
        )
        if branches and not is_static:
            for rel_end, exit_stmt, needs_id_check, label in branches:
                candidates.append((open_b + rel_end, exit_stmt, needs_id_check, label, id_var, acc_var, args_var))

    if not candidates:
        print("[HaikuGram] WARNING: No messagesDeleted branch found in any non-static didReceivedNotification* method.")
        shown = 0
        for ln, line in enumerate(text.splitlines(), 1):
            if "messagesDeleted" in line or "didReceivedNotification" in line:
                print(f"[HaikuGram]   ChatActivity:{ln}: {line.strip()[:140]}")
                shown += 1
                if shown >= 40:
                    break
        return

    has_dialog_id = bool(re.search(r'\bdialog_id\b', text))
    has_chat_list = bool(re.search(r'\bchatListView\b', text))
    has_chat_adapter = bool(re.search(r'\bchatAdapter\b', text))
    has_messages_list = bool(re.search(r'(?:ArrayList|List)<MessageObject>\s+messages\b', text))
    dict_is_array = bool(re.search(r'SparseArray<MessageObject>\s*\[\]\s*messagesDict\b|SparseArray<MessageObject>\s+messagesDict\s*\[\]', text))
    dict_is_single = (not dict_is_array) and bool(re.search(r'SparseArray<MessageObject>\s+messagesDict\b', text))

    lookup_parts = []
    if dict_is_array:
        lookup_parts.append(
            "if (messagesDict != null) {\n"
            "                                    for (int _hdi = 0; _hdi < messagesDict.length; _hdi++) {\n"
            "                                        if (messagesDict[_hdi] != null) {\n"
            "                                            org.telegram.messenger.MessageObject _htmp = messagesDict[_hdi].get(_hmid);\n"
            "                                            if (_htmp != null) {\n"
            "                                                _htmp.haikuDeleted = true;\n"
            "                                                _hmo = _htmp;\n"
            "                                            }\n"
            "                                        }\n"
            "                                    }\n"
            "                                }"
        )
    elif dict_is_single:
        lookup_parts.append(
            "if (messagesDict != null) {\n"
            "                                    _hmo = messagesDict.get(_hmid);\n"
            "                                    if (_hmo != null) _hmo.haikuDeleted = true;\n"
            "                                }"
        )
    if has_messages_list:
        lookup_parts.append(
            "if (_hmo == null && messages != null) {\n"
            "                                    for (int _hli = 0; _hli < messages.size(); _hli++) {\n"
            "                                        org.telegram.messenger.MessageObject _hcand = messages.get(_hli);\n"
            "                                        if (_hcand != null && _hcand.getId() == _hmid) {\n"
            "                                            _hcand.haikuDeleted = true;\n"
            "                                            _hmo = _hcand;\n"
            "                                        }\n"
            "                                    }\n"
            "                                }"
        )
    lookup_expr = "\n                                ".join(lookup_parts)

    if has_dialog_id:
        dialog_check = "if (_hgChannelId == 0L || -_hgChannelId == dialog_id || _hgChannelId == dialog_id)"
        dialog_expr = "dialog_id"
        channel_match = "(_hgChannelId != 0L && (-_hgChannelId == dialog_id || _hgChannelId == dialog_id))"
    else:
        dialog_check = "if (true)"
        dialog_expr = "(-_hgChannelId)"
        channel_match = "_hgChannelId != 0L"

    refresh_lines = []
    if has_chat_adapter:
        refresh_lines.append("                        if (chatAdapter != null) { chatAdapter.notifyDataSetChanged(); }")
    if has_chat_list:
        refresh_lines.append(
            "                        if (chatListView != null) {\n"
            "                            for (int _ci = 0; _ci < chatListView.getChildCount(); _ci++) {\n"
            "                                android.view.View _cv = chatListView.getChildAt(_ci);\n"
            "                                if (_cv != null) {\n"
            "                                    _cv.setVisibility(android.view.View.VISIBLE);\n"
            "                                    _cv.setAlpha(1.0f);\n"
            "                                    _cv.requestLayout();\n"
            "                                    _cv.invalidate();\n"
            "                                }\n"
            "                            }\n"
            "                            chatListView.invalidate();\n"
            "                        }"
        )
    refresh_block = ("\n".join(refresh_lines) + "\n") if refresh_lines else ""

    # Deduplicate and apply insertions in descending offset order
    seen_pos = set()
    applied = []
    for insert_pos, exit_stmt, needs_id_check, label, id_var, acc_var, args_var in sorted(
        candidates, key=lambda x: x[0], reverse=True
    ):
        if insert_pos in seen_pos:
            continue
        seen_pos.add(insert_pos)
        cond_expr = (
            f"({id_var} == org.telegram.messenger.NotificationCenter.messagesDeleted && org.telegram.messenger.HaikuGramConfig.isKeepDeletedEnabled())"
            if needs_id_check
            else "org.telegram.messenger.HaikuGramConfig.isKeepDeletedEnabled()"
        )
        guard = (
            "\n            // HAIKU_ANTI_DELETE_GUARD: prevent Thanos vaporize animation and live removal\n"
            f"            if ({cond_expr}) {{\n"
            "                try {\n"
            f"                    if ({args_var} != null && {args_var}.length > 0 && {args_var}[0] instanceof java.util.List) {{\n"
            f"                        java.util.List<?> _hgRaw = (java.util.List<?>) {args_var}[0];\n"
            f"                        long _hgChannelId = ({args_var}.length > 1 && {args_var}[1] instanceof Number) ? ((Number) {args_var}[1]).longValue() : 0L;\n"
            f"                        {dialog_check} {{\n"
            "                            java.util.ArrayList<Integer> _hgMatched = new java.util.ArrayList<>();\n"
            "                            for (int _hi = 0; _hi < _hgRaw.size(); _hi++) {\n"
            "                                Object _ho = _hgRaw.get(_hi);\n"
            "                                if (!(_ho instanceof Integer)) continue;\n"
            "                                int _hmid = (Integer) _ho;\n"
            f"                                boolean _hinThisChat = ({channel_match});\n"
            "                                org.telegram.messenger.MessageObject _hmo = null;\n"
            f"                                {lookup_expr}\n"
            "                                if (_hmo != null) {\n"
            "                                    _hmo.haikuDeleted = true;\n"
            "                                    _hinThisChat = true;\n"
            "                                }\n"
            "                                if (_hinThisChat) {\n"
            "                                    _hgMatched.add(_hmid);\n"
            "                                }\n"
            "                            }\n"
            "                            if (!_hgMatched.isEmpty()) {\n"
            f"                                org.telegram.messenger.HaikuGramConfig.recordDeletedAsync({acc_var}, {dialog_expr}, _hgMatched);\n"
            f"{refresh_block}"
            "                            }\n"
            "                        }\n"
            "                    }\n"
            "                } catch (Throwable ignore) {\n"
            "                }\n"
            f"                {exit_stmt}\n"
            "            }\n"
        )
        text = text[:insert_pos] + guard + text[insert_pos:]
        applied.append(label)

    path.write_text(text, encoding="utf-8")
    print(
        f"[HaikuGram] ChatActivity.java: guarded {len(applied)} messagesDeleted branch(es) {applied} "
        f"(dict_array={dict_is_array}, dict_single={dict_is_single}, messages_list={has_messages_list}, adapter={has_chat_adapter})"
    )


def _find_copy_branches(method_body: str, id_var: str) -> list:
    """Return list of (rel_insert_pos, exit_stmt, guard_token_or_none, label) for copy action inside an onItemClick body."""
    found = []
    id_esc = re.escape(id_var)
    copy_token = r'(copy|copy_msg|actionModeCopy|COPY)\b'
    cond_match = rf'(?:{id_esc}\s*==\s*{copy_token}|{copy_token}\s*==\s*{id_esc})'

    # 1) if / else if (...) { — inspect condition with balanced paren matching
    body_candidates = []
    for m in re.finditer(r'(?:\belse\s+)?\bif\s*\(', method_body):
        open_p = m.end() - 1
        close_p = _find_matching_paren(method_body, open_p)
        if close_p == -1:
            continue
        cond = method_body[open_p + 1:close_p]
        after = method_body[close_p + 1:]
        ws_brace = re.match(r'\s*\{', after)
        if not ws_brace:
            continue
        open_b = close_p + 1 + ws_brace.end() - 1
        close_b = find_matching_brace(method_body, open_b)
        branch_body = method_body[open_b:close_b] if close_b != -1 else ""
        cm = re.search(cond_match, cond)
        if cm:
            matched_tok = cm.group(1) or cm.group(2)
            insert_rel = open_b + 1
            needs_id_check = bool(re.search(r'\|\|', cond))
            guard_tok = matched_tok if needs_id_check else None
            label = "if-or" if needs_id_check else ("if-and" if "&&" in cond else "if-eq")
            found.append((insert_rel, "return;", guard_tok, label))
        elif (
            "selectedMessagesCanCopyIds" in branch_body
            and "addToClipboard" in branch_body
        ):
            body_candidates.append((open_b, close_b))

    # 2) switch case copy:
    for bm in re.finditer(rf'\bcase\s+{copy_token}\s*:', method_body):
        found.append((bm.end(), "break;", None, "case"))

    # 3) Only fall back to innermost body-signal if-block when no explicit copy condition/case matched
    if not found and body_candidates:
        for open_b, close_b in body_candidates:
            has_inner = any(
                ob > open_b and (close_b == -1 or (cb != -1 and cb <= close_b))
                for ob, cb in body_candidates
            )
            if not has_inner:
                found.append((open_b + 1, "return;", None, "if-body"))

    return found


def patch_chat_activity_copy_plus(root: Path) -> None:
    """Hook ChatActivity copy action to format multi-select & media/reply copies with HaikuGram Copy+."""
    path = root / "TMessagesProj/src/main/java/org/telegram/ui/ChatActivity.java"
    if not path.exists():
        print("[HaikuGram] Warning: ChatActivity.java not found — Copy+ hook skipped.")
        return
    text = path.read_text(encoding="utf-8")
    if "HAIKU_COPY_PLUS_GUARD" in text:
        print("[HaikuGram] ChatActivity.java already patched for Copy+.")
        return

    has_selected_ids = bool(re.search(r'\bselectedMessagesIds\b', text))
    has_selected_copy_ids = bool(re.search(r'\bselectedMessagesCanCopyIds\b', text))
    if has_selected_ids:
        selected_expr = "selectedMessagesIds"
    elif has_selected_copy_ids:
        selected_expr = "selectedMessagesCanCopyIds"
    else:
        print("[HaikuGram] WARNING: Neither selectedMessagesIds nor selectedMessagesCanCopyIds found in ChatActivity.java — Copy+ hook skipped.")
        return

    acc_expr = "currentAccount" if re.search(r'\bcurrentAccount\b', text) else "0"
    dict_expr = "messagesDict" if re.search(r'\bmessagesDict\b', text) else "null"
    list_expr = "messages" if re.search(r'(?:ArrayList|List)<MessageObject>\s+messages\b', text) else "null"
    if re.search(r'\bclearSelectionMode\s*\(\s*\)', text):
        clear_expr = "() -> clearSelectionMode()"
    elif re.search(r'\bhideActionMode\s*\(\s*\)', text):
        clear_expr = "() -> hideActionMode()"
    else:
        clear_expr = "null"

    ann = r'(?:@\w+(?:\s*\([^)]*\))?\s+)*'
    sig_re = (
        rf'\b(?:public|protected|private)\s+void\s+onItemClick\s*\(\s*'
        rf'{ann}(?:final\s+)?int\s+(\w+)\s*\)\s*\{{'
    )
    click_blocks = _find_all_method_blocks(text, sig_re)

    candidates = []
    for start_idx, open_b, close_b, dm in click_blocks:
        body = text[open_b:close_b]
        id_var = dm.group(1)
        is_static = _is_inside_static_nested_class(text, start_idx)
        if is_static:
            continue
        # Only inspect onItemClick handlers belonging to chat selection/copy logic
        has_context = any(
            tok in body
            for tok in ("selectedMessagesIds", "selectedMessagesCanCopyIds", "addToClipboard")
        )
        if not has_context:
            continue
        branches = _find_copy_branches(body, id_var)
        line_no = text.count("\n", 0, start_idx) + 1
        print(
            f"[HaikuGram]   ChatActivity onItemClick@{line_no} "
            f"(len={close_b - open_b}, branches={len(branches)})"
        )
        for rel_end, exit_stmt, guard_tok, label in branches:
            candidates.append((open_b + rel_end, exit_stmt, guard_tok, label, id_var))

    # Fallback: standalone helper method handling copy when not inline inside onItemClick
    if not candidates:
        helper_sig = rf'\b(?:private|protected|public)\s+void\s+(\w*[Cc]opy\w*)\s*\(\s*\)\s*\{{'
        for start_idx, open_b, close_b, hm in _find_all_method_blocks(text, helper_sig):
            if _is_inside_static_nested_class(text, start_idx):
                continue
            body = text[open_b:close_b]
            if "selectedMessagesCanCopyIds" in body and "addToClipboard" in body:
                line_no = text.count("\n", 0, start_idx) + 1
                print(f"[HaikuGram]   ChatActivity copy helper {hm.group(1)}@{line_no}")
                candidates.append((open_b + 1, "return;", None, f"helper:{hm.group(1)}", "id"))

    if not candidates:
        print("[HaikuGram] WARNING: Could not locate copy branch in ChatActivity.java for Copy+.")
        shown = 0
        for ln, line in enumerate(text.splitlines(), 1):
            if any(
                k in line
                for k in ("selectedMessagesCanCopyIds", "selectedMessagesIds", "addToClipboard", "id == copy")
            ):
                print(f"[HaikuGram]   ChatActivity:{ln}: {line.strip()[:140]}")
                shown += 1
                if shown >= 40:
                    break
        return

    seen_pos = set()
    applied = []
    for insert_pos, exit_stmt, guard_tok, label, id_var in sorted(
        candidates, key=lambda x: x[0], reverse=True
    ):
        if insert_pos in seen_pos:
            continue
        seen_pos.add(insert_pos)
        call_expr = (
            f"org.telegram.messenger.HaikuGramConfig.tryCopyPlus("
            f"{acc_expr}, {selected_expr}, {dict_expr}, {list_expr}, {clear_expr})"
        )
        cond_expr = f"({id_var} == {guard_tok} && {call_expr})" if guard_tok else call_expr
        guard = (
            "\n            // HAIKU_COPY_PLUS_GUARD: enhanced multi-message copy with timestamps, replies and media tags\n"
            f"            if ({cond_expr}) {{\n"
            f"                {exit_stmt}\n"
            "            }\n"
        )
        text = text[:insert_pos] + guard + text[insert_pos:]
        applied.append(label)

    path.write_text(text, encoding="utf-8")
    print(
        f"[HaikuGram] ChatActivity.java: guarded {len(applied)} copy branch(es) {applied} "
        f"(selected={selected_expr}, dict={dict_expr}, list={list_expr}, clear={clear_expr})"
    )


def patch_chat_activity_translate(root: Path) -> None:
    """Add 'Перевести' / 'Показать оригинал' item to ChatActivity message context menu (fillMessageMenu + createMenu)."""
    path = root / "TMessagesProj/src/main/java/org/telegram/ui/ChatActivity.java"
    if not path.exists():
        print("[HaikuGram] Warning: ChatActivity.java not found — Translate menu hook skipped.")
        return
    text = path.read_text(encoding="utf-8")
    if "HAIKU_TRANSLATE_MENU_V2" in text:
        print("[HaikuGram] ChatActivity.java already patched for Translate menu (v2).")
        return

    def _build_translate_add_snippet(items_var: str, opts_var: str, icons_var: str, msg_expr: str, indent: str = "        ") -> str:
        return (
            f"\n{indent}// HAIKU_TRANSLATE_MENU_HOOK HAIKU_TRANSLATE_MENU_V2\n"
            f"{indent}if (org.telegram.messenger.HaikuGramConfig.isTranslateButtonEnabled() && {msg_expr} != null && {items_var} != null && {opts_var} != null && {icons_var} != null && !{opts_var}.contains(99201)) {{\n"
            f"{indent}    int _hgTrIcon = 0;\n"
            f"{indent}    try {{\n"
            f"{indent}        if (getParentActivity() != null) {{\n"
            f'{indent}            _hgTrIcon = getParentActivity().getResources().getIdentifier("msg_translate", "drawable", getParentActivity().getPackageName());\n'
            f"{indent}            if (_hgTrIcon == 0) {{\n"
            f'{indent}                _hgTrIcon = getParentActivity().getResources().getIdentifier("msg_copy", "drawable", getParentActivity().getPackageName());\n'
            f"{indent}            }}\n"
            f"{indent}        }}\n"
            f"{indent}    }} catch (Throwable ignore) {{}}\n"
            f"{indent}    {items_var}.add(org.telegram.messenger.HaikuGramConfig.getTranslateMenuLabel({msg_expr}));\n"
            f"{indent}    {opts_var}.add(99201);\n"
            f"{indent}    {icons_var}.add(_hgTrIcon);\n"
            f"{indent}}}\n"
        )

    def _resolve_int_lists(decls: list) -> tuple:
        opts_var = None
        icons_var = None
        for name in decls:
            low = name.lower()
            if "opt" in low and opts_var is None:
                opts_var = name
            elif "icon" in low and icons_var is None:
                icons_var = name
        if opts_var is None:
            for name in decls:
                low = name.lower()
                if name != icons_var and "color" not in low and "flag" not in low:
                    opts_var = name
                    break
        if icons_var is None:
            for name in decls:
                low = name.lower()
                if name != opts_var and "color" not in low and "flag" not in low:
                    icons_var = name
                    break
        return opts_var, icons_var

    def _parse_params_lists(sig_params: str) -> tuple:
        items_var = None
        int_lists = []
        msg_var = None
        for pm in re.finditer(r'ArrayList\s*<\s*CharSequence\s*>\s+(\w+)', sig_params):
            if items_var is None:
                items_var = pm.group(1)
        for pm in re.finditer(r'ArrayList\s*<\s*Integer\s*>\s+(\w+)', sig_params):
            int_lists.append(pm.group(1))
        mm = re.search(r'\bMessageObject\s+(\w+)', sig_params)
        if mm:
            msg_var = mm.group(1)
        opts_var, icons_var = _resolve_int_lists(int_lists)
        return items_var, opts_var, icons_var, msg_var

    edits = []
    fill_hooks = 0
    menu_hooks = 0

    # Strategy 1: fillMessageMenu(...) — primary message context menu builder in modern Telegram-Android
    for _, fm_open, fm_close, fm_m in _find_all_method_blocks(
        text,
        r'\b(?:private|protected|public)\s+(boolean|void)\s+fillMessageMenu\s*\(([^)]*)\)\s*\{',
    ):
        ret_type = fm_m.group(1)
        params = fm_m.group(2)
        items_var, opts_var, icons_var, msg_var = _parse_params_lists(params)
        if not items_var or not opts_var or not icons_var:
            print(f"[HaikuGram]   fillMessageMenu skipped (params={params[:100]})")
            continue
        body = text[fm_open + 1:fm_close]
        if "99201" in body:
            fill_hooks += 1
            continue
        msg_expr = msg_var if msg_var else "selectedObject"
        snippet = _build_translate_add_snippet(items_var, opts_var, icons_var, msg_expr, "        ")
        if ret_type == "void":
            edits.append((fm_open + 1 + len(body), snippet))
        else:
            # Avoid unreachable statement after `return ...;` in boolean fillMessageMenu
            ret_m = None
            for rm in re.finditer(r'^[ \t]*return\s+[^;]*;', body, re.MULTILINE):
                ret_m = rm
            if ret_m:
                edits.append((fm_open + 1 + ret_m.start(), snippet))
            else:
                last_add = None
                for am in re.finditer(rf'\b{re.escape(icons_var)}\.add\s*\([^;]*\)\s*;', body):
                    last_add = am
                if not last_add:
                    print(f"[HaikuGram]   fillMessageMenu (boolean) skipped — no safe insertion point")
                    continue
                edits.append((fm_open + 1 + last_add.end(), snippet))
        fill_hooks += 1
        print(f"[HaikuGram]   fillMessageMenu matched ({ret_type}): items={items_var}, options={opts_var}, icons={icons_var}, msg={msg_expr}")

    # Strategy 2: createMenu(...) — inspect ALL overloads, match options/icons BY NAME, skip non-message menus
    for _, cm_open, cm_close, cm_m in _find_all_method_blocks(
        text,
        r'\b(?:private|protected|public)\s+(?:boolean|void)\s+createMenu\s*\(([^)]*)\)\s*\{',
    ):
        params = cm_m.group(1)
        body = text[cm_open + 1:cm_close]
        if "99201" in body:
            menu_hooks += 1
            continue
        # Must look like a message menu
        if not any(k in body for k in ("fillMessageMenu", "selectedObject", "OPTION_COPY", "R.string.Copy", "MessageObject")):
            continue
        items_m = re.search(r'ArrayList\s*<\s*CharSequence\s*>\s+(\w+)\s*=', body)
        int_decls = [m.group(1) for m in re.finditer(r'ArrayList\s*<\s*Integer\s*>\s+(\w+)\s*=\s*new\s+ArrayList', body)]
        if not items_m:
            continue
        items_var = items_m.group(1)
        opts_var, icons_var = _resolve_int_lists(int_decls)
        if not opts_var or not icons_var:
            print(f"[HaikuGram]   createMenu skipped (items={items_var}, int_decls={int_decls})")
            continue
        mm = re.search(r'\bMessageObject\s+(\w+)', params)
        msg_expr = f"({mm.group(1)} != null ? {mm.group(1)} : selectedObject)" if mm else "selectedObject"
        # Prefer right after fillMessageMenu(...) call, else before `if (items.isEmpty())`, else after last icons.add
        ins_rel = -1
        fmc_m = re.search(r'\bfillMessageMenu\s*\([^;]*\)\s*;', body)
        if fmc_m:
            ins_rel = fmc_m.end()
        if ins_rel == -1:
            empty_m = re.search(rf'\bif\s*\(\s*{re.escape(items_var)}\.isEmpty\s*\(\s*\)\s*\)', body)
            if empty_m:
                ins_rel = empty_m.start()
        if ins_rel == -1:
            last_add = None
            for am in re.finditer(rf'\b{re.escape(icons_var)}\.add\s*\([^;]*\)\s*;', body):
                last_add = am
            if last_add:
                ins_rel = last_add.end()
        if ins_rel == -1:
            continue
        snippet = _build_translate_add_snippet(items_var, opts_var, icons_var, msg_expr, "        ")
        edits.append((cm_open + 1 + ins_rel, snippet))
        menu_hooks += 1
        print(f"[HaikuGram]   createMenu matched: items={items_var}, options={opts_var}, icons={icons_var}, msg={msg_expr}, after_fill={bool(fmc_m)}")

    # 3) Handle option 99201 inside processSelectedOption(int option)
    proc_added = False
    proc_blk = find_method_block(
        text,
        r'\b(?:private|protected|public)\s+void\s+processSelectedOption\s*\(\s*(?:final\s+)?int\s+(\w+)\s*\)\s*\{',
    )
    if proc_blk:
        _, po_open, po_close, po_m = proc_blk
        opt_var = po_m.group(1)
        if "99201" not in text[po_open:po_close]:
            proc_snippet = (
                "\n        // HAIKU_TRANSLATE_MENU_HOOK HAIKU_TRANSLATE_MENU_V2\n"
                f"        if ({opt_var} == 99201) {{\n"
                "            org.telegram.messenger.HaikuGramConfig.handleTranslateMenuClick(this, selectedObject);\n"
                "            return;\n"
                "        }\n"
            )
            edits.append((po_open + 1, proc_snippet))
            proc_added = True
        else:
            proc_added = True

    if not edits:
        print(f"[HaikuGram] WARNING: ChatActivity.java translate menu anchors not matched (fill={fill_hooks}, menu={menu_hooks}, proc={proc_added}).")
        return

    for offset, snippet in sorted(edits, key=lambda x: x[0], reverse=True):
        text = text[:offset] + snippet + text[offset:]
    path.write_text(text, encoding="utf-8")
    print(f"[HaikuGram] ChatActivity.java: hooked Translate context menu v2 (fillMessageMenu={fill_hooks}, createMenu={menu_hooks}, processSelectedOption={proc_added})")


def patch_chat_activity_quick_replies(root: Path) -> None:
    """Attach Quick Replies floating button & '/' suggestion overlay inside ChatActivity."""
    path = root / "TMessagesProj/src/main/java/org/telegram/ui/ChatActivity.java"
    if not path.exists():
        print("[HaikuGram] WARNING: ChatActivity.java not found — Quick Replies chat overlay skipped.")
        return
    text = path.read_text(encoding="utf-8")
    if "HAIKU_QUICK_REPLIES_OVERLAY" in text:
        print("[HaikuGram] ChatActivity.java already patched with Quick Replies overlay.")
        return

    enter_expr = "chatActivityEnterView" if re.search(r'\bchatActivityEnterView\b', text) else "null"
    edits = []
    hooked = []

    # 1) Hook createView(Context) right before top-level 'return fragmentView;'
    cv_blk = find_method_block(text, r'(?:public|protected)\s+View\s+createView\s*\(\s*(?:final\s+)?Context\s+\w+\s*\)\s*\{')
    if cv_blk:
        _, cv_open, cv_close, _ = cv_blk
        cv_body = text[cv_open + 1:cv_close]
        # Walk top-level depth (0 inside cv_body) to avoid inserting inside lambdas/inner classes
        ret_offsets = []
        depth = 0
        i = 0
        n = len(cv_body)
        while i < n:
            c = cv_body[i]
            if c == '/' and i + 1 < n and cv_body[i + 1] == '/':
                while i < n and cv_body[i] != '\n':
                    i += 1
                continue
            if c == '/' and i + 1 < n and cv_body[i + 1] == '*':
                i += 2
                while i + 1 < n and not (cv_body[i] == '*' and cv_body[i + 1] == '/'):
                    i += 1
                i += 2
                continue
            if c in ('"', "'"):
                q = c
                i += 1
                while i < n:
                    if cv_body[i] == '\\':
                        i += 2
                        continue
                    if cv_body[i] == q:
                        i += 1
                        break
                    i += 1
                continue
            if c == '{':
                depth += 1
            elif c == '}':
                depth = max(0, depth - 1)
            elif depth == 0 and cv_body.startswith("return fragmentView;", i):
                prev_ch = cv_body[i - 1] if i > 0 else ' '
                if not (prev_ch.isalnum() or prev_ch == '_'):
                    ret_offsets.append(i)
            i += 1

        if ret_offsets:
            # Insert right before the final top-level 'return fragmentView;'
            target = cv_open + 1 + ret_offsets[-1]
            edits.append((
                target,
                f"// HAIKU_QUICK_REPLIES_OVERLAY\n"
                f"        org.telegram.messenger.HaikuGramConfig.attachQuickRepliesOverlay(fragmentView, this, {enter_expr});\n        ",
            ))
            hooked.append("createView")
        else:
            # Fallback: right before closing brace of createView (only if fragmentView exists)
            print("[HaikuGram] WARNING: ChatActivity.createView() has no top-level 'return fragmentView;' — Quick Replies overlay skipped.")
            return
    else:
        print("[HaikuGram] WARNING: ChatActivity.createView() not found — Quick Replies overlay skipped.")
        return

    # 2) Hook onResume() so changing toggle / mode in settings updates the chat immediately
    res_blk = find_method_block(text, r'(?:public|protected)\s+void\s+onResume\s*\(\s*\)\s*\{')
    if res_blk:
        _, res_open, res_close, _ = res_blk
        res_body = text[res_open + 1:res_close]
        sup_m = re.search(r'super\.onResume\s*\(\s*\)\s*;', res_body)
        ins_pos = (res_open + 1 + sup_m.end()) if sup_m else (res_open + 1)
        edits.append((
            ins_pos,
            "\n        // HAIKU_QUICK_REPLIES_REFRESH\n"
            "        org.telegram.messenger.HaikuGramConfig.refreshQuickRepliesOverlay(fragmentView);\n",
        ))
        hooked.append("onResume")

    # 3) Also hook mentionsAdapter.getItem(...) click handling in ChatActivity so tapping a native QuickReply row sends it immediately
    ma_click_m = re.search(
        r'([ \t]*)(?:final\s+)?(?:Object|var)\s+(\w+)\s*=\s*mentionsAdapter\.getItem\s*\([^;]+\)\s*;',
        text,
    )
    if ma_click_m:
        ind = ma_click_m.group(1) or "                "
        obj_var = ma_click_m.group(2)
        edits.append((
            ma_click_m.end(),
            f"\n{ind}// HAIKU_MENTIONS_QR_CLICK\n"
            f"{ind}if ({obj_var} instanceof org.telegram.messenger.HaikuGramConfig.QuickReply) {{\n"
            f"{ind}    org.telegram.messenger.HaikuGramConfig.QuickReply _hqr = (org.telegram.messenger.HaikuGramConfig.QuickReply) {obj_var};\n"
            f"{ind}    org.telegram.messenger.HaikuGramConfig.pickActiveQuickReply(_hqr.text, true);\n"
            f"{ind}    org.telegram.messenger.HaikuGramConfig.hideNativeMentionsPanel(this);\n"
            f"{ind}    return;\n"
            f"{ind}}}\n",
        ))
        hooked.append("mentionsClick")

    for offset, snippet in sorted(edits, key=lambda x: x[0], reverse=True):
        text = text[:offset] + snippet + text[offset:]

    path.write_text(text, encoding="utf-8")
    print(f"[HaikuGram] ChatActivity.java: attached Quick Replies overlay (hooks={hooked}, enter={enter_expr}).")


def patch_mentions_adapter(root: Path) -> None:
    """Embed Haiku Quick Replies at the top of Telegram's native slash-commands menu with section headers."""
    path = root / "TMessagesProj/src/main/java/org/telegram/ui/Adapters/MentionsAdapter.java"
    cfg_path = root / "TMessagesProj/src/main/java/org/telegram/messenger/HaikuGramConfig.java"
    if not path.exists():
        print("[HaikuGram] WARNING: MentionsAdapter.java not found — using fallback slash popup.")
        return
    text = path.read_text(encoding="utf-8")
    if "HAIKU_MENTIONS_ADAPTER" in text:
        if cfg_path.exists():
            cfg = cfg_path.read_text(encoding="utf-8")
            if "public static boolean NATIVE_MENTIONS_PATCHED = false;" in cfg:
                cfg_path.write_text(
                    cfg.replace(
                        "public static boolean NATIVE_MENTIONS_PATCHED = false;",
                        "public static boolean NATIVE_MENTIONS_PATCHED = true;",
                        1,
                    ),
                    encoding="utf-8",
                )
        print("[HaikuGram] MentionsAdapter.java already patched with Quick Replies sections.")
        return

    def _dump_diag(reason: str) -> None:
        print(f"[HaikuGram] WARNING: {reason}")
        shown = 0
        for ln, line in enumerate(text.splitlines(), 1):
            if any(k in line for k in ("searchResultCommands", "searchUsernameOrHashtag", "getItemCount", "getItemViewType", "onCreateViewHolder", "onBindViewHolder", "getItem(", "needChangePanelVisibility", "class MentionsAdapter")):
                print(f"[HaikuGram]   MentionsAdapter:{ln}: {line.strip()[:140]}")
                shown += 1
                if shown >= 35:
                    break

    if "searchResultCommands" not in text or "delegate" not in text:
        _dump_diag("MentionsAdapter missing searchResultCommands/delegate — using fallback.")
        return

    ann = r'(?:@[\w.]+(?:\s*\([^)]*\))?\s+)*'
    edits = []

    cls_m = re.search(r'\bpublic\s+class\s+MentionsAdapter\b[^{]*\{', text)
    if not cls_m:
        _dump_diag("MentionsAdapter class declaration not found — using fallback.")
        return

    holder_expr = "new RecyclerListView.Holder(" if "RecyclerListView.Holder" in text else "new androidx.recyclerview.widget.RecyclerView.ViewHolder("
    holder_close = ")" if "RecyclerListView.Holder" in text else ") {}"

    helper_block = (
        "\n    // HAIKU_MENTIONS_ADAPTER\n"
        "    private java.util.ArrayList<org.telegram.messenger.HaikuGramConfig.QuickReply> haikuQrMatches = new java.util.ArrayList<>();\n"
        "    private boolean haikuQrCommandMode = false;\n"
        "    private boolean haikuInSearch = false;\n"
        "    private int haikuBotCmdCount() { return searchResultCommands != null ? searchResultCommands.size() : 0; }\n"
        "    private int haikuQrCount() { return (haikuQrCommandMode && org.telegram.messenger.HaikuGramConfig.isQuickRepliesSlashActive()) ? haikuQrMatches.size() : 0; }\n"
        "    private int haikuQrPrefix() { return org.telegram.messenger.HaikuGramConfig.computeHaikuQrPrefix(haikuQrCount(), haikuBotCmdCount()); }\n"
        "    private boolean haikuNotifyAndShow() { if (haikuQrCount() > 0) { notifyDataSetChanged(); return true; } return false; }\n"
        "    public boolean haikuForceShowQuickReplies(CharSequence text) {\n"
        "        haikuUpdateQrMatches(text);\n"
        "        if (haikuQrCount() > 0) {\n"
        "            notifyDataSetChanged();\n"
        "            if (delegate != null) delegate.needChangePanelVisibility(true);\n"
        "            return true;\n"
        "        }\n"
        "        return false;\n"
        "    }\n"
        "    private void haikuUpdateQrMatches(CharSequence text) {\n"
        "        haikuQrMatches.clear();\n"
        "        haikuQrCommandMode = false;\n"
        "        if (!org.telegram.messenger.HaikuGramConfig.isQuickRepliesSlashActive()) return;\n"
        "        String q = org.telegram.messenger.HaikuGramConfig.extractSlashQuery(text);\n"
        "        if (q != null) {\n"
        "            java.util.ArrayList<org.telegram.messenger.HaikuGramConfig.QuickReply> found = org.telegram.messenger.HaikuGramConfig.filterQuickReplies(q);\n"
        "            if (!found.isEmpty()) {\n"
        "                haikuQrMatches.addAll(found);\n"
        "                haikuQrCommandMode = true;\n"
        "            }\n"
        "        }\n"
        "    }\n"
    )
    edits.append((cls_m.end(), helper_block))

    # 1) searchUsernameOrHashtag(CharSequence text, ...) wrapped in try/finally so early returns in DMs without bots STILL open quick replies
    su_blk = find_method_block(text, rf'public\s+void\s+searchUsernameOrHashtag\s*\(\s*{ann}(?:final\s+)?CharSequence\s+(\w+)\b[^{{]*\{{')
    if not su_blk:
        _dump_diag("MentionsAdapter.searchUsernameOrHashtag() not found — using fallback.")
        return
    _, su_open, su_close, su_m = su_blk
    su_text_var = su_m.group(1)
    su_body = text[su_open + 1:su_close]
    edits.append((
        su_open + 1,
        f"\n        haikuInSearch = true;\n        haikuUpdateQrMatches({su_text_var});\n        try {{\n",
    ))
    edits.append((
        su_close,
        "\n        } finally {\n"
        "            haikuInSearch = false;\n"
        "            if (haikuQrCount() > 0) {\n"
        "                notifyDataSetChanged();\n"
        "                if (delegate != null) delegate.needChangePanelVisibility(true);\n"
        "            }\n"
        "        }\n    ",
    ))
    # Keep panel open when quick replies exist even if bot commands are empty (e.g. DMs without bots)
    for hide_m in re.finditer(r'delegate\.needChangePanelVisibility\s*\(\s*false\s*\)', su_body):
        abs_start = su_open + 1 + hide_m.start()
        abs_end = su_open + 1 + hide_m.end()
        edits.append((abs_start, "delegate.needChangePanelVisibility(haikuNotifyAndShow())", abs_end))

    # 2) clear(boolean) / clear() — do NOT wipe haikuQrMatches if called internally during searchUsernameOrHashtag
    cl_blk = find_method_block(text, rf'public\s+void\s+clear\s*\([^)]*\)\s*\{{')
    if cl_blk:
        _, cl_open, cl_close, _ = cl_blk
        cl_body = text[cl_open + 1:cl_close]
        edits.append((cl_open + 1, "\n        if (!haikuInSearch) {\n            haikuQrMatches.clear();\n            haikuQrCommandMode = false;\n        }\n"))
        for hide_m in re.finditer(r'delegate\.needChangePanelVisibility\s*\(\s*false\s*\)', cl_body):
            abs_start = cl_open + 1 + hide_m.start()
            abs_end = cl_open + 1 + hide_m.end()
            edits.append((abs_start, "delegate.needChangePanelVisibility(haikuInSearch ? haikuNotifyAndShow() : false)", abs_end))

    # 3) getItemCount()
    gc_blk = find_method_block(text, rf'public\s+int\s+getItemCount\s*\(\s*\)\s*\{{')
    if not gc_blk:
        _dump_diag("MentionsAdapter.getItemCount() not found — using fallback.")
        return
    _, gc_open, _, _ = gc_blk
    edits.append((gc_open + 1, "\n        int _hPre = haikuQrPrefix();\n        if (_hPre > 0) {\n            return _hPre + haikuBotCmdCount();\n        }\n"))

    # 4) getItemViewType(int)
    vt_blk = find_method_block(text, rf'public\s+int\s+getItemViewType\s*\(\s*{ann}(?:final\s+)?int\s+(\w+)\s*\)\s*\{{')
    if not vt_blk:
        _dump_diag("MentionsAdapter.getItemViewType() not found — using fallback.")
        return
    _, vt_open, _, vt_m = vt_blk
    vt_pos = vt_m.group(1)
    edits.append((vt_open + 1, (
        f"\n        int _hPre = haikuQrPrefix();\n"
        f"        if (_hPre > 0) {{\n"
        f"            int _hQr = haikuQrCount();\n"
        f"            int _hBot = haikuBotCmdCount();\n"
        f"            if ({vt_pos} < _hPre) {{\n"
        f"                return org.telegram.messenger.HaikuGramConfig.isHaikuHeaderPos({vt_pos}, _hQr, _hBot)\n"
        f"                    ? org.telegram.messenger.HaikuGramConfig.HAIKU_QR_HEADER_VT\n"
        f"                    : org.telegram.messenger.HaikuGramConfig.HAIKU_QR_ITEM_VT;\n"
        f"            }}\n"
        f"            {vt_pos} -= _hPre;\n"
        f"        }}\n"
    )))

    # 5) isEnabled(ViewHolder)
    en_blk = find_method_block(text, rf'public\s+boolean\s+isEnabled\s*\(\s*{ann}(?:final\s+)?(?:RecyclerView\.)?ViewHolder\s+(\w+)\s*\)\s*\{{')
    if not en_blk:
        _dump_diag("MentionsAdapter.isEnabled() not found — using fallback.")
        return
    _, en_open, _, en_m = en_blk
    en_h = en_m.group(1)
    edits.append((en_open + 1, (
        f"\n        int _hVt = {en_h}.getItemViewType();\n"
        f"        if (_hVt == org.telegram.messenger.HaikuGramConfig.HAIKU_QR_HEADER_VT) return false;\n"
        f"        if (_hVt == org.telegram.messenger.HaikuGramConfig.HAIKU_QR_ITEM_VT) return true;\n"
    )))

    # 6) onCreateViewHolder(ViewGroup, int)
    oc_blk = find_method_block(text, rf'public\s+(?:RecyclerView\.)?ViewHolder\s+onCreateViewHolder\s*\(\s*{ann}(?:final\s+)?ViewGroup\s+(\w+)\s*,\s*{ann}(?:final\s+)?int\s+(\w+)\s*\)\s*\{{')
    if not oc_blk:
        _dump_diag("MentionsAdapter.onCreateViewHolder() not found — using fallback.")
        return
    _, oc_open, _, oc_m = oc_blk
    oc_parent, oc_vt = oc_m.group(1), oc_m.group(2)
    edits.append((oc_open + 1, (
        f"\n        if ({oc_vt} == org.telegram.messenger.HaikuGramConfig.HAIKU_QR_HEADER_VT) {{\n"
        f"            return {holder_expr}org.telegram.messenger.HaikuGramConfig.createHaikuMentionsHeaderView({oc_parent}.getContext()){holder_close};\n"
        f"        }}\n"
        f"        if ({oc_vt} == org.telegram.messenger.HaikuGramConfig.HAIKU_QR_ITEM_VT) {{\n"
        f"            return {holder_expr}org.telegram.messenger.HaikuGramConfig.createHaikuMentionsRowView({oc_parent}.getContext()){holder_close};\n"
        f"        }}\n"
    )))

    # 7) onBindViewHolder(ViewHolder, int)
    ob_blk = find_method_block(text, rf'public\s+void\s+onBindViewHolder\s*\(\s*{ann}(?:final\s+)?(?:RecyclerView\.)?ViewHolder\s+(\w+)\s*,\s*{ann}(?:final\s+)?int\s+(\w+)\s*\)\s*\{{')
    if not ob_blk:
        _dump_diag("MentionsAdapter.onBindViewHolder() not found — using fallback.")
        return
    _, ob_open, _, ob_m = ob_blk
    ob_h, ob_pos = ob_m.group(1), ob_m.group(2)
    edits.append((ob_open + 1, (
        f"\n        int _hPre = haikuQrPrefix();\n"
        f"        if (_hPre > 0) {{\n"
        f"            int _hQr = haikuQrCount();\n"
        f"            int _hBot = haikuBotCmdCount();\n"
        f"            if ({ob_pos} < _hPre) {{\n"
        f"                if (org.telegram.messenger.HaikuGramConfig.isHaikuHeaderPos({ob_pos}, _hQr, _hBot)) {{\n"
        f"                    org.telegram.messenger.HaikuGramConfig.bindHaikuMentionsHeaderView({ob_h}.itemView, org.telegram.messenger.HaikuGramConfig.getHaikuHeaderTitle({ob_pos}));\n"
        f"                }} else {{\n"
        f"                    int _hIdx = {ob_pos} - 1;\n"
        f"                    if (_hIdx >= 0 && _hIdx < haikuQrMatches.size()) {{\n"
        f"                        final org.telegram.messenger.HaikuGramConfig.QuickReply _hQrItem = haikuQrMatches.get(_hIdx);\n"
        f"                        org.telegram.messenger.HaikuGramConfig.bindHaikuMentionsRowView({ob_h}.itemView, _hQrItem, (_ht, _hSend) -> {{\n"
        f"                            org.telegram.messenger.HaikuGramConfig.pickActiveQuickReply(_ht, _hSend);\n"
        f"                            if (delegate != null) delegate.needChangePanelVisibility(false);\n"
        f"                        }});\n"
        f"                    }}\n"
        f"                }}\n"
        f"                return;\n"
        f"            }}\n"
        f"            {ob_pos} -= _hPre;\n"
        f"        }}\n"
    )))

    # 8) getItem(int)
    gi_blk = find_method_block(text, rf'public\s+Object\s+getItem\s*\(\s*{ann}(?:final\s+)?int\s+(\w+)\s*\)\s*\{{')
    if not gi_blk:
        _dump_diag("MentionsAdapter.getItem() not found — using fallback.")
        return
    _, gi_open, _, gi_m = gi_blk
    gi_pos = gi_m.group(1)
    edits.append((gi_open + 1, (
        f"\n        int _hPre = haikuQrPrefix();\n"
        f"        if (_hPre > 0) {{\n"
        f"            int _hQr = haikuQrCount();\n"
        f"            int _hBot = haikuBotCmdCount();\n"
        f"            if ({gi_pos} < _hPre) {{\n"
        f"                if (org.telegram.messenger.HaikuGramConfig.isHaikuHeaderPos({gi_pos}, _hQr, _hBot)) return null;\n"
        f"                int _hIdx = {gi_pos} - 1;\n"
        f"                return (_hIdx >= 0 && _hIdx < haikuQrMatches.size()) ? haikuQrMatches.get(_hIdx) : null;\n"
        f"            }}\n"
        f"            {gi_pos} -= _hPre;\n"
        f"        }}\n"
    )))

    # Apply edits descending by start offset (supports both 2-tuple insertions and 3-tuple replacements)
    def _sort_key(e):
        return e[0]
    for e in sorted(edits, key=_sort_key, reverse=True):
        if len(e) == 3:
            start, repl, end = e
            text = text[:start] + repl + text[end:]
        else:
            pos, snippet = e
            text = text[:pos] + snippet + text[pos:]

    path.write_text(text, encoding="utf-8")

    # Enable native mode in HaikuGramConfig so standalone fallback popup stays disabled
    if cfg_path.exists():
        cfg = cfg_path.read_text(encoding="utf-8")
        if "public static boolean NATIVE_MENTIONS_PATCHED = false;" in cfg:
            cfg_path.write_text(
                cfg.replace(
                    "public static boolean NATIVE_MENTIONS_PATCHED = false;",
                    "public static boolean NATIVE_MENTIONS_PATCHED = true;",
                    1,
                ),
                encoding="utf-8",
            )
    print("[HaikuGram] MentionsAdapter.java: embedded Quick Replies sections ('БЫСТРЫЕ ОТВЕТЫ HAIKU' / 'СЛЭШ-КОМАНДЫ БОТОВ').")


def _find_matching_paren(code: str, open_idx: int) -> int:
    """Return index of matching ')' for '(' at open_idx, skipping strings/chars/comments."""
    n = len(code)
    depth = 0
    i = open_idx
    while i < n:
        c = code[i]
        if c == '/' and i + 1 < n:
            nxt = code[i + 1]
            if nxt == '/':
                nl = code.find('\n', i + 2)
                i = n if nl == -1 else nl + 1
                continue
            if nxt == '*':
                end = code.find('*/', i + 2)
                i = n if end == -1 else end + 2
                continue
        if c in ('"', "'"):
            quote = c
            i += 1
            while i < n:
                if code[i] == '\\':
                    i += 2
                    continue
                if code[i] == quote:
                    i += 1
                    break
                i += 1
            continue
        if c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _split_top_level_args(args_str: str) -> list:
    """Split Java argument list at top-level commas, respecting parens/braces/brackets/strings/comments."""
    args = []
    n = len(args_str)
    start = 0
    p_depth = 0
    b_depth = 0
    c_depth = 0
    i = 0
    while i < n:
        ch = args_str[i]
        if ch == '/' and i + 1 < n:
            nxt = args_str[i + 1]
            if nxt == '/':
                nl = args_str.find('\n', i + 2)
                i = n if nl == -1 else nl + 1
                continue
            if nxt == '*':
                end = args_str.find('*/', i + 2)
                i = n if end == -1 else end + 2
                continue
        if ch in ('"', "'"):
            quote = ch
            i += 1
            while i < n:
                if args_str[i] == '\\':
                    i += 2
                    continue
                if args_str[i] == quote:
                    i += 1
                    break
                i += 1
            continue
        if ch == '(':
            p_depth += 1
        elif ch == ')':
            p_depth = max(0, p_depth - 1)
        elif ch == '[':
            b_depth += 1
        elif ch == ']':
            b_depth = max(0, b_depth - 1)
        elif ch == '{':
            c_depth += 1
        elif ch == '}':
            c_depth = max(0, c_depth - 1)
        elif ch == ',' and p_depth == 0 and b_depth == 0 and c_depth == 0:
            part = args_str[start:i].strip()
            if part:
                args.append(part)
            start = i + 1
        i += 1
    tail = args_str[start:].strip()
    if tail:
        args.append(tail)
    return args


def _collect_add_calls(body: str, items_var: str) -> list:
    """Collect statement-level '<items_var>.add(...);' spans (start, end, indent, inner_args) inside a method body."""
    calls = []
    pattern = re.compile(rf'\b{re.escape(items_var)}\.add\s*\(')
    n = len(body)
    i = 0
    while i < n:
        ch = body[i]
        if ch == '/' and i + 1 < n:
            nxt = body[i + 1]
            if nxt == '/':
                nl = body.find('\n', i + 2)
                i = n if nl == -1 else nl + 1
                continue
            if nxt == '*':
                end_c = body.find('*/', i + 2)
                i = n if end_c == -1 else end_c + 2
                continue
        if ch in ('"', "'"):
            quote = ch
            i += 1
            while i < n:
                if body[i] == '\\':
                    i += 2
                    continue
                if body[i] == quote:
                    i += 1
                    break
                i += 1
            continue
        m = pattern.match(body, i)
        if not m:
            i += 1
            continue
        open_p = m.end() - 1
        close_p = _find_matching_paren(body, open_p)
        if close_p == -1:
            i = m.end()
            continue
        semi = re.match(r'\s*;', body[close_p + 1:])
        if not semi:
            i = close_p + 1
            continue
        end_idx = close_p + 1 + semi.end()
        call_start = m.start()
        line_start = body.rfind('\n', 0, call_start) + 1
        prefix_on_line = body[line_start:call_start]
        if prefix_on_line.strip():
            # Allow only whitespace or a closing '}' / opening '{' before items.add on same line; skip if(...) items.add(...)
            if not re.match(r'^[ \t{}]*$', prefix_on_line):
                i = end_idx
                continue
            insert_start = call_start
            indent = "        "
        else:
            # Skip single-statement braceless if/else/for/while bodies to avoid breaking control flow
            prev_chunk = body[:line_start].rstrip()
            if prev_chunk:
                last_line = prev_chunk.splitlines()[-1].strip()
                if last_line and not last_line.endswith((';', '{', '}', '*/', '//')):
                    if re.search(r'\b(if|else\s+if|for|while)\s*\(.*\)\s*$', last_line) or last_line == 'else':
                        i = end_idx
                        continue
            insert_start = line_start
            indent = prefix_on_line or "        "
        inner = body[open_p + 1:close_p]
        calls.append((insert_start, end_idx, indent, inner))
        i = end_idx
    return calls


def _extract_class_block(code: str, class_name: str) -> str:
    m = re.search(rf'\bclass\s+{re.escape(class_name)}\b[^{{]*\{{', code)
    if not m:
        return ""
    open_b = m.end() - 1
    close_b = find_matching_brace(code, open_b)
    if close_b == -1:
        return ""
    return code[m.start():close_b + 1]


def _detect_setting_cell_factory_style(root: Path, settings_text: str, add_calls: list) -> Optional[str]:
    """Detect SettingCell.Factory.of(...) overload across *SettingCell*.java, SettingCell inner class, and call sites."""
    sources = []
    ui_dir = root / "TMessagesProj/src/main/java/org/telegram/ui"
    if ui_dir.exists():
        for sc_file in sorted(ui_dir.rglob("*SettingCell*.java")):
            try:
                sources.append(sc_file.read_text(encoding="utf-8", errors="ignore"))
            except OSError:
                pass
    # Only scan a SettingCell class block inside SettingsActivity.java (avoid matching unrelated inner Factory.of methods)
    sc_inner = _extract_class_block(settings_text, "SettingCell")
    if sc_inner:
        sources.append(sc_inner)

    def _is_color_param(name: str) -> bool:
        n = name.lower()
        return any(k in n for k in ("color", "top", "bot", "background", "bg", "tint", "gradient"))

    def _is_icon_param(name: str) -> bool:
        n = name.lower()
        if _is_color_param(n):
            return False
        return any(k in n for k in ("drawable", "iconres", "resid", "icon", "res", "ic_"))

    def _is_icon_arg(expr: str) -> bool:
        e = expr.lower()
        if "r.drawable." in e or "drawable." in e:
            return True
        if _is_color_arg(expr):
            return False
        return any(k in e for k in ("ic_", "msg_", "settings_", "iconres"))

    def _is_color_arg(expr: str) -> bool:
        e = expr.lower()
        if "r.drawable." in e or "drawable." in e:
            return False
        return any(k in e for k in ("color", "iconbackground", ".top", ".bottom", "0x", "getcolor"))

    def _is_bool_arg(expr: str) -> bool:
        e = expr.strip().lower()
        return e in ("true", "false")

    def _is_string_res_int_arg(expr: str) -> bool:
        e = expr.strip()
        return bool(re.fullmatch(r'(?:org\.telegram\.messenger\.)?R\.string\.\w+', e))

    ann = r'(?:@\w+(?:\([^)]*\))?\s+)*'
    int_p = rf'{ann}(?:final\s+)?int\s+(\w+)'
    str_p = rf'{ann}(?:final\s+)?(?:CharSequence|String)\s+\w+'

    sig6 = re.compile(
        rf'(?:public\s+|protected\s+|private\s+)?static\s+UItem\s+of\s*\(\s*'
        rf'{int_p}\s*,\s*{int_p}\s*,\s*{int_p}\s*,\s*{int_p}\s*,\s*{str_p}\s*,\s*{str_p}\s*\)'
    )
    for src in sources:
        for m in sig6.finditer(src):
            p2, p3, p4 = m.group(2), m.group(3), m.group(4)
            if _is_icon_param(p4) or (_is_color_param(p2) and _is_color_param(p3)):
                return "color_first_6"
            if _is_icon_param(p2) or (_is_color_param(p3) and _is_color_param(p4)):
                return "icon_first_6"

    sig5 = re.compile(
        rf'(?:public\s+|protected\s+|private\s+)?static\s+UItem\s+of\s*\(\s*'
        rf'{int_p}\s*,\s*{int_p}\s*,\s*{int_p}\s*,\s*{int_p}\s*,\s*{str_p}\s*\)'
    )
    for src in sources:
        for m in sig5.finditer(src):
            p2, p3, p4 = m.group(2), m.group(3), m.group(4)
            if _is_icon_param(p4) or (_is_color_param(p2) and _is_color_param(p3)):
                return "color_first_5"
            if _is_icon_param(p2) or (_is_color_param(p3) and _is_color_param(p4)):
                return "icon_first_5"

    # Fall back to inspecting actual SettingCell.Factory.of(...) call sites in fillItems (type-checked!)
    for _, _, _, inner in add_calls:
        sm = re.search(r'SettingCell\.Factory\.of\s*\(', inner)
        if not sm:
            continue
        op = sm.end() - 1
        cp = _find_matching_paren(inner, op)
        if cp == -1:
            continue
        args = _split_top_level_args(inner[op + 1:cp])
        if len(args) == 6:
            # Skip emitting Strings if arg 4 is a raw R.string.* int or arg 5 is a boolean literal
            if _is_string_res_int_arg(args[4]) or _is_bool_arg(args[5]):
                continue
            if _is_icon_arg(args[3]) or (_is_color_arg(args[1]) and _is_color_arg(args[2])):
                return "color_first_6"
            if _is_icon_arg(args[1]) or (_is_color_arg(args[2]) and _is_color_arg(args[3])):
                return "icon_first_6"
            return "color_first_6"
        if len(args) == 5:
            if _is_string_res_int_arg(args[4]):
                continue
            if _is_icon_arg(args[3]) or (_is_color_arg(args[1]) and _is_color_arg(args[2])):
                return "color_first_5"
            if _is_icon_arg(args[1]) or (_is_color_arg(args[2]) and _is_color_arg(args[3])):
                return "icon_first_5"
            return "color_first_5"
    return None


def patch_settings_activity(root: Path) -> None:
    """Insert 'Настройки Haiku' natively inside the main Settings card right above Account."""
    path = root / "TMessagesProj/src/main/java/org/telegram/ui/SettingsActivity.java"
    if not path.exists():
        print("[HaikuGram] Warning: SettingsActivity.java not found — skipping settings entry.")
        return
    text = path.read_text(encoding="utf-8")
    if "HaikuSettingsActivity" in text:
        print("[HaikuGram] SettingsActivity.java already patched.")
        return

    # Verify UItem factory signatures against actual UItem.java on disk if present
    uitem_path = root / "TMessagesProj/src/main/java/org/telegram/ui/Components/UItem.java"
    uitem_has_button_3 = True
    if uitem_path.exists():
        utext = uitem_path.read_text(encoding="utf-8")
        uitem_has_button_3 = bool(re.search(
            r'public\s+static\s+UItem\s+asButton\s*\(\s*(?:final\s+)?int\s+\w+\s*,\s*(?:final\s+)?int\s+\w+\s*,\s*(?:final\s+)?(?:CharSequence|String)\s+\w+\s*\)',
            utext,
        ))

    fill_block = find_method_block(
        text,
        r'(?:(?:private|public|protected)\s+)?void\s+fillItems\s*\(\s*(?:final\s+)?ArrayList<UItem>\s+(\w+)\s*,\s*(?:final\s+)?UniversalAdapter\s+\w+\s*\)\s*\{',
    )
    click_block = find_method_block(
        text,
        r'(?:(?:private|public|protected)\s+)?void\s+onClick\s*\(\s*(?:final\s+)?UItem\s+(\w+)[^)]*\)\s*\{',
    )

    if fill_block and click_block:
        _, open_brace, close_brace, m = fill_block
        items_var = m.group(1)
        body = text[open_brace:close_brace]
        add_calls = _collect_add_calls(body, items_var)

        sc_style = _detect_setting_cell_factory_style(root, text, add_calls) if "SettingCell.Factory.of(" in body else None
        if sc_style == "color_first_6":
            row_stmt = (
                f'{items_var}.add(SettingCell.Factory.of(99100, 0xFF1A222C, 0xFF0D1117, '
                f'org.telegram.messenger.R.drawable.ic_haiku_settings, "Настройки Haiku", '
                f'"Анти-удаление, призрак, Premium"));'
            )
            row_kind = "SettingCell.Factory.of(id,top,bottom,icon,title,subtitle)"
        elif sc_style == "icon_first_6":
            row_stmt = (
                f'{items_var}.add(SettingCell.Factory.of(99100, '
                f'org.telegram.messenger.R.drawable.ic_haiku_settings, 0xFF1A222C, 0xFF0D1117, '
                f'"Настройки Haiku", "Анти-удаление, призрак, Premium"));'
            )
            row_kind = "SettingCell.Factory.of(id,icon,top,bottom,title,subtitle)"
        elif sc_style == "color_first_5":
            row_stmt = (
                f'{items_var}.add(SettingCell.Factory.of(99100, 0xFF1A222C, 0xFF0D1117, '
                f'org.telegram.messenger.R.drawable.ic_haiku_settings, "Настройки Haiku"));'
            )
            row_kind = "SettingCell.Factory.of(id,top,bottom,icon,title)"
        elif sc_style == "icon_first_5":
            row_stmt = (
                f'{items_var}.add(SettingCell.Factory.of(99100, '
                f'org.telegram.messenger.R.drawable.ic_haiku_settings, 0xFF1A222C, 0xFF0D1117, '
                f'"Настройки Haiku"));'
            )
            row_kind = "SettingCell.Factory.of(id,icon,top,bottom,title)"
        elif uitem_has_button_3:
            row_stmt = (
                f'{items_var}.add(UItem.asButton(99100, org.telegram.messenger.R.drawable.ic_haiku_settings, "Настройки Haiku"));'
            )
            row_kind = "UItem.asButton(3)"
        else:
            row_stmt = None
            row_kind = "none"

        if row_stmt and add_calls:
            account_re = re.compile(
                r'(SettingsAccount|AccountSettings|SETTINGS_ACCOUNT|SETTINGS_ROW_ACCOUNT|settings_account|R\.string\.Account\b|msg_settings_old)'
            )
            chat_priv_re = re.compile(
                r'(ChatSettings|settings_chat|SETTINGS_CHAT|msg_discussion|menu_settings_chat|PrivacySettings|settings_privacy|SETTINGS_PRIVACY|msg_secret)'
            )

            insert_at = -1
            indent = "        "
            matched_desc = ""

            # Priority 1: Account row inside SettingCell.Factory.of(...) (places Haiku as row #1 above Аккаунт)
            for start, end, ind, inner in add_calls:
                if "SettingCell.Factory.of" in inner and account_re.search(inner):
                    insert_at = open_brace + start
                    indent = ind or "        "
                    snippet = re.sub(r'\s+', ' ', inner).strip()[:120]
                    matched_desc = f"before Account SettingCell: {snippet}"
                    break

            # Priority 2: ChatSettings / PrivacySettings row inside SettingCell.Factory.of(...)
            if insert_at == -1:
                for start, end, ind, inner in add_calls:
                    if "SettingCell.Factory.of" in inner and chat_priv_re.search(inner):
                        insert_at = open_brace + start
                        indent = ind or "        "
                        snippet = re.sub(r'\s+', ' ', inner).strip()[:120]
                        matched_desc = f"before Chat/Privacy SettingCell: {snippet}"
                        break

            # Priority 3: First SettingCell.Factory.of(...) inside fillItems(...)
            if insert_at == -1:
                for start, end, ind, inner in add_calls:
                    if "SettingCell.Factory.of" in inner:
                        insert_at = open_brace + start
                        indent = ind or "        "
                        snippet = re.sub(r'\s+', ' ', inner).strip()[:120]
                        matched_desc = f"before first SettingCell: {snippet}"
                        break

            # Priority 4: Any Account / ChatSettings / PrivacySettings UItem call
            if insert_at == -1:
                for start, end, ind, inner in add_calls:
                    if account_re.search(inner) or chat_priv_re.search(inner):
                        insert_at = open_brace + start
                        indent = ind or "        "
                        snippet = re.sub(r'\s+', ' ', inner).strip()[:120]
                        matched_desc = f"before UItem row: {snippet}"
                        break

            # Priority 5: Right after the first UItem.asShadow(...)
            if insert_at == -1:
                for start, end, ind, inner in add_calls:
                    if "UItem.asShadow" in inner:
                        insert_at = open_brace + end
                        indent = ind or "        "
                        snippet = re.sub(r'\s+', ' ', inner).strip()[:120]
                        matched_desc = f"after first asShadow: {snippet}"
                        break

            if insert_at != -1:
                injection = f"\n{indent}// HaikuGram: native row inside main Settings card\n{indent}{row_stmt}\n"
                _, c_open, _, cm = click_block
                item_var = cm.group(1)
                handler = (
                    f"\n        if ({item_var} != null && {item_var}.id == 99100) {{\n"
                    "            presentFragment(new org.telegram.ui.HaikuSettingsActivity());\n"
                    "            return;\n"
                    "        }\n"
                )
                if c_open > insert_at:
                    text = text[:c_open + 1] + handler + text[c_open + 1:]
                    text = text[:insert_at] + injection + text[insert_at:]
                else:
                    text = text[:insert_at] + injection + text[insert_at:]
                    text = text[:c_open + 1] + handler + text[c_open + 1:]
                path.write_text(text, encoding="utf-8")
                print(f"[HaikuGram] SettingsActivity: added native 'Настройки Haiku' ({row_kind}) {matched_desc}")
                return
            else:
                print(f"[HaikuGram] WARNING: SettingsActivity fillItems found {len(add_calls)} add() calls, but no suitable anchor matched (row_kind={row_kind}).")
        else:
            print(f"[HaikuGram] WARNING: SettingsActivity fillItems matched (add_calls={len(add_calls)}, row_kind={row_kind}).")
    else:
        print(f"[HaikuGram] WARNING: SettingsActivity fillItems={bool(fill_block)}, onClick={bool(click_block)} — trying overflow menu fallback.")

    # Strategy 2 (fallback for older SettingsActivity): ActionBar overflow menu opening HaikuSettingsActivity
    menu_match = re.search(r'(otherItem\s*=\s*menu\.addItem\s*\([^;]+;)', text)
    if menu_match:
        sub_item = (
            "\n        org.telegram.ui.ActionBar.ActionBarMenuSubItem haikuItem = "
            "otherItem.addSubItem(99100, org.telegram.messenger.R.drawable.ic_haiku_settings, \"Настройки Haiku\");\n"
            "        haikuItem.setTag(\"haikuSettingsItem\");"
        )
        text = text[:menu_match.end()] + sub_item + text[menu_match.end():]
        click_match = re.search(r'public\s+void\s+onItemClick\s*\(\s*int\s+(\w+)\s*\)\s*\{', text)
        if click_match:
            id_var = click_match.group(1)
            handler = (
                f"\n                if ({id_var} == 99100) {{\n"
                "                    presentFragment(new org.telegram.ui.HaikuSettingsActivity());\n"
                "                    return;\n"
                "                }\n"
            )
            text = text[:click_match.end()] + handler + text[click_match.end():]
        path.write_text(text, encoding="utf-8")
        print("[HaikuGram] WARNING: SettingsActivity fell back to overflow menu for 'Настройки Haiku'.")
    else:
        print("[HaikuGram] WARNING: SettingsActivity anchors not found — entry skipped.")


def _mask_phone_format_calls(code: str) -> Tuple[str, int]:
    """Wrap PhoneFormat.getInstance().format(...) calls outside strings/comments with HaikuGramConfig.maskPhone(...)."""
    target = "PhoneFormat.getInstance().format("
    out = []
    i = 0
    n = len(code)
    count = 0
    while i < n:
        c = code[i]
        # Skip single-line comments
        if c == "/" and i + 1 < n and code[i + 1] == "/":
            end = code.find("\n", i + 2)
            if end == -1:
                out.append(code[i:])
                break
            out.append(code[i:end + 1])
            i = end + 1
            continue
        # Skip block comments
        if c == "/" and i + 1 < n and code[i + 1] == "*":
            end = code.find("*/", i + 2)
            if end == -1:
                out.append(code[i:])
                break
            out.append(code[i:end + 2])
            i = end + 2
            continue
        # Skip string / char literals
        if c in ('"', "'"):
            quote = c
            j = i + 1
            while j < n:
                if code[j] == "\\":
                    j += 2
                    continue
                if code[j] == quote:
                    j += 1
                    break
                j += 1
            out.append(code[i:j])
            i = j
            continue
        # Match call site (must not be part of a longer identifier)
        if code.startswith(target, i) and (i == 0 or not (code[i - 1].isalnum() or code[i - 1] in ("_", "."))):
            # Check if already wrapped by maskPhone(...)
            prev_ws = i - 1
            while prev_ws >= 0 and code[prev_ws].isspace():
                prev_ws -= 1
            already = code[:prev_ws + 1].endswith("maskPhone(")
            open_paren = i + len(target) - 1
            close_paren = _find_matching_paren(code, open_paren)
            if not already and close_paren != -1:
                call_expr = code[i:close_paren + 1]
                out.append("org.telegram.messenger.HaikuGramConfig.maskPhone(")
                out.append(call_expr)
                out.append(")")
                i = close_paren + 1
                count += 1
                continue
        out.append(c)
        i += 1
    return "".join(out), count


def patch_phone_masking(root: Path) -> None:
    """Mask displayed phone numbers in UI-only classes (NEVER touches LoginActivity/ChangePhoneActivity/PhoneFormat)."""
    targets = [
        "TMessagesProj/src/main/java/org/telegram/ui/SettingsActivity.java",
        "TMessagesProj/src/main/java/org/telegram/ui/ProfileActivity.java",
        "TMessagesProj/src/main/java/org/telegram/ui/Cells/DrawerProfileCell.java",
        "TMessagesProj/src/main/java/org/telegram/ui/UserInfoActivity.java",
        "TMessagesProj/src/main/java/org/telegram/ui/AccountSettingsActivity.java",
    ]
    total_wrapped = 0
    already_patched = 0
    for rel in targets:
        path = root / rel
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        if "HaikuGramConfig.maskPhone(" in text:
            already_patched += 1
            print(f"[HaikuGram] {path.name} already patched for phone masking.")
            continue
        new_text, wrapped = _mask_phone_format_calls(text)
        if wrapped > 0:
            path.write_text(new_text, encoding="utf-8")
            total_wrapped += wrapped
            print(f"[HaikuGram] {path.name}: masked {wrapped} PhoneFormat.getInstance().format(...) call(s)")
        else:
            print(f"[HaikuGram] {path.name}: no PhoneFormat.getInstance().format(...) calls found.")
    if total_wrapped == 0 and already_patched == 0:
        print("[HaikuGram] WARNING: No phone display calls were masked.")


def patch_profile_activity(root: Path) -> None:
    """Add a copyable ID / Bot API ID row in ProfileActivity Info block + guaranteed fallback pill if native row does not bind."""
    path = root / "TMessagesProj/src/main/java/org/telegram/ui/ProfileActivity.java"
    if not path.exists():
        print("[HaikuGram] WARNING: ProfileActivity.java not found — profile ID row skipped.")
        return
    text = path.read_text(encoding="utf-8")
    if "HAIKU_PROFILE_ID_FALLBACK_HOOK" in text:
        print("[HaikuGram] ProfileActivity.java already patched with ID display.")
        return

    def _dump_diag(reason: str) -> None:
        print(f"[HaikuGram] WARNING: {reason}")
        shown = 0
        for ln, line in enumerate(text.splitlines(), 1):
            if any(
                k in line
                for k in ("infoStartRow", "infoHeaderRow", "infoEndRow", "VIEW_TYPE_TEXT_DETAIL", "TextDetail", "updateRowsIds", "updateRows(", "fillItems(", "UniversalAdapter", "onBindViewHolder")
            ):
                print(f"[HaikuGram]   ProfileActivity:{ln}: {line.strip()[:140]}")
                shown += 1
                if shown >= 35:
                    break

    ann = r'(?:@[\w.]+(?:\s*\([^)]*\))?\s+)*'
    edits = []
    native_patched = False

    def _try_hook_fallback(src: str) -> list:
        fb_edits = []
        cv_blk = find_method_block(src, r'(?:public|protected)\s+View\s+createView\s*\(\s*(?:final\s+)?Context\s+\w+\s*\)\s*\{')
        if cv_blk:
            _, cv_open, cv_close, _ = cv_blk
            cv_body = src[cv_open + 1:cv_close]
            ret_offsets = []
            depth = 0
            i = 0
            n = len(cv_body)
            while i < n:
                c = cv_body[i]
                if c == '/' and i + 1 < n and cv_body[i + 1] == '/':
                    while i < n and cv_body[i] != '\n':
                        i += 1
                    continue
                if c == '/' and i + 1 < n and cv_body[i + 1] == '*':
                    i += 2
                    while i + 1 < n and not (cv_body[i] == '*' and cv_body[i + 1] == '/'):
                        i += 1
                    i += 2
                    continue
                if c in ('"', "'"):
                    q = c
                    i += 1
                    while i < n:
                        if cv_body[i] == '\\':
                            i += 2
                            continue
                        if cv_body[i] == q:
                            i += 1
                            break
                        i += 1
                    continue
                if c == '{':
                    depth += 1
                elif c == '}':
                    depth = max(0, depth - 1)
                elif depth == 0 and cv_body.startswith("return fragmentView;", i):
                    prev_ch = cv_body[i - 1] if i > 0 else ' '
                    if not (prev_ch.isalnum() or prev_ch == '_'):
                        ret_offsets.append(i)
                i += 1
            if ret_offsets:
                fb_edits.append((
                    cv_open + 1 + ret_offsets[-1],
                    "// HAIKU_PROFILE_ID_FALLBACK_HOOK\n"
                    "        org.telegram.messenger.HaikuGramConfig.attachProfileIdFallback(fragmentView, this);\n        ",
                ))
        res_blk = find_method_block(src, r'(?:public|protected)\s+void\s+onResume\s*\(\s*\)\s*\{')
        if res_blk:
            _, res_open, res_close, _ = res_blk
            res_body = src[res_open + 1:res_close]
            sup_m = re.search(r'super\.onResume\s*\(\s*\)\s*;', res_body)
            ins_pos = (res_open + 1 + sup_m.end()) if sup_m else (res_open + 1)
            fb_edits.append((
                ins_pos,
                "\n        org.telegram.messenger.HaikuGramConfig.refreshProfileIdFallback(fragmentView, this);\n",
            ))
        return fb_edits

    # Always attach the guaranteed fallback pill hook (auto-hidden whenever native haikuIdRow binds!)
    fallback_edits = _try_hook_fallback(text)

    # Try native ListAdapter injection (only if not already patched with haikuIdRow)
    if "haikuIdRow" not in text:
        vt_const = None
        if "VIEW_TYPE_TEXT_DETAIL" in text:
            vt_const = "VIEW_TYPE_TEXT_DETAIL"
        else:
            vtd_alt = re.search(r'\b(VIEW_TYPE_TEXT_DETAIL_\w+|VIEW_TYPE_\w*DETAIL\w*)\b', text)
            if vtd_alt:
                vt_const = vtd_alt.group(1)

        has_ids = bool(re.search(r'\buserId\b', text) and re.search(r'\bchatId\b', text))
        has_current_chat = bool(re.search(r'\bTLRPC\.Chat\s+currentChat\b', text))
        has_get_mc = bool(re.search(r'\bgetMessagesController\s*\(', text))
        has_current_account = bool(re.search(r'\bcurrentAccount\b', text))
        if has_current_chat and has_get_mc:
            chat_expr = "(currentChat != null ? currentChat : (chatId != 0 ? getMessagesController().getChat(chatId) : null))"
        elif has_current_chat:
            chat_expr = "currentChat"
        elif has_get_mc:
            chat_expr = "(chatId != 0 ? getMessagesController().getChat(chatId) : null)"
        elif has_current_account:
            chat_expr = "(chatId != 0 ? org.telegram.messenger.MessagesController.getInstance(currentAccount).getChat(chatId) : null)"
        else:
            chat_expr = "null"

        cell_hint = "unknown"
        if vt_const:
            vtd_m = re.search(rf'case\s+{vt_const}\s*:\s*(?:[^{{}}]{{0,220}}?)new\s+(\w+)\s*\(', text)
            if vtd_m:
                cell_hint = vtd_m.group(1)

        native_edits = []
        cls_match = re.search(r'\bpublic\s+class\s+ProfileActivity\b[^{]*\{', text)
        upd_blk = find_method_block(text, r'(?:private|public|protected)?\s*void\s+(?:updateRowsIds|updateRows|updateList)\s*\(\s*\)\s*\{')
        la_match = re.search(
            r'\b(?:(?:private|public|protected|final|static)\s+)*class\s+(?:ListAdapter\b[^{]*|\w+\s+extends\s+RecyclerListView\.SelectionAdapter\b[^{]*)\{',
            text,
        )

        if not (has_ids and cls_match and upd_blk and la_match):
            # Secondary strategy: UniversalAdapter / fillItems (if ProfileActivity migrated in Telegram 13.5+)
            fill_blk = find_method_block(
                text,
                r'(?:(?:private|public|protected)\s+)?void\s+fillItems\s*\(\s*(?:final\s+)?ArrayList<UItem>\s+(\w+)\s*,\s*(?:final\s+)?UniversalAdapter\s+\w+\s*\)\s*\{',
            )
            click_blk = find_method_block(
                text,
                r'(?:(?:private|public|protected)\s+)?void\s+onClick\s*\(\s*(?:final\s+)?UItem\s+(\w+)[^)]*\)\s*\{',
            )
            uitem_path = root / "TMessagesProj/src/main/java/org/telegram/ui/Components/UItem.java"
            uitem_has_custom_2 = False
            if uitem_path.exists():
                utext = uitem_path.read_text(encoding="utf-8")
                uitem_has_custom_2 = bool(re.search(
                    r'public\s+static\s+UItem\s+asCustom\s*\(\s*(?:final\s+)?int\s+\w+\s*,\s*(?:final\s+)?View\s+\w+\s*\)',
                    utext,
                ))
            if fill_blk and click_blk and cls_match and has_ids and uitem_has_custom_2:
                _, f_open, f_close, f_m = fill_blk
                items_var = f_m.group(1)
                f_body = text[f_open + 1:f_close]
                add_calls = _collect_add_calls(f_body, items_var)
                ins_at = -1
                ins_ind = "        "
                for start, end, ind, inner in add_calls:
                    if re.search(r'(Info|Phone|Username|AccountInfo|UserInfo)', inner, re.IGNORECASE):
                        ins_at = f_open + 1 + end
                        ins_ind = ind or "        "
                        break
                if ins_at == -1 and add_calls:
                    start, end, ind, _ = add_calls[0]
                    ins_at = f_open + 1 + end
                    ins_ind = ind or "        "
                if ins_at != -1:
                    _, c_open, _, c_m = click_blk
                    item_var = c_m.group(1)
                    u_snippet = (
                        f"\n{ins_ind}if (org.telegram.messenger.HaikuGramConfig.getIdDisplayMode() != org.telegram.messenger.HaikuGramConfig.ID_MODE_HIDE && (userId != 0 || chatId != 0)) {{\n"
                        f"{ins_ind}    String _hid = org.telegram.messenger.HaikuGramConfig.formatProfileId(userId, chatId, {chat_expr});\n"
                        f"{ins_ind}    String _hlbl = org.telegram.messenger.HaikuGramConfig.getProfileIdLabel();\n"
                        f"{ins_ind}    if (_hid != null && !_hid.isEmpty()) {{\n"
                        f"{ins_ind}        org.telegram.ui.Cells.TextDetailCell _hcell = new org.telegram.ui.Cells.TextDetailCell(getParentActivity() != null ? getParentActivity() : getContext());\n"
                        f"{ins_ind}        _hcell.setTextAndValue(_hid, _hlbl, true);\n"
                        f"{ins_ind}        {items_var}.add(UItem.asCustom(99101, _hcell));\n"
                        f"{ins_ind}        org.telegram.messenger.HaikuGramConfig.markProfileIdRowBound(this);\n"
                        f"{ins_ind}    }}\n"
                        f"{ins_ind}}}\n"
                    )
                    c_snippet = (
                        f"\n        if ({item_var} != null && {item_var}.id == 99101) {{\n"
                        f"            org.telegram.messenger.HaikuGramConfig.copyProfileId(getParentActivity(), userId, chatId, {chat_expr});\n"
                        f"            return;\n"
                        f"        }}\n"
                    )
                    edits.append((ins_at, u_snippet))
                    edits.append((c_open + 1, c_snippet))
                    native_patched = True
                    print("[HaikuGram] ProfileActivity: added copyable ID row via UniversalAdapter/fillItems.")
                else:
                    _dump_diag("ProfileActivity UniversalAdapter fillItems had no matching insertion point — using Info-card runtime injector.")
            else:
                _dump_diag(
                    f"ProfileActivity native ListAdapter anchors incomplete "
                    f"(vt={vt_const}, ids={has_ids}, cls={bool(cls_match)}, upd={bool(upd_blk)}, la={bool(la_match)}, "
                    f"fill={bool(fill_blk)}, custom2={uitem_has_custom_2}) — using Info-card runtime injector."
                )
        else:
            use_custom_vt = vt_const is None
            effective_vt = "HAIKU_VIEW_TYPE_ID" if use_custom_vt else vt_const
            vt_decl = "    private static final int HAIKU_VIEW_TYPE_ID = 99101;\n" if use_custom_vt else ""
            native_edits.append((cls_match.end(), f"\n    private int haikuIdRow = -1;\n{vt_decl}"))
            _, upd_open, upd_close, _ = upd_blk
            upd_body = text[upd_open + 1:upd_close]
            native_edits.append((upd_open + 1, "\n        haikuIdRow = -1;\n"))

            anchor_label = ""
            info_anchor = None
            for lbl, pat in [
                ("infoHeaderRow", r'(?:^|[;{]\s*)([ \t]*)(infoHeaderRow\s*=\s*rowCount\+\+;)'),
                ("infoStartRow", r'(?:^|[;{]\s*)([ \t]*)(infoStartRow\s*=\s*rowCount\s*;)'),
                ("userInfoRow", r'(?:^|[;{]\s*)([ \t]*)(userInfoRow\s*=\s*rowCount\+\+;)'),
                ("channelInfoRow", r'(?:^|[;{]\s*)([ \t]*)(channelInfoRow\s*=\s*rowCount\+\+;)'),
                ("phoneRow", r'(?:^|[;{]\s*)([ \t]*)(phoneRow\s*=\s*rowCount\+\+;)'),
                ("usernameRow", r'(?:^|[;{]\s*)([ \t]*)(usernameRow\s*=\s*rowCount\+\+;)'),
                ("bioRow", r'(?:^|[;{]\s*)([ \t]*)(bioRow\s*=\s*rowCount\+\+;)'),
                ("locationRow", r'(?:^|[;{]\s*)([ \t]*)(locationRow\s*=\s*rowCount\+\+;)'),
            ]:
                info_anchor = re.search(pat, upd_body, re.MULTILINE)
                if info_anchor:
                    anchor_label = lbl
                    break

            if info_anchor:
                indent = info_anchor.group(1) or "        "
                alloc_code = (
                    f"\n{indent}// HAIKU_PROFILE_ID_ALLOC\n"
                    f"{indent}if (haikuIdRow == -1 && org.telegram.messenger.HaikuGramConfig.getIdDisplayMode() != org.telegram.messenger.HaikuGramConfig.ID_MODE_HIDE && (userId != 0 || chatId != 0)) {{\n"
                    f"{indent}    haikuIdRow = rowCount++;\n"
                    f"{indent}}}"
                )
                native_edits.append((upd_open + 1 + info_anchor.end(), alloc_code))

            fb_label = "none"
            fb_match = None
            for lbl, pat in [
                ("infoEndRow", r'^([ \t]*)(infoEndRow\s*=\s*rowCount\s*;)'),
                ("lastSectionRow", r'^([ \t]*)(lastSectionRow\s*=\s*rowCount\+\+;)'),
                ("bottomPaddingRow", r'^([ \t]*)(bottomPaddingRow\s*=\s*rowCount\+\+;)'),
            ]:
                fb_match = re.search(pat, upd_body, re.MULTILINE)
                if fb_match:
                    fb_label = lbl
                    break

            fb_indent = (fb_match.group(1) if fb_match else "        ") or "        "
            fallback_code = (
                f"\n{fb_indent}// HAIKU_PROFILE_ID_FALLBACK\n"
                f"{fb_indent}if (haikuIdRow == -1 && org.telegram.messenger.HaikuGramConfig.getIdDisplayMode() != org.telegram.messenger.HaikuGramConfig.ID_MODE_HIDE && (userId != 0 || chatId != 0)) {{\n"
                f"{fb_indent}    haikuIdRow = rowCount++;\n"
                f"{fb_indent}}}\n{fb_indent}"
            )
            if fb_match:
                native_edits.append((upd_open + 1 + fb_match.start(2), fallback_code))
                if not info_anchor:
                    anchor_label = f"fallback:{fb_label}"
            elif not info_anchor:
                native_edits.append((upd_close, fallback_code))
                anchor_label = "fallback:upd_end"
                fb_label = "upd_end"

            la_open = la_match.end() - 1
            la_close = find_matching_brace(text, la_open)
            la_ok = False
            click_label = "none"
            if la_close != -1:
                la_base = la_open + 1
                la_body = text[la_base:la_close]
                vt_blk = find_method_block(la_body, rf'public\s+int\s+getItemViewType\s*\(\s*{ann}(?:final\s+)?int\s+(\w+)\s*\)\s*\{{')
                en_blk = find_method_block(la_body, rf'public\s+boolean\s+isEnabled\s*\(\s*{ann}(?:final\s+)?(?:RecyclerView\.)?ViewHolder\s+(\w+)\s*\)\s*\{{')
                bd_blk = find_method_block(
                    la_body,
                    rf'public\s+void\s+onBindViewHolder\s*\(\s*{ann}(?:final\s+)?(?:RecyclerView\.)?ViewHolder\s+(\w+)\s*,\s*{ann}(?:final\s+)?int\s+(\w+)\s*\)\s*\{{',
                )
                cvh_blk = None
                if use_custom_vt:
                    cvh_blk = find_method_block(
                        la_body,
                        rf'public\s+(?:RecyclerView\.)?ViewHolder\s+onCreateViewHolder\s*\(\s*{ann}(?:final\s+)?ViewGroup\s+(\w+)\s*,\s*{ann}(?:final\s+)?int\s+(\w+)\s*\)\s*\{{',
                    )
                if vt_blk and en_blk and bd_blk and (not use_custom_vt or cvh_blk):
                    if use_custom_vt and cvh_blk:
                        _, cvh_open, _, cvh_m = cvh_blk
                        cvh_parent, cvh_type = cvh_m.group(1), cvh_m.group(2)
                        native_edits.append((
                            la_base + cvh_open + 1,
                            f"\n            if ({cvh_type} == HAIKU_VIEW_TYPE_ID) {{\n"
                            f"                return new org.telegram.ui.Components.RecyclerListView.Holder(new org.telegram.ui.Cells.TextDetailCell({cvh_parent}.getContext()));\n"
                            f"            }}\n",
                        ))
                    _, vt_open, _, vt_m = vt_blk
                    vt_pos = vt_m.group(1)
                    native_edits.append((la_base + vt_open + 1, f"\n            if (haikuIdRow >= 0 && {vt_pos} == haikuIdRow) {{\n                return {effective_vt};\n            }}\n"))
                    _, en_open, _, en_m = en_blk
                    en_holder = en_m.group(1)
                    native_edits.append((la_base + en_open + 1, f"\n            if (haikuIdRow >= 0 && {en_holder}.getAdapterPosition() == haikuIdRow) {{\n                return true;\n            }}\n"))
                    _, bd_open, _, bd_m = bd_blk
                    bd_holder, bd_pos = bd_m.group(1), bd_m.group(2)
                    bind_code = (
                        f"\n            if (haikuIdRow >= 0 && {bd_pos} == haikuIdRow) {{\n"
                        f"                String _hid = org.telegram.messenger.HaikuGramConfig.formatProfileId(userId, chatId, {chat_expr});\n"
                        f"                String _hlbl = org.telegram.messenger.HaikuGramConfig.getProfileIdLabel();\n"
                        f"                if (_hid == null || _hid.isEmpty()) _hid = \"—\";\n"
                        f"                {bd_holder}.itemView.setVisibility(android.view.View.VISIBLE);\n"
                        f"                {bd_holder}.itemView.setAlpha(1f);\n"
                        f"                if ({bd_holder}.itemView.getLayoutParams() == null) {{\n"
                        f"                    {bd_holder}.itemView.setLayoutParams(new android.view.ViewGroup.LayoutParams(android.view.ViewGroup.LayoutParams.MATCH_PARENT, android.view.ViewGroup.LayoutParams.WRAP_CONTENT));\n"
                        f"                }}\n"
                        f"                if ({bd_holder}.itemView instanceof org.telegram.ui.Cells.TextDetailCell) {{\n"
                        f"                    ((org.telegram.ui.Cells.TextDetailCell) {bd_holder}.itemView).setTextAndValue(_hid, _hlbl, true);\n"
                        f"                    org.telegram.messenger.HaikuGramConfig.markProfileIdRowBound(ProfileActivity.this, {bd_holder}.itemView);\n"
                        f"                }} else if (org.telegram.messenger.HaikuGramConfig.bindTextDetailCellSafe({bd_holder}.itemView, _hid, _hlbl, true)) {{\n"
                        f"                    org.telegram.messenger.HaikuGramConfig.markProfileIdRowBound(ProfileActivity.this, {bd_holder}.itemView);\n"
                        f"                }}\n"
                        f"                return;\n"
                        f"            }}\n"
                    )
                    native_edits.append((la_base + bd_open + 1, bind_code))

                    # Click handler (processOnClickOrPress int or View+int, any *.setOnItemClickListener lambda, or anonymous OnItemClickListener)
                    for lbl, sig, ret_stmt in [
                        ("processOnClickOrPress:bool", rf'(?:private|public|protected)\s+boolean\s+processOnClickOrPress\s*\(\s*(?:{ann}(?:final\s+)?(?:android\.view\.)?View\s+\w+\s*,\s*)?{ann}(?:final\s+)?int\s+(\w+)\b[^{{]*\{{', "return true;"),
                        ("processOnClickOrPress:void", rf'(?:private|public|protected)\s+void\s+processOnClickOrPress\s*\(\s*(?:{ann}(?:final\s+)?(?:android\.view\.)?View\s+\w+\s*,\s*)?{ann}(?:final\s+)?int\s+(\w+)\b[^{{]*\{{', "return;"),
                    ]:
                        cb = find_method_block(text, sig)
                        if cb:
                            _, cb_open, _, cb_m = cb
                            pos_var = cb_m.group(1)
                            native_edits.append((
                                cb_open + 1,
                                f"\n        if (haikuIdRow >= 0 && {pos_var} == haikuIdRow) {{\n"
                                f"            org.telegram.messenger.HaikuGramConfig.copyProfileId(getParentActivity(), userId, chatId, {chat_expr});\n"
                                f"            {ret_stmt}\n"
                                f"        }}\n",
                            ))
                            la_ok = True
                            click_label = lbl
                            break
                    if not la_ok:
                        lm = re.search(
                            r'\b\w*[lL]istView\.setOnItemClickListener\s*\(\s*\(\s*(?:[\w.]+\s+)?\w+\s*,\s*(?:[\w.]+\s+)?(\w+)(?:\s*,\s*(?:[\w.]+\s+)?\w+\s*,\s*(?:[\w.]+\s+)?\w+)?\s*\)\s*->\s*\{',
                            text,
                        )
                        if lm:
                            pos_var = lm.group(1)
                            native_edits.append((
                                lm.end(),
                                f"\n                if (haikuIdRow >= 0 && {pos_var} == haikuIdRow) {{\n"
                                f"                    org.telegram.messenger.HaikuGramConfig.copyProfileId(getParentActivity(), userId, chatId, {chat_expr});\n"
                                f"                    return;\n"
                                f"                }}\n",
                            ))
                            la_ok = True
                            click_label = "setOnItemClickListener"
                    if not la_ok:
                        am = re.search(
                            r'public\s+void\s+onItemClick\s*\(\s*(?:[\w.]+\s+)?View\s+\w+\s*,\s*(?:final\s+)?int\s+(\w+)(?:\s*,\s*float\s+\w+\s*,\s*float\s+\w+)?\s*\)\s*\{',
                            text,
                        )
                        if am:
                            pos_var = am.group(1)
                            native_edits.append((
                                am.end(),
                                f"\n                if (haikuIdRow >= 0 && {pos_var} == haikuIdRow) {{\n"
                                f"                    org.telegram.messenger.HaikuGramConfig.copyProfileId(getParentActivity(), userId, chatId, {chat_expr});\n"
                                f"                    return;\n"
                                f"                }}\n",
                            ))
                            la_ok = True
                            click_label = "onItemClick"

            if la_ok:
                edits.extend(native_edits)
                native_patched = True
                print(
                    f"[HaikuGram] ProfileActivity: added copyable ID / Bot API ID row "
                    f"(anchor={anchor_label}, fallback={fb_label}, vt={effective_vt}, cell={cell_hint}, click={click_label})."
                )
            else:
                _dump_diag("ProfileActivity ListAdapter methods/click handler incomplete — using Info-card runtime injector.")

    edits.extend(fallback_edits)
    if not edits:
        _dump_diag("ProfileActivity: neither native ListAdapter/fillItems nor createView fallback matched.")
        return

    for offset, snippet in sorted(edits, key=lambda x: x[0], reverse=True):
        text = text[:offset] + snippet + text[offset:]

    path.write_text(text, encoding="utf-8")
    if fallback_edits and not native_patched:
        print("[HaikuGram] ProfileActivity: installed Info-card runtime ID injector in createView/onResume.")


def verify_patch_results(root: Path) -> None:
    """Print a compact verification table and fail fast if critical injections are missing."""
    checks = [
        ("HaikuGramConfig.java (branding)", root / "TMessagesProj/src/main/java/org/telegram/messenger/HaikuGramConfig.java", "brandText(", True),
        ("HaikuGramConfig.java (ID modes)", root / "TMessagesProj/src/main/java/org/telegram/messenger/HaikuGramConfig.java", "id_display_mode", True),
        ("HaikuGramConfig.java (seconds)", root / "TMessagesProj/src/main/java/org/telegram/messenger/HaikuGramConfig.java", "show_seconds_in_clock", True),
        ("HaikuGramConfig.java (hide phone)", root / "TMessagesProj/src/main/java/org/telegram/messenger/HaikuGramConfig.java", "hide_phone_number", True),
        ("HaikuGramConfig.java (Copy+)", root / "TMessagesProj/src/main/java/org/telegram/messenger/HaikuGramConfig.java", "tryCopyPlus(", True),
        ("HaikuGramConfig.java (Quick Replies)", root / "TMessagesProj/src/main/java/org/telegram/messenger/HaikuGramConfig.java", "quick_replies_enabled", True),
        ("HaikuGramConfig.java (QR modes)", root / "TMessagesProj/src/main/java/org/telegram/messenger/HaikuGramConfig.java", "quick_replies_mode", True),
        ("HaikuGramConfig.java (Translate)", root / "TMessagesProj/src/main/java/org/telegram/messenger/HaikuGramConfig.java", "translate_button_enabled", True),
        ("HaikuGramConfig.java (Zalgo)", root / "TMessagesProj/src/main/java/org/telegram/messenger/HaikuGramConfig.java", "zalgo_filter", True),
        ("HaikuGramConfig.java (GitHub URL)", root / "TMessagesProj/src/main/java/org/telegram/messenger/HaikuGramConfig.java", "haikugrams/android", True),
        ("HaikuGramConfig.java (TG channel)", root / "TMessagesProj/src/main/java/org/telegram/messenger/HaikuGramConfig.java", "haikugram_fork", True),
        ("HaikuSettingsActivity.java (title)", root / "TMessagesProj/src/main/java/org/telegram/ui/HaikuSettingsActivity.java", 'titleView.setText("HaikuGram")', True),
        ("HaikuSettingsActivity.java (cats)", root / "TMessagesProj/src/main/java/org/telegram/ui/HaikuSettingsActivity.java", "TOS-брик", True),
        ("HaikuSettingsActivity.java (Copy+)", root / "TMessagesProj/src/main/java/org/telegram/ui/HaikuSettingsActivity.java", "Копировать+", True),
        ("HaikuSettingsActivity.java (Quick Replies)", root / "TMessagesProj/src/main/java/org/telegram/ui/HaikuSettingsActivity.java", "SCREEN_QUICK_REPLIES", True),
        ("HaikuSettingsActivity.java (Translate UI)", root / "TMessagesProj/src/main/java/org/telegram/ui/HaikuSettingsActivity.java", "SCREEN_TRANSLATE_TARGET_LANG", True),
        ("HaikuSettingsActivity.java (QR mode)", root / "TMessagesProj/src/main/java/org/telegram/ui/HaikuSettingsActivity.java", "Способ быстрых ответов", True),
        ("HaikuSettingsActivity.java (TG ID Dialog)", root / "TMessagesProj/src/main/java/org/telegram/ui/HaikuSettingsActivity.java", "RadioIndicatorView", True),
        ("SettingsActivity.java (row+click)", root / "TMessagesProj/src/main/java/org/telegram/ui/SettingsActivity.java", "HaikuSettingsActivity", True),
        ("LocaleController.java (branding)", root / "TMessagesProj/src/main/java/org/telegram/messenger/LocaleController.java", "brandText(", False),
        ("LocaleController.java (seconds)", root / "TMessagesProj/src/main/java/org/telegram/messenger/LocaleController.java", "isShowSecondsInClockEnabled", False),
        ("ActionBar.java (branding)", root / "TMessagesProj/src/main/java/org/telegram/ui/ActionBar/ActionBar.java", "brandCharSequence(", False),
        ("DialogsActivity.java (header)", root / "TMessagesProj/src/main/java/org/telegram/ui/DialogsActivity.java", "ensureHeaderBranded(", False),
        ("ProfileActivity.java (ID row)", root / "TMessagesProj/src/main/java/org/telegram/ui/ProfileActivity.java", "haikuIdRow", False),
        ("ProfileActivity.java (phone mask)", root / "TMessagesProj/src/main/java/org/telegram/ui/ProfileActivity.java", "HaikuGramConfig.maskPhone(", False),
        ("SettingsActivity.java (phone mask)", root / "TMessagesProj/src/main/java/org/telegram/ui/SettingsActivity.java", "HaikuGramConfig.maskPhone(", False),
        ("MessageObject.java (Zalgo hook)", root / "TMessagesProj/src/main/java/org/telegram/messenger/MessageObject.java", "HAIKU_ZALGO_HOOK", False),
        ("ChatActivity.java (anti-delete)", root / "TMessagesProj/src/main/java/org/telegram/ui/ChatActivity.java", "HAIKU_ANTI_DELETE_GUARD", True),
        ("ChatActivity.java (Copy+)", root / "TMessagesProj/src/main/java/org/telegram/ui/ChatActivity.java", "HAIKU_COPY_PLUS_GUARD", False),
        ("ChatActivity.java (Translate menu)", root / "TMessagesProj/src/main/java/org/telegram/ui/ChatActivity.java", "HAIKU_TRANSLATE_MENU_HOOK", False),
        ("ChatActivity.java (Quick Replies)", root / "TMessagesProj/src/main/java/org/telegram/ui/ChatActivity.java", "HAIKU_QUICK_REPLIES_OVERLAY", False),
        ("MentionsAdapter.java (QR sections)", root / "TMessagesProj/src/main/java/org/telegram/ui/Adapters/MentionsAdapter.java", "HAIKU_MENTIONS_ADAPTER", False),
        ("ChatMessageCell.java (trash+alpha)", root / "TMessagesProj/src/main/java/org/telegram/ui/Cells/ChatMessageCell.java", "onDrawHaikuInner", True),
        ("ChatMessageCell.java (trash width)", root / "TMessagesProj/src/main/java/org/telegram/ui/Cells/ChatMessageCell.java", "measureTimeHaikuInner", False),
        ("ChatMessageCell.java (Auto-Translate)", root / "TMessagesProj/src/main/java/org/telegram/ui/Cells/ChatMessageCell.java", "HAIKU_AUTO_TRANSLATE_HOOK", False),
        ("MessagesStorage.java (SQLite)", root / "TMessagesProj/src/main/java/org/telegram/messenger/MessagesStorage.java", "recordDeleted", False),
        ("ConnectionsManager.java (ghost)", root / "TMessagesProj/src/main/java/org/telegram/tgnet/ConnectionsManager.java", "shouldDropGhostRequest", False),
        ("UserConfig.java (local premium)", root / "TMessagesProj/src/main/java/org/telegram/messenger/UserConfig.java", "isLocalPremiumEnabled", False),
    ]
    print("\n[HaikuGram] ===== PATCH VERIFICATION =====")
    failed_critical = []
    for label, p, marker, critical in checks:
        ok = p.exists() and marker in p.read_text(encoding="utf-8", errors="ignore")
        status = "OK" if ok else ("FAIL" if critical else "WARN")
        print(f"[HaikuGram]   [{status}] {label}")
        if not ok and critical:
            failed_critical.append(label)
    print("[HaikuGram] ==============================\n")
    if failed_critical:
        print(f"[HaikuGram] ERROR: Critical patch check failed for: {', '.join(failed_critical)}", file=sys.stderr)
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply HaikuGram patch to Telegram-Android")
    parser.add_argument("repo_root", type=Path, help="Path to TelegramMessenger/Telegram-Android root")
    parser.add_argument("--package", default="org.haikugram.messenger", help="Custom applicationId")
    parser.add_argument("--app-name", default="haiku", help="Custom app display name (replaces 'Telegram')")
    parser.add_argument("--single-abi", default="arm64-v8a", help="Restrict native C++ build to one ABI (or 'all')")
    parser.add_argument("--api-id", default=os.environ.get("TELEGRAM_API_ID", ""), help="Optional APP_ID")
    parser.add_argument("--api-hash", default=os.environ.get("TELEGRAM_API_HASH", ""), help="Optional APP_HASH")
    args = parser.parse_args()

    root = args.repo_root.resolve()
    if not (root / "TMessagesProj").exists():
        print(f"[HaikuGram] ERROR: {root} does not look like Telegram-Android (TMessagesProj missing).", file=sys.stderr)
        sys.exit(1)

    print(f"[HaikuGram] Patching Telegram-Android at: {root}")
    write_haiku_classes(root, args.app_name)
    patch_logo(root)
    patch_branding(root, args.app_name)
    patch_locale_controller(root)
    patch_action_bar(root)
    patch_dialogs_activity_header(root)
    patch_package_id(root, args.package)
    patch_abi_filters(root, args.single_abi)
    patch_build_vars(root, args.api_id, args.api_hash)
    patch_message_object(root)
    patch_messages_storage(root)
    patch_connections_manager(root)
    patch_user_config(root)
    patch_send_messages_helper(root)
    patch_chat_message_cell(root)
    patch_chat_activity(root)
    patch_chat_activity_copy_plus(root)
    patch_chat_activity_translate(root)
    patch_chat_activity_quick_replies(root)
    patch_mentions_adapter(root)
    patch_settings_activity(root)
    patch_phone_masking(root)
    patch_profile_activity(root)
    verify_patch_results(root)
    print("[HaikuGram] Patch completed successfully!")


if __name__ == "__main__":
    main()
