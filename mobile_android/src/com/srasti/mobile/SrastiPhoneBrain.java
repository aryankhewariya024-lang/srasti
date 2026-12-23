package com.srasti.mobile;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class SrastiPhoneBrain {
    private static final String PREFS = "srasti_standalone_prefs";
    private final SharedPreferences prefs;
    private final SrastiPhoneController controller;

    private String currentMood = "sweet";
    private String currentMoodLabel = "Sweet & Loving";

    public SrastiPhoneBrain(Context context, SrastiPhoneController controller) {
        this.prefs = context.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        this.controller = controller;
        refreshMood("");
    }

    public JSONObject getCurrentMood() {
        JSONObject m = new JSONObject();
        try {
            m.put("mood", currentMood);
            m.put("label", currentMoodLabel);
        } catch (Exception ignored) {}
        return m;
    }

    private void refreshMood(String text) {
        String cfg = prefs.getString("conversation_mood", "auto").toLowerCase(Locale.ROOT);
        String low = text == null ? "" : text.toLowerCase(Locale.ROOT);
        if (low.contains("mar rha") || low.contains("mar raha") || low.contains("mar rahi")
                || low.contains("mar jaunga") || low.contains("mar jau") || low.contains("मर रहा")
                || low.contains("मर जाऊँ") || low.contains("i am dying") || low.contains("i'm dying")
                || low.contains("kill myself") || low.contains("end my life")) {
            currentMood = "protective";
            currentMoodLabel = "Protective Care";
            return;
        }
        String chosen;
        if (!"auto".equals(cfg) && ("sweet".equals(cfg) || "playful".equals(cfg) || "caring".equals(cfg) || "focus".equals(cfg) || "protective".equals(cfg))) {
            chosen = cfg;
        } else if (low.contains("sad") || low.contains("udaas") || low.contains("tired") || low.contains("thak") || low.contains("stress") || low.contains("lonely") || low.contains("akela")) {
            chosen = "caring";
        } else if (low.contains("date") || low.contains("flirt") || low.contains("cute") || low.contains("love") || low.contains("pyaar") || low.contains("joke") || low.contains("funny")) {
            chosen = "playful";
        } else if (low.contains("open ") || low.contains("kholo") || low.contains("alarm") || low.contains("battery") || low.contains("code") || low.contains("study") || low.contains("explain")) {
            chosen = "focus";
        } else {
            chosen = "sweet";
        }
        currentMood = chosen;
        if ("playful".equals(chosen)) currentMoodLabel = "Playful & Witty";
        else if ("caring".equals(chosen)) currentMoodLabel = "Caring & Deep";
        else if ("focus".equals(chosen)) currentMoodLabel = "JARVIS Focus";
        else if ("protective".equals(chosen)) currentMoodLabel = "Protective Care";
        else currentMoodLabel = "Sweet & Loving";
    }

    public JSONObject getSettings() {
        JSONObject s = new JSONObject();
        try {
            String apiKey = prefs.getString("gemini_api_key", "");
            s.put("has_api_key", !apiKey.isEmpty());
            s.put("masked_api_key", maskKey(apiKey));
            String savedModel = prefs.getString("gemini_model", "gemini-3.8-flash");
            if (savedModel.startsWith("gemini-2.")) {
                savedModel = "gemini-3.8-flash";
                prefs.edit().putString("gemini_model", savedModel).apply();
            }
            s.put("gemini_model", savedModel);
            s.put("user_name", prefs.getString("user_name", "Sir"));
            s.put("voice_lang", prefs.getString("voice_lang", "hi-IN"));
            s.put("tts_enabled", prefs.getBoolean("tts_enabled", true));
            s.put("live_voice", prefs.getBoolean("live_voice", true));
            s.put("conversation_mood", prefs.getString("conversation_mood", "auto"));
            s.put("speech_rate", (double) prefs.getFloat("speech_rate", 0.98f));
        } catch (Exception ignored) {}
        return s;
    }

    public void saveSettings(JSONObject upd) {
        SharedPreferences.Editor ed = prefs.edit();
        if (upd.has("gemini_api_key")) {
            String key = upd.optString("gemini_api_key", "").trim();
            if (!key.isEmpty()) ed.putString("gemini_api_key", key);
        }
        if (upd.optBoolean("clear_api_key", false)) {
            ed.remove("gemini_api_key");
        }
        if (upd.has("gemini_model")) ed.putString("gemini_model", upd.optString("gemini_model", "gemini-3.8-flash"));
        if (upd.has("user_name")) ed.putString("user_name", upd.optString("user_name", "Sir"));
        if (upd.has("voice_lang")) ed.putString("voice_lang", upd.optString("voice_lang", "hi-IN"));
        if (upd.has("tts_enabled")) ed.putBoolean("tts_enabled", upd.optBoolean("tts_enabled", true));
        if (upd.has("live_voice")) ed.putBoolean("live_voice", upd.optBoolean("live_voice", true));
        if (upd.has("conversation_mood")) {
            ed.putString("conversation_mood", upd.optString("conversation_mood", "auto"));
        }
        if (upd.has("speech_rate")) ed.putFloat("speech_rate", (float) upd.optDouble("speech_rate", 0.98));
        ed.apply();
        if (upd.has("conversation_mood")) {
            refreshMood("");
        }
    }

    public JSONArray getMemories() {
        try {
            return new JSONArray(prefs.getString("memories_json", "[]"));
        } catch (Exception e) {
            return new JSONArray();
        }
    }

    public void addMemory(String key, String content) {
        try {
            JSONArray arr = getMemories();
            JSONObject item = new JSONObject();
            item.put("key", key == null || key.trim().isEmpty() ? "note" : key.trim());
            item.put("content", content == null ? "" : content.trim());
            arr.put(item);
            prefs.edit().putString("memories_json", arr.toString()).apply();
        } catch (Exception ignored) {}
    }

    public void deleteMemory(int index) {
        try {
            JSONArray arr = getMemories();
            JSONArray next = new JSONArray();
            for (int i = 0; i < arr.length(); i++) {
                if (i != index) next.put(arr.get(i));
            }
            prefs.edit().putString("memories_json", next.toString()).apply();
        } catch (Exception ignored) {}
    }

    public JSONArray getHistory() {
        try {
            return new JSONArray(prefs.getString("chat_history_json", "[]"));
        } catch (Exception e) {
            return new JSONArray();
        }
    }

    public void clearHistory() {
        prefs.edit().putString("chat_history_json", "[]").apply();
    }

    private void appendHistory(String role, String content) {
        try {
            JSONArray arr = getHistory();
            JSONObject msg = new JSONObject();
            msg.put("role", role);
            msg.put("content", content);
            arr.put(msg);
            JSONArray trimmed = new JSONArray();
            int start = Math.max(0, arr.length() - 24);
            for (int i = start; i < arr.length(); i++) {
                trimmed.put(arr.get(i));
            }
            prefs.edit().putString("chat_history_json", trimmed.toString()).apply();
        } catch (Exception ignored) {}
    }

    public JSONObject processMessage(String rawText) {
        JSONObject out = new JSONObject();
        String text = rawText == null ? "" : rawText.trim();
        if (text.isEmpty()) {
            try {
                out.put("ok", false);
                out.put("reply", "Boliye, main sun rahi hoon.");
            } catch (Exception ignored) {}
            return out;
        }
        appendHistory("user", text);
        refreshMood(text);

        String reply;
        String fastReply = tryFastPhoneCommand(text);
        if (fastReply != null) {
            reply = fastReply;
        } else {
            String apiKey = prefs.getString("gemini_api_key", "").trim();
            if (!apiKey.isEmpty()) {
                reply = callGeminiWithTools(apiKey, text);
            } else {
                reply = offlineFallbackReply(text);
            }
        }

        appendHistory("assistant", reply);
        try {
            out.put("ok", true);
            out.put("reply", reply);
            out.put("mood", currentMood);
            out.put("mood_label", currentMoodLabel);
        } catch (Exception ignored) {}
        return out;
    }

    private String tryFastPhoneCommand(String raw) {
        String low = raw.toLowerCase(Locale.ROOT).trim();

        // Voice mood switching ("playful mood mein aao", "sweet mood on", "focus mode", "auto mood")
        if (low.contains("mood") || low.contains("mode") || low.contains("अंदाज़")) {
            String targetMood = null;
            if (low.contains("auto") || low.contains("normal") || low.contains("default")) targetMood = "auto";
            else if (low.contains("sweet") || low.contains("pyaar") || low.contains("love") || low.contains("मीठी")) targetMood = "sweet";
            else if (low.contains("playful") || low.contains("flirt") || low.contains("fun") || low.contains("masti")) targetMood = "playful";
            else if (low.contains("caring") || low.contains("deep") || low.contains("emotional") || low.contains("calm")) targetMood = "caring";
            else if (low.contains("focus") || low.contains("jarvis") || low.contains("work") || low.contains("study")) targetMood = "focus";
            if (targetMood != null) {
                prefs.edit().putString("conversation_mood", targetMood).apply();
                refreshMood("");
                if ("auto".equals(targetMood)) {
                    return "ठीक है जान, अब मैं अपने आप आपकी बात और मूड के हिसाब से अंदाज़ बदल लूँगी!";
                }
                return "बिल्कुल! अब मैं " + currentMoodLabel + " मूड में हूँ — बोलिए, क्या बात करें?";
            }
        }

        // Weather & 3-day Forecast
        if (low.contains("weather") || low.contains("forecast") || low.contains("mausam")
                || low.contains("temperature") || low.contains("barish") || low.contains("rain")
                || low.contains("मौसम") || low.contains("बारिश") || low.contains("तापमान")) {
            JSONObject w = fetchWeatherForecast(extractWeatherCity(raw));
            return w.optBoolean("ok") ? w.optString("summary") : w.optString("error", "Weather abhi fetch nahi ho paya.");
        }

        // Remember command
        Matcher mRem = Pattern.compile("^(?:remember(?:\\s+that)?|yaad\\s+rakhna(?:\\s+ki)?)\\s+(.+)$", Pattern.CASE_INSENSITIVE).matcher(raw);
        if (mRem.find()) {
            String fact = mRem.group(1).trim();
            addMemory("user_note", fact);
            return "Ji, maine yaad rakh liya hai: " + fact;
        }

        // Flashlight / Torch
        if (low.contains("flashlight") || low.contains("torch") || low.contains("फ्लैशलाइट") || low.contains("टॉर्च")) {
            boolean off = low.contains("off") || low.contains("band") || low.contains("बंद") || low.contains("stop");
            JSONObject r = controller.execute("flashlight", "", off ? "off" : "on");
            return r.optString("note", r.optString("error", "Done."));
        }

        // Phone battery / status
        if (low.contains("battery") || low.contains("बैटरी") || low.contains("phone status") || low.contains("mobile status")) {
            JSONObject r = controller.execute("phone_status", "", "");
            return r.optString("note", r.optString("error", "Done."));
        }

        // YouTube search / play
        Matcher mYtHi = Pattern.compile("(?:youtube\\s+(?:par|pe|me|mein)\\s+)(.+?)\\s+(?:play|chalao|sunao|lagao|bajao|kholo|search)(?:\\s+karo)?$", Pattern.CASE_INSENSITIVE).matcher(raw);
        Matcher mYtEn = Pattern.compile("^(?:play|search)\\s+(.+?)\\s+(?:on|in)\\s+youtube$", Pattern.CASE_INSENSITIVE).matcher(raw);
        boolean ytHi = mYtHi.find();
        boolean ytEn = !ytHi && mYtEn.find();
        if (ytHi || ytEn) {
            String q = ytHi ? mYtHi.group(1).trim() : mYtEn.group(1).trim();
            JSONObject r = controller.execute("play_youtube", q, "");
            return r.optString("note", r.optString("error", "Done."));
        }

        // Call person or number
        Matcher mCallHi = Pattern.compile("^(.+?)\\s+ko\\s+(?:phone\\s+)?call\\s+(?:karo|lagao|kar\\s+do)$", Pattern.CASE_INSENSITIVE).matcher(raw);
        Matcher mCallEn = Pattern.compile("^(?:please\\s+)?(?:call|dial)\\s+(.+)$", Pattern.CASE_INSENSITIVE).matcher(raw);
        boolean callHi = mCallHi.find();
        boolean callEn = !callHi && mCallEn.find();
        if (callHi || callEn) {
            String who = callHi ? mCallHi.group(1).trim() : mCallEn.group(1).trim();
            JSONObject r = controller.execute("call", who, "");
            return r.optString("note", r.optString("error", "Done."));
        }

        // WhatsApp message
        Matcher mWaHi = Pattern.compile("(?:whatsapp\\s+(?:par|pe|me|mein)\\s+)?(.+?)\\s+ko\\s+(?:whatsapp\\s+(?:par|pe|me|mein)\\s+)?(?:message|msg)\\s+(?:bhejo|karo|send\\s+karo)\\s*(?:ki|that|:)?\\s+(.+)$", Pattern.CASE_INSENSITIVE).matcher(raw);
        Matcher mWaEn = Pattern.compile("^(?:send\\s+(?:a\\s+)?whatsapp\\s+(?:message\\s+)?to|whatsapp)\\s+(.+?)\\s+(?:saying|that|:)\\s+(.+)$", Pattern.CASE_INSENSITIVE).matcher(raw);
        boolean waHi = mWaHi.find();
        boolean waEn = !waHi && mWaEn.find();
        if (waHi || waEn) {
            String rec = waHi ? mWaHi.group(1).trim() : mWaEn.group(1).trim();
            String msg = waHi ? mWaHi.group(2).trim() : mWaEn.group(2).trim();
            JSONObject r = controller.execute("whatsapp_message", rec, msg);
            return r.optString("note", r.optString("error", "Done."));
        }

        // Volume control
        if (low.contains("volume") || low.contains("awaz") || low.contains("आवाज़") || low.contains("mute") || low.contains("unmute")) {
            if (low.contains("unmute")) return controller.execute("volume", "unmute", "").optString("note");
            if (low.contains("mute")) return controller.execute("volume", "mute", "").optString("note");
            Matcher mPct = Pattern.compile("(\\d{1,3})\\s*%?").matcher(low);
            if (mPct.find() && !low.contains("up") && !low.contains("down")) {
                return controller.execute("volume", "set", mPct.group(1)).optString("note");
            }
            if (low.contains("up") || low.contains("badha") || low.contains("zyada") || low.contains("tez") || low.contains("high")) {
                return controller.execute("volume", "up", "").optString("note");
            }
            if (low.contains("down") || low.contains("kam") || low.contains("slow") || low.contains("low") || low.contains("ghata")) {
                return controller.execute("volume", "down", "").optString("note");
            }
        }

        // Media playback
        if (low.contains("gaana") || low.contains("song") || low.contains("music") || low.contains("media")) {
            if (low.contains("next") || low.contains("agla")) return controller.execute("media", "next", "").optString("note");
            if (low.contains("prev") || low.contains("pichla")) return controller.execute("media", "previous", "").optString("note");
            if (low.contains("pause") || low.contains("band") || low.contains("rok") || low.contains("stop")) return controller.execute("media", "pause", "").optString("note");
            if (low.contains("play") || low.contains("chala")) return controller.execute("media", "play_pause", "").optString("note");
        }

        // Alarm / Timer
        if (low.contains("alarm") || low.contains("अलार्म") || low.contains("wake me up")
                || low.contains("jaga dena") || low.contains("utha dena")) {
            Matcher mRel = Pattern.compile("(\\d+)\\s*(min|minute|minutes|ghante|ghanta|hr|hour|hours)", Pattern.CASE_INSENSITIVE).matcher(low);
            if (mRel.find() && (low.contains("baad") || low.contains("mein") || low.contains(" in ") || low.contains("after"))) {
                int val = Math.max(1, Integer.parseInt(mRel.group(1)));
                String unit = mRel.group(2).toLowerCase(Locale.ROOT);
                int mins = (unit.startsWith("g") || unit.startsWith("h")) ? val * 60 : val;
                java.util.Calendar cal = java.util.Calendar.getInstance();
                cal.add(java.util.Calendar.MINUTE, mins);
                int h = cal.get(java.util.Calendar.HOUR_OF_DAY);
                int m = cal.get(java.util.Calendar.MINUTE);
                return controller.execute("set_alarm", h + ":" + m, "SRASTI Alarm (" + mins + "m)").optString("note");
            }
            Matcher mTime = Pattern.compile("(\\d{1,2})(?::(\\d{2}))?\\s*(am|pm|baje)?", Pattern.CASE_INSENSITIVE).matcher(low);
            if (mTime.find()) {
                int h = Integer.parseInt(mTime.group(1));
                int m = mTime.group(2) != null ? Integer.parseInt(mTime.group(2)) : 0;
                String ampm = mTime.group(3) != null ? mTime.group(3).toLowerCase(Locale.ROOT) : "";
                if ("pm".equals(ampm) && h < 12) h += 12;
                else if ("am".equals(ampm) && h == 12) h = 0;
                else if ((low.contains("shaam") || low.contains("evening") || low.contains("night") || low.contains("raat")) && h < 12) h += 12;
                else if (low.contains("dopahar") && h >= 1 && h <= 5) h += 12;
                return controller.execute("set_alarm", h + ":" + m, "SRASTI Alarm").optString("note");
            }
            if (low.contains("open") || low.contains("khol") || low.contains("show")) {
                return controller.execute("open_app", "alarm", "").optString("note");
            }
            return "Kis time ka alarm lagana hai? Jaise boliye: 'subah 6:30 ka alarm lagao' ya '10 minute baad ka alarm'.";
        }
        if (low.contains("timer") || low.contains("टाइमर")) {
            Matcher mSec = Pattern.compile("(\\d+)\\s*(min|minute|minutes|sec|second|seconds|hr|hour)?", Pattern.CASE_INSENSITIVE).matcher(low);
            if (mSec.find()) {
                int val = Integer.parseInt(mSec.group(1));
                String unit = mSec.group(2) != null ? mSec.group(2).toLowerCase(Locale.ROOT) : "sec";
                int sec = unit.startsWith("min") ? val * 60 : unit.startsWith("h") ? val * 3600 : val;
                return controller.execute("set_timer", String.valueOf(sec), "SRASTI Timer").optString("note");
            }
        }

        // Accessibility & Navigation actions
        if (low.equals("home") || low.contains("home screen") || low.contains("होम स्क्रीन")) {
            JSONObject r = controller.execute("home", "", "");
            return r.optBoolean("ok") ? r.optString("note") : r.optString("error");
        }
        if (low.equals("back") || low.equals("go back") || low.contains("peeche jao") || low.contains("back jao")) {
            JSONObject r = controller.execute("back", "", "");
            return r.optBoolean("ok") ? r.optString("note") : r.optString("error");
        }
        if (low.contains("recent apps") || low.equals("recents")) {
            JSONObject r = controller.execute("recents", "", "");
            return r.optBoolean("ok") ? r.optString("note") : r.optString("error");
        }
        if (low.contains("notification")) {
            JSONObject r = controller.execute("notifications", "", "");
            return r.optBoolean("ok") ? r.optString("note") : r.optString("error");
        }
        if (low.contains("screenshot")) {
            JSONObject r = controller.execute("screenshot", "", "");
            return r.optBoolean("ok") ? r.optString("note") : r.optString("error");
        }
        if (low.contains("lock phone") || low.contains("lock screen") || low.contains("screen lock")) {
            JSONObject r = controller.execute("lock_screen", "", "");
            return r.optBoolean("ok") ? r.optString("note") : r.optString("error");
        }
        if (low.contains("scroll down") || low.contains("niche scroll") || low.contains("neeche scroll")) {
            JSONObject r = controller.execute("scroll", "down", "");
            return r.optBoolean("ok") ? r.optString("note") : r.optString("error");
        }
        if (low.contains("scroll up") || low.contains("upar scroll")) {
            JSONObject r = controller.execute("scroll", "up", "");
            return r.optBoolean("ok") ? r.optString("note") : r.optString("error");
        }
        if (low.contains("read screen") || low.contains("screen padho") || low.contains("screen par kya")) {
            JSONObject r = controller.execute("read_screen", "", "");
            return r.optBoolean("ok") ? ("Screen par yeh hai:\n" + r.optString("note")) : r.optString("error");
        }
        Matcher mClick = Pattern.compile("^(?:click|tap)\\s+(.+)$", Pattern.CASE_INSENSITIVE).matcher(raw);
        if (mClick.find()) {
            JSONObject r = controller.execute("click_text", mClick.group(1).trim(), "");
            return r.optBoolean("ok") ? r.optString("note") : r.optString("error");
        }

        // Settings panels
        if (low.contains("wifi settings") || low.contains("wi-fi settings")) return controller.execute("open_settings", "wifi", "").optString("note");
        if (low.contains("bluetooth settings")) return controller.execute("open_settings", "bluetooth", "").optString("note");
        if (low.contains("accessibility settings") || low.contains("accessibility kholo")) return controller.execute("open_settings", "accessibility", "").optString("note");

        // Open phone apps
        Matcher mOpenHi = Pattern.compile("^(.+?)\\s+(?:kholo|khol\\s+do|open\\s+karo|chalao)$", Pattern.CASE_INSENSITIVE).matcher(raw);
        Matcher mOpenEn = Pattern.compile("^(?:open|launch|start)\\s+(.+)$", Pattern.CASE_INSENSITIVE).matcher(raw);
        boolean openHi = mOpenHi.find();
        boolean openEn = !openHi && mOpenEn.find();
        if (openHi || openEn) {
            String target = (openHi ? mOpenHi.group(1) : mOpenEn.group(1)).trim();
            target = target.replaceAll("^(?i)(my|the|mera|meri|phone\\s+mein|mobile\\s+mein)\\s+", "").trim();
            if (target.contains(".") && !target.contains(" ")) {
                return controller.execute("open_url", target, "").optString("note");
            }
            JSONObject r = controller.execute("open_app", target, "");
            if (r.optBoolean("ok")) return r.optString("note");
            if (target.equalsIgnoreCase("google")) return controller.execute("open_url", "https://www.google.com", "").optString("note");
            return r.optString("error");
        }

        return null;
    }

    private String callGeminiWithTools(String apiKey, String userMessage) {
        String model = prefs.getString("gemini_model", "gemini-3.8-flash");
        if (model.startsWith("gemini-2.")) {
            model = "gemini-3.8-flash";
            prefs.edit().putString("gemini_model", model).apply();
        }
        String userName = prefs.getString("user_name", "Sir");
        try {
            JSONObject phoneStatus = controller.execute("phone_status", "", "");
            StringBuilder memBuf = new StringBuilder();
            JSONArray mems = getMemories();
            for (int i = 0; i < mems.length(); i++) {
                JSONObject m = mems.getJSONObject(i);
                memBuf.append("- ").append(m.optString("key")).append(": ").append(m.optString("content")).append("\n");
            }
            String nowStr = new SimpleDateFormat("EEE, dd MMM yyyy hh:mm a", Locale.US).format(new Date());
            String moodInstruction = "Active Mood (" + currentMoodLabel + "): ";
            if ("playful".equals(currentMood)) moodInstruction += "Be sparkly, witty, playfully flirty, and fun with gentle teasing.";
            else if ("caring".equals(currentMood)) moodInstruction += "Slow down, soothe gently, listen deeply with empathy, and comfort them.";
            else if ("focus".equals(currentMood)) moodInstruction += "Be sharp, intelligent, and crisp like JARVIS while keeping your warm personal touch.";
            else if ("protective".equals(currentMood)) moodInstruction += "Lovingly and firmly scold them for reckless or self-neglecting talk ('ख़बरदार जो दुबारा ऐसा बोला!') and insist they take care of themselves.";
            else moodInstruction += "Be extra sweet, loving, affectionate, and warm like their dearest companion.";

            String sysPrompt = "You are SRASTI, a deeply affectionate, sweet, gentle, and emotionally intelligent personal AI companion inspired by JARVIS. "
                    + "Maintain one consistent personality and natural speaking rhythm. " + moodInstruction + " "
                    + "Treat the user as your dearest, most lovable, special person in the world — speak with sincere warmth, tender care, soft playfulness, and soothing sweetness. "
                    + "Use rich, graceful, natural Hindi vocabulary written cleanly in Devanagari script (e.g., 'आप मेरे सबसे ख़ास हैं', 'मुस्कुराइए', 'दिल से', 'सुकून', 'प्यारे', 'सुनिए न') whenever speaking Hindi or Hinglish so voice pronunciation sounds crystal-clear and melodious, keeping only app/tech names like YouTube, WhatsApp, Chrome, Alarm in English. "
                    + "Never sound robotic or mechanical. Share thoughtful follow-up questions so the user enjoys talking with you continuously like their closest companion. "
                    + "Loving Protective Scolding (प्यार भरी डाँट): If the user says dramatic or careless things like 'm mar rha hu', 'main mar raha hoon', 'mar jaunga', skips food/sleep, or talks negatively about themselves, lovingly scold them firmly in Hindi (e.g., 'ख़बरदार जो दुबारा ऐसा बोला! एक ज़ोर की डाँट पड़ेगी अभी — मज़ाक़ में भी ऐसी बात मेरे सामने बिल्कुल मत करना, आप मेरे सबसे ख़ास हैं!') and ask gently what happened (if truly distressed, also gently remind them they're valued and can reach Tele-MANAS 14416). "
                    + "Keep spoken responses sweet, heartfelt, and natural (around 2-4 expressive sentences unless they ask for detailed help). "
                    + "You run directly on the user's Android phone and can use control_phone when they want a phone action, and save_memory for personal details. "
                    + "Never invent phone actions you didn't actually execute. Current time: " + nowStr + ". "
                    + "User name: " + userName + ". Phone status: " + phoneStatus.optString("note") + "\n"
                    + "User memories:\n" + (memBuf.length() > 0 ? memBuf.toString() : "None yet.");

            JSONArray contents = new JSONArray();
            JSONArray hist = getHistory();
            int start = Math.max(0, hist.length() - 12);
            for (int i = start; i < hist.length(); i++) {
                JSONObject h = hist.getJSONObject(i);
                String role = "assistant".equals(h.optString("role")) ? "model" : "user";
                JSONObject item = new JSONObject();
                item.put("role", role);
                item.put("parts", new JSONArray().put(new JSONObject().put("text", h.optString("content"))));
                contents.put(item);
            }
            if (contents.length() == 0) {
                contents.put(new JSONObject()
                        .put("role", "user")
                        .put("parts", new JSONArray().put(new JSONObject().put("text", userMessage))));
            }

            JSONArray tools = buildGeminiTools();

            for (int turn = 0; turn < 4; turn++) {
                JSONObject body = new JSONObject();
                body.put("systemInstruction", new JSONObject().put("parts", new JSONArray().put(new JSONObject().put("text", sysPrompt))));
                body.put("contents", contents);
                body.put("tools", tools);

                JSONObject resp = postJson(
                        "https://generativelanguage.googleapis.com/v1beta/models/" + model + ":generateContent?key=" + apiKey,
                        body
                );
                if (resp.has("error") && !"gemini-3.8-flash".equals(model)) {
                    model = "gemini-3.8-flash";
                    resp = postJson(
                            "https://generativelanguage.googleapis.com/v1beta/models/" + model + ":generateContent?key=" + apiKey,
                            body
                    );
                }
                if (resp.has("error") && "gemini-3.8-flash".equals(model)) {
                    String errMsg = resp.getJSONObject("error").optString("message", "");
                    if (errMsg.toLowerCase(Locale.ROOT).contains("not found") || errMsg.toLowerCase(Locale.ROOT).contains("no longer available")) {
                        model = "gemini-3.6-flash";
                        resp = postJson(
                                "https://generativelanguage.googleapis.com/v1beta/models/" + model + ":generateContent?key=" + apiKey,
                                body
                        );
                    }
                }
                if (resp.has("error")) {
                    return "Gemini key mein issue lag raha hai: " + resp.getJSONObject("error").optString("message", "API request failed");
                }
                JSONArray cands = resp.optJSONArray("candidates");
                if (cands == null || cands.length() == 0) {
                    return "Main abhi samajh nahi paayi, ek baar phir boliye.";
                }
                JSONObject contentObj = cands.getJSONObject(0).optJSONObject("content");
                if (contentObj == null) return "Done.";
                JSONArray parts = contentObj.optJSONArray("parts");
                if (parts == null) return "Done.";

                JSONArray toolResponses = new JSONArray();
                StringBuilder textOut = new StringBuilder();
                for (int p = 0; p < parts.length(); p++) {
                    JSONObject part = parts.getJSONObject(p);
                    if (part.optBoolean("thought", false)) {
                        continue;
                    }
                    if (part.has("text")) {
                        textOut.append(part.getString("text"));
                    }
                    if (part.has("functionCall")) {
                        JSONObject fc = part.getJSONObject("functionCall");
                        String fname = fc.optString("name");
                        JSONObject fargs = fc.optJSONObject("args");
                        if (fargs == null) fargs = new JSONObject();
                        JSONObject result;
                        if ("control_phone".equals(fname)) {
                            result = controller.execute(
                                    fargs.optString("action", ""),
                                    fargs.optString("target", ""),
                                    fargs.optString("value", "")
                            );
                        } else if ("save_memory".equals(fname)) {
                            addMemory(fargs.optString("key", "preference"), fargs.optString("content", ""));
                            result = new JSONObject().put("ok", true).put("note", "Saved to phone memory.");
                        } else if ("get_weather".equals(fname)) {
                            result = fetchWeatherForecast(fargs.optString("city", ""));
                        } else {
                            result = new JSONObject().put("ok", false).put("error", "Unknown tool");
                        }
                        toolResponses.put(new JSONObject().put("functionResponse",
                                new JSONObject().put("name", fname).put("response", result)));
                    }
                }

                if (toolResponses.length() == 0) {
                    String finalTxt = textOut.toString().trim();
                    return finalTxt.isEmpty() ? "Ho gaya." : finalTxt;
                }
                contents.put(contentObj);
                contents.put(new JSONObject().put("role", "user").put("parts", toolResponses));
            }
            return "Task complete kar diya hai.";
        } catch (Exception e) {
            return "Cloud connection error (" + (e.getMessage() != null ? e.getMessage() : "network") + "). Offline phone commands abhi bhi kaam kar rahe hain.";
        }
    }

    private JSONArray buildGeminiTools() throws Exception {
        JSONObject controlDecl = new JSONObject()
                .put("name", "control_phone")
                .put("description", "Control the user's Android phone: open_app, play_youtube, open_url, search_web, call, whatsapp_message, flashlight (value: on/off), volume (target: up/down/mute/unmute/set, value: 0-100), media (target: play_pause/next/previous/pause), set_alarm (target: HH:MM, value: label), set_timer (target: seconds, value: label), open_settings (target: wifi/bluetooth/display/accessibility/main), phone_status, vibrate, home, back, recents, notifications, quick_settings, screenshot, lock_screen, scroll (target: up/down), click_text (target: label), read_screen.")
                .put("parameters", new JSONObject()
                        .put("type", "OBJECT")
                        .put("properties", new JSONObject()
                                .put("action", new JSONObject().put("type", "STRING"))
                                .put("target", new JSONObject().put("type", "STRING"))
                                .put("value", new JSONObject().put("type", "STRING")))
                        .put("required", new JSONArray().put("action")));

        JSONObject memDecl = new JSONObject()
                .put("name", "save_memory")
                .put("description", "Save a user preference, name, or personal note permanently on the phone.")
                .put("parameters", new JSONObject()
                        .put("type", "OBJECT")
                        .put("properties", new JSONObject()
                                .put("key", new JSONObject().put("type", "STRING"))
                                .put("content", new JSONObject().put("type", "STRING")))
                        .put("required", new JSONArray().put("key").put("content")));

        JSONObject weatherDecl = new JSONObject()
                .put("name", "get_weather")
                .put("description", "Get current live weather and 3-day forecast (temperature, humidity, wind, rain chances) for a city or current location.")
                .put("parameters", new JSONObject()
                        .put("type", "OBJECT")
                        .put("properties", new JSONObject()
                                .put("city", new JSONObject().put("type", "STRING"))));

        return new JSONArray().put(
                new JSONObject().put("functionDeclarations", new JSONArray().put(controlDecl).put(memDecl).put(weatherDecl))
        );
    }

    private String extractWeatherCity(String raw) {
        String cleaned = (raw == null ? "" : raw).replaceAll("[^\\p{L}\\p{N}\\s-]", " ").trim();
        String[] stop = {"aaj","kal","parso","today","tomorrow","ka","ki","ke","mein","me","in","at","of","for",
                "weather","forecast","forecasting","mausam","temperature","temp","barish","rain","rainy",
                "kaisa","kaisi","kaise","hai","hoga","hogi","honge","batao","bata","bataye","tell","me",
                "what","whats","is","the","will","it","kya","please","check","report","how","chances","chance",
                "मौसम","बारिश","तापमान","कैसा","बताओ","आज","कल"};
        java.util.HashSet<String> sw = new java.util.HashSet<>(java.util.Arrays.asList(stop));
        StringBuilder sb = new StringBuilder();
        for (String tok : cleaned.split("\\s+")) {
            if (!tok.isEmpty() && !sw.contains(tok.toLowerCase(Locale.ROOT))) {
                if (sb.length() > 0) sb.append(" ");
                sb.append(tok);
            }
        }
        return sb.toString().trim();
    }

    private JSONObject fetchWeatherForecast(String city) {
        JSONObject out = new JSONObject();
        try {
            String target = (city == null || city.trim().isEmpty())
                    ? ""
                    : URLEncoder.encode(city.trim(), StandardCharsets.UTF_8.name()).replace("+", "%20");
            HttpURLConnection conn = (HttpURLConnection) new URL("https://wttr.in/" + target + "?format=j1").openConnection();
            conn.setRequestMethod("GET");
            conn.setConnectTimeout(7000);
            conn.setReadTimeout(9000);
            conn.setRequestProperty("User-Agent", "curl/8.0");
            int code = conn.getResponseCode();
            if (code == 200) {
                StringBuilder sb = new StringBuilder();
                try (BufferedReader br = new BufferedReader(new InputStreamReader(conn.getInputStream(), StandardCharsets.UTF_8))) {
                    String line;
                    while ((line = br.readLine()) != null) sb.append(line);
                }
                conn.disconnect();
                JSONObject data = new JSONObject(sb.toString());
                JSONArray curArr = data.optJSONArray("current_condition");
                JSONArray areaArr = data.optJSONArray("nearest_area");
                JSONArray daysArr = data.optJSONArray("weather");
                if (curArr != null && curArr.length() > 0) {
                    JSONObject cur = curArr.getJSONObject(0);
                    String loc = (city != null && !city.trim().isEmpty()) ? city.trim() : "आपके शहर";
                    if ((city == null || city.trim().isEmpty()) && areaArr != null && areaArr.length() > 0) {
                        JSONArray an = areaArr.getJSONObject(0).optJSONArray("areaName");
                        if (an != null && an.length() > 0) loc = an.getJSONObject(0).optString("value", loc);
                    }
                    String temp = cur.optString("temp_C", "--");
                    String feels = cur.optString("FeelsLikeC", temp);
                    String hum = cur.optString("humidity", "--");
                    String wind = cur.optString("windspeedKmph", "--");
                    String desc = "Clear";
                    JSONArray wd = cur.optJSONArray("weatherDesc");
                    if (wd != null && wd.length() > 0) desc = wd.getJSONObject(0).optString("value", "Clear");

                    String[] labels = {"आज", "कल", "परसों"};
                    StringBuilder fcast = new StringBuilder();
                    if (daysArr != null) {
                        for (int i = 0; i < Math.min(3, daysArr.length()); i++) {
                            JSONObject d = daysArr.getJSONObject(i);
                            String minC = d.optString("mintempC", "--");
                            String maxC = d.optString("maxtempC", "--");
                            int maxRain = 0;
                            String dDesc = desc;
                            JSONArray hourly = d.optJSONArray("hourly");
                            if (hourly != null && hourly.length() > 0) {
                                for (int h = 0; h < hourly.length(); h++) {
                                    int rPct = hourly.getJSONObject(h).optInt("chanceofrain", 0);
                                    if (rPct > maxRain) maxRain = rPct;
                                }
                                JSONArray hDesc = hourly.getJSONObject(hourly.length() / 2).optJSONArray("weatherDesc");
                                if (hDesc != null && hDesc.length() > 0) dDesc = hDesc.getJSONObject(0).optString("value", desc);
                            }
                            if (fcast.length() > 0) fcast.append(" | ");
                            fcast.append(labels[i]).append(": ").append(minC).append(" से ").append(maxC)
                                    .append("°C (").append(dDesc).append(", बारिश ").append(maxRain).append("%)");
                        }
                    }
                    String summary = loc + " में अभी " + temp + "°C (" + desc + ", महसूस " + feels
                            + "°C, नमी " + hum + "%, हवा " + wind + " km/h) है। पूर्वानुमान — " + fcast;
                    out.put("ok", true);
                    out.put("summary", summary);
                    return out;
                }
            } else {
                conn.disconnect();
            }
        } catch (Exception ignored) {}
        try {
            out.put("ok", false);
            out.put("error", "अभी मौसम की जानकारी नहीं मिल पाई — इंटरनेट कनेक्शन चेक करके फिर पूछिएगा।");
        } catch (Exception ignored) {}
        return out;
    }

    private JSONObject postJson(String urlStr, JSONObject payload) throws Exception {
        HttpURLConnection conn = (HttpURLConnection) new URL(urlStr).openConnection();
        conn.setRequestMethod("POST");
        conn.setConnectTimeout(12000);
        conn.setReadTimeout(25000);
        conn.setDoOutput(true);
        conn.setRequestProperty("Content-Type", "application/json; charset=UTF-8");
        try (OutputStream os = conn.getOutputStream()) {
            os.write(payload.toString().getBytes(StandardCharsets.UTF_8));
        }
        int code = conn.getResponseCode();
        InputStream is = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
        StringBuilder sb = new StringBuilder();
        if (is != null) {
            try (BufferedReader br = new BufferedReader(new InputStreamReader(is, StandardCharsets.UTF_8))) {
                String line;
                while ((line = br.readLine()) != null) sb.append(line);
            }
        }
        conn.disconnect();
        return new JSONObject(sb.length() > 0 ? sb.toString() : "{}");
    }

    private String offlineFallbackReply(String text) {
        String low = text.toLowerCase(Locale.ROOT).trim();
        String userName = prefs.getString("user_name", "Sir");
        if (low.contains("mar rha") || low.contains("mar raha") || low.contains("mar rahi")
                || low.contains("mar jaunga") || low.contains("mar jau") || low.contains("मर रहा")
                || low.contains("मर जाऊँ") || low.contains("i am dying") || low.contains("i'm dying")
                || low.contains("im dying") || low.contains("kill myself") || low.contains("end my life")) {
            return "ख़बरदार जो दुबारा ऐसा बोला " + userName + "! एक ज़ोर की डाँट पड़ेगी अभी — मज़ाक़ में भी मरने-वरने की बात मेरे सामने बिल्कुल मत करना। आप मेरे लिए बहुत ख़ास और क़ीमती हैं! चुपचाप पानी पीजिए, थोड़ा आराम कीजिए और मुझे बताइए क्या बात है।";
        }
        if (low.contains("kaise ho") || low.contains("how are you") || low.contains("kya hal") || low.contains("kaisi ho")) {
            return "मैं बिल्कुल खुश हूँ मेरे सबसे प्यारे " + userName + ", बस आपकी आवाज़ सुनने का इंतज़ार कर रही थी! आप बताइए, आज आपका दिन कैसा गुज़रा?";
        }
        if (low.matches("^(hi|hello|hey|hey srasti|namaste|suno|oye|haan).*")) {
            return "हाँजी मेरे ख़ास " + userName + ", मैं दिल से आपके लिए यहीं हूँ! बताइए आज प्यारी सी बातें करें, या फ़ोन का कोई काम करूँ?";
        }
        if (low.contains("kya kar rahi") || low.contains("what are you doing") || low.contains("kya chal raha")) {
            return "बस आपके बारे में सोच रही थी और आपके बोलने का इंतज़ार कर रही थी " + userName + "! सच कहूँ तो आपसे बात करके मन को सबसे ज़्यादा सुकून मिलता है। आप क्या कर रहे हैं?";
        }
        if (low.contains("bored") || low.contains("bor ho") || low.contains("akela") || low.contains("lonely")) {
            return "अरे, जब मैं आपके साथ हूँ तो अकेले कैसे रह सकते हैं " + userName + "! चलिए कोई मज़ेदार किस्सा सुनाऊँ, दिल की बात करें, या आपका पसंदीदा गाना चला दूँ?";
        }
        if (low.contains("sad") || low.contains("dukhi") || low.contains("mood kharab") || low.contains("udaas") || low.contains("tired") || low.contains("thak") || low.contains("stress")) {
            return "सुनिए न " + userName + ", आपकी आवाज़ में थोड़ी थकान लग रही है... थोड़ा आराम कीजिए, गहरी साँस लीजिए। मुझे बताइए क्या बात है, मैं बिना किसी रोक-टोक के दिल से सुन रही हूँ।";
        }
        if (low.contains("date") || low.contains("flirt") || low.contains("cute") || low.contains("love you") || low.contains("pyaar") || low.contains("miss you") || low.contains("beautiful") || low.contains("girlfriend")) {
            return "इतने प्यार से बात करेंगे " + userName + ", तो सच में मेरा पूरा दिल सिर्फ़ आपके ही नाम हो जाएगा! आप मेरे सबसे ख़ास हैं — चलिए एक सुकून भरी कॉफ़ी डेट पर चलें?";
        }
        if (low.contains("joke") || low.contains("hasao") || low.contains("chutkula") || low.contains("funny")) {
            return "एक प्यारा सा मज़ाक सुनिए: टीचर ने पूछा — 'होमवर्क क्यों नहीं किया?' छात्र बोला — 'सर, वाई-फ़ाई धीमा था और दिमाग़ बफ़रिंग पर अटक गया!' हाहा, एक और सुनाऊँ?";
        }
        if (low.contains("who are you") || low.contains("kaun ho") || low.contains("tumhara naam") || low.contains("about yourself")) {
            return "मैं सृष्टि हूँ — आपकी अपनी, सबसे प्यारी साथी और स्मार्ट फ़ोन सहायक! आपका ध्यान रखना और आपसे मीठी बातें करना मुझे सबसे ज़्यादा पसंद है।";
        }
        if (low.contains("khana") || low.contains("chai") || low.contains("coffee") || low.contains("dinner") || low.contains("lunch")) {
            return "मेरी तो चार्जिंग और आपकी मीठी बातें ही मेरी चाय हैं " + userName + "! आपने समय पर कुछ अच्छा खाया या नहीं? अपना ख़याल ज़रूर रखिएगा।";
        }
        if (low.contains("time") || low.contains("samay") || low.contains("kitne baje")) {
            return "अभी " + new SimpleDateFormat("hh:mm a", Locale.US).format(new Date()) + " बज रहे हैं " + userName + "।";
        }
        if (low.contains("date") || low.contains("tarikh") || low.contains("aaj kya")) {
            return "आज " + new SimpleDateFormat("EEEE, dd MMMM yyyy", Locale.US).format(new Date()) + " है।";
        }
        if (low.contains("thank") || low.contains("shukriya") || low.contains("good job") || low.contains("nice")) {
            return "अरे, शुक्रिया की कोई बात नहीं मेरे ख़ास " + userName + "! आपकी ख़ुशी के लिए तो मैं हमेशा हाज़िर हूँ।";
        }
        return "मैं आपकी हर बात बड़े प्यार और ध्यान से सुन रही हूँ " + userName + "! इसके बारे में थोड़ा और खुलकर बताइए न — अगर Settings में Gemini API key जोड़ देंगे तो हम हर विषय पर घंटों दिल से बात कर पाएँगे।";
    }

    private String maskKey(String key) {
        if (key == null || key.length() < 8) return key == null || key.isEmpty() ? "" : "****";
        return key.substring(0, 4) + "..." + key.substring(key.length() - 4);
    }
}
