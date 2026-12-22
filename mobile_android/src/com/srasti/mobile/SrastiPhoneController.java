package com.srasti.mobile;

import android.Manifest;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.database.Cursor;
import android.hardware.camera2.CameraCharacteristics;
import android.hardware.camera2.CameraManager;
import android.media.AudioManager;
import android.net.Uri;
import android.os.BatteryManager;
import android.os.Build;
import android.os.SystemClock;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.provider.AlarmClock;
import android.provider.ContactsContract;
import android.provider.Settings;
import android.view.KeyEvent;

import org.json.JSONObject;

import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

public class SrastiPhoneController {
    private final Context context;
    private boolean torchOn = false;

    private static final Map<String, String[]> APP_ALIASES = new HashMap<>();
    static {
        APP_ALIASES.put("whatsapp", new String[]{"com.whatsapp", "com.whatsapp.w4b"});
        APP_ALIASES.put("instagram", new String[]{"com.instagram.android"});
        APP_ALIASES.put("insta", new String[]{"com.instagram.android"});
        APP_ALIASES.put("youtube", new String[]{"com.google.android.youtube"});
        APP_ALIASES.put("chrome", new String[]{"com.android.chrome"});
        APP_ALIASES.put("gmail", new String[]{"com.google.android.gm"});
        APP_ALIASES.put("telegram", new String[]{"org.telegram.messenger"});
        APP_ALIASES.put("spotify", new String[]{"com.spotify.music"});
        APP_ALIASES.put("maps", new String[]{"com.google.android.apps.maps"});
        APP_ALIASES.put("google maps", new String[]{"com.google.android.apps.maps"});
        APP_ALIASES.put("play store", new String[]{"com.android.vending"});
        APP_ALIASES.put("camera", new String[]{"com.android.camera", "com.google.android.GoogleCamera", "com.sec.android.app.camera"});
        APP_ALIASES.put("settings", new String[]{"com.android.settings"});
        APP_ALIASES.put("calculator", new String[]{"com.google.android.calculator", "com.android.calculator2", "com.sec.android.app.popupcalculator"});
        APP_ALIASES.put("clock", new String[]{"com.google.android.deskclock", "com.android.deskclock", "com.sec.android.app.clockpackage"});
        APP_ALIASES.put("alarm", new String[]{"com.google.android.deskclock", "com.android.deskclock", "com.sec.android.app.clockpackage"});
        APP_ALIASES.put("photos", new String[]{"com.google.android.apps.photos"});
        APP_ALIASES.put("gallery", new String[]{"com.google.android.apps.photos", "com.sec.android.gallery3d"});
        APP_ALIASES.put("phone", new String[]{"com.google.android.dialer", "com.android.dialer", "com.samsung.android.dialer"});
        APP_ALIASES.put("dialer", new String[]{"com.google.android.dialer", "com.android.dialer", "com.samsung.android.dialer"});
        APP_ALIASES.put("messages", new String[]{"com.google.android.apps.messaging", "com.android.mms"});
    }

    public SrastiPhoneController(Context context) {
        this.context = context.getApplicationContext();
    }

    public JSONObject execute(String action, String target, String value) {
        JSONObject res = new JSONObject();
        try {
            String act = action == null ? "" : action.trim().toLowerCase(Locale.ROOT);
            switch (act) {
                case "open_app":
                    return openApp(target);
                case "play_youtube":
                    return playYoutube(target);
                case "open_url":
                case "search_web":
                    return openWeb(target);
                case "call":
                case "dial":
                    return callPerson(target);
                case "whatsapp_message":
                    return sendWhatsApp(target, value);
                case "flashlight":
                case "torch":
                    boolean on = !"off".equalsIgnoreCase(value) && !"false".equalsIgnoreCase(value) && !"0".equals(value);
                    return setFlashlight(on);
                case "volume":
                    return controlVolume(target, value);
                case "media":
                    return controlMedia(target);
                case "set_alarm":
                    return setAlarm(target, value);
                case "set_timer":
                    return setTimer(target, value);
                case "open_settings":
                    return openSettingsPanel(target);
                case "phone_status":
                case "battery":
                    return getPhoneStatus();
                case "vibrate":
                    vibrateShort();
                    res.put("ok", true);
                    res.put("note", "Phone vibrated.");
                    return res;
                case "home":
                case "back":
                case "recents":
                case "notifications":
                case "quick_settings":
                case "lock_screen":
                case "screenshot":
                    return runGlobalAccessibility(act);
                case "scroll":
                    return runScroll(target);
                case "click_text":
                    return runClickText(target);
                case "read_screen":
                    return runReadScreen();
                default:
                    res.put("ok", false);
                    res.put("error", "Unknown phone action: " + act);
                    return res;
            }
        } catch (Exception e) {
            try {
                res.put("ok", false);
                res.put("error", e.getMessage() != null ? e.getMessage() : e.toString());
            } catch (Exception ignored) {}
            return res;
        }
    }

    public JSONObject openApp(String appQuery) throws Exception {
        JSONObject res = new JSONObject();
        String q = appQuery == null ? "" : appQuery.trim().toLowerCase(Locale.ROOT);
        if (q.isEmpty()) {
            res.put("ok", false);
            res.put("error", "App name missing.");
            return res;
        }
        PackageManager pm = context.getPackageManager();
        String[] knownPkgs = APP_ALIASES.get(q);
        if (knownPkgs != null) {
            for (String pkg : knownPkgs) {
                Intent launch = pm.getLaunchIntentForPackage(pkg);
                if (launch != null) {
                    launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    context.startActivity(launch);
                    res.put("ok", true);
                    res.put("note", appQuery + " khol diya hai.");
                    return res;
                }
            }
        }

        Intent mainIntent = new Intent(Intent.ACTION_MAIN, null);
        mainIntent.addCategory(Intent.CATEGORY_LAUNCHER);
        List<ResolveInfo> apps = pm.queryIntentActivities(mainIntent, 0);
        String bestPkg = null;
        String bestLabel = null;
        for (ResolveInfo ri : apps) {
            String label = ri.loadLabel(pm).toString().trim();
            String lowLabel = label.toLowerCase(Locale.ROOT);
            if (lowLabel.equals(q)) {
                bestPkg = ri.activityInfo.packageName;
                bestLabel = label;
                break;
            }
            if (bestPkg == null && (lowLabel.contains(q) || q.contains(lowLabel))) {
                bestPkg = ri.activityInfo.packageName;
                bestLabel = label;
            }
        }
        if (bestPkg != null) {
            Intent launch = pm.getLaunchIntentForPackage(bestPkg);
            if (launch != null) {
                launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                context.startActivity(launch);
                res.put("ok", true);
                res.put("note", bestLabel + " khol diya hai.");
                return res;
            }
        }
        res.put("ok", false);
        res.put("error", "Phone par '" + appQuery + "' app nahi mila.");
        return res;
    }

    public JSONObject playYoutube(String query) throws Exception {
        JSONObject res = new JSONObject();
        String q = query == null ? "" : query.trim();
        String encoded = URLEncoder.encode(q, StandardCharsets.UTF_8.name());
        Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse("https://www.youtube.com/results?search_query=" + encoded));
        intent.setPackage("com.google.android.youtube");
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        if (intent.resolveActivity(context.getPackageManager()) == null) {
            intent.setPackage(null);
        }
        context.startActivity(intent);
        res.put("ok", true);
        res.put("note", "YouTube par '" + q + "' khol diya hai.");
        return res;
    }

    public JSONObject openWeb(String target) throws Exception {
        JSONObject res = new JSONObject();
        String raw = target == null ? "" : target.trim();
        String url;
        if (raw.startsWith("http://") || raw.startsWith("https://")) {
            url = raw;
        } else if (raw.contains(".") && !raw.contains(" ")) {
            url = "https://" + raw;
        } else {
            url = "https://www.google.com/search?q=" + URLEncoder.encode(raw, StandardCharsets.UTF_8.name());
        }
        Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        context.startActivity(intent);
        res.put("ok", true);
        res.put("note", "Browser mein khol diya hai: " + raw);
        return res;
    }

    public JSONObject callPerson(String target) throws Exception {
        JSONObject res = new JSONObject();
        String raw = target == null ? "" : target.trim();
        String digits = raw.replaceAll("[^0-9+]", "");
        String number = digits.length() >= 3 ? digits : lookupContactPhone(raw);
        if (number == null || number.isEmpty()) {
            Intent dial = new Intent(Intent.ACTION_DIAL);
            dial.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            context.startActivity(dial);
            res.put("ok", true);
            res.put("note", "'" + raw + "' ka number contacts mein nahi mila (ya permission chahiye), dialer khol diya hai.");
            return res;
        }
        boolean canDirectCall = context.checkSelfPermission(Manifest.permission.CALL_PHONE) == PackageManager.PERMISSION_GRANTED;
        Intent intent = new Intent(canDirectCall ? Intent.ACTION_CALL : Intent.ACTION_DIAL, Uri.parse("tel:" + number));
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        context.startActivity(intent);
        res.put("ok", true);
        res.put("note", (canDirectCall ? "Calling " : "Dialer opened for ") + raw + " (" + number + ").");
        return res;
    }

    public JSONObject sendWhatsApp(String recipient, String message) throws Exception {
        JSONObject res = new JSONObject();
        String rec = recipient == null ? "" : recipient.trim();
        String msg = message == null ? "" : message.trim();
        String number = rec.replaceAll("[^0-9+]", "");
        if (number.length() < 6 && !rec.isEmpty()) {
            String found = lookupContactPhone(rec);
            if (found != null) number = found;
        }
        if (number != null && number.replaceAll("[^0-9]", "").length() >= 7) {
            String cleanDigits = number.replaceAll("[^0-9]", "");
            if (cleanDigits.length() == 10) {
                cleanDigits = "91" + cleanDigits;
            }
            String url = "https://api.whatsapp.com/send?phone=" + cleanDigits
                    + (msg.isEmpty() ? "" : "&text=" + URLEncoder.encode(msg, StandardCharsets.UTF_8.name()));
            Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            i.setPackage("com.whatsapp");
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            if (i.resolveActivity(context.getPackageManager()) == null) i.setPackage(null);
            context.startActivity(i);
            res.put("ok", true);
            res.put("note", rec + " ki WhatsApp chat khol di hai" + (msg.isEmpty() ? "." : " aur message likh diya hai."));
            return res;
        }

        Intent send = new Intent(Intent.ACTION_SEND);
        send.setType("text/plain");
        send.putExtra(Intent.EXTRA_TEXT, msg.isEmpty() ? ("Hi " + rec) : msg);
        send.setPackage("com.whatsapp");
        send.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        if (send.resolveActivity(context.getPackageManager()) != null) {
            context.startActivity(send);
            res.put("ok", true);
            res.put("note", "WhatsApp open kar diya hai, contact select karke send tap kar dijiye.");
            return res;
        }
        res.put("ok", false);
        res.put("error", "WhatsApp phone par installed nahi mila.");
        return res;
    }

    private String lookupContactPhone(String nameQuery) {
        if (nameQuery == null || nameQuery.trim().isEmpty()) return null;
        if (context.checkSelfPermission(Manifest.permission.READ_CONTACTS) != PackageManager.PERMISSION_GRANTED) {
            return null;
        }
        String needle = nameQuery.trim().toLowerCase(Locale.ROOT);
        try (Cursor c = context.getContentResolver().query(
                ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
                new String[]{
                        ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,
                        ContactsContract.CommonDataKinds.Phone.NUMBER
                },
                null,
                null,
                null
        )) {
            if (c == null) return null;
            String partialMatch = null;
            while (c.moveToNext()) {
                String name = c.getString(0);
                String num = c.getString(1);
                if (name == null || num == null) continue;
                String low = name.trim().toLowerCase(Locale.ROOT);
                if (low.equals(needle)) {
                    return num.replaceAll("\\s+", "");
                }
                if (partialMatch == null && (low.contains(needle) || needle.contains(low))) {
                    partialMatch = num.replaceAll("\\s+", "");
                }
            }
            return partialMatch;
        } catch (Exception ignored) {
            return null;
        }
    }

    public JSONObject setFlashlight(boolean on) throws Exception {
        JSONObject res = new JSONObject();
        CameraManager cm = (CameraManager) context.getSystemService(Context.CAMERA_SERVICE);
        if (cm == null) {
            res.put("ok", false);
            res.put("error", "Camera service unavailable.");
            return res;
        }
        for (String id : cm.getCameraIdList()) {
            CameraCharacteristics cc = cm.getCameraCharacteristics(id);
            Boolean hasFlash = cc.get(CameraCharacteristics.FLASH_INFO_AVAILABLE);
            Integer lensFacing = cc.get(CameraCharacteristics.LENS_FACING);
            if (Boolean.TRUE.equals(hasFlash) && (lensFacing == null || lensFacing == CameraCharacteristics.LENS_FACING_BACK)) {
                cm.setTorchMode(id, on);
                torchOn = on;
                res.put("ok", true);
                res.put("note", on ? "Phone flashlight ON kar di hai." : "Phone flashlight OFF kar di hai.");
                return res;
            }
        }
        res.put("ok", false);
        res.put("error", "Flashlight hardware nahi mili.");
        return res;
    }

    public JSONObject controlVolume(String mode, String value) throws Exception {
        JSONObject res = new JSONObject();
        AudioManager am = (AudioManager) context.getSystemService(Context.AUDIO_SERVICE);
        if (am == null) {
            res.put("ok", false);
            res.put("error", "AudioManager unavailable.");
            return res;
        }
        String m = (mode == null ? "" : mode.trim().toLowerCase(Locale.ROOT));
        String v = (value == null ? "" : value.trim().toLowerCase(Locale.ROOT));
        if ("mute".equals(m) || "mute".equals(v)) {
            am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_MUTE, AudioManager.FLAG_SHOW_UI);
            res.put("ok", true);
            res.put("note", "Phone volume mute kar diya hai.");
            return res;
        }
        if ("unmute".equals(m) || "unmute".equals(v)) {
            am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_UNMUTE, AudioManager.FLAG_SHOW_UI);
            res.put("ok", true);
            res.put("note", "Phone volume unmute kar diya hai.");
            return res;
        }
        if ("up".equals(m) || "up".equals(v)) {
            am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_RAISE, AudioManager.FLAG_SHOW_UI);
            am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_RAISE, 0);
            res.put("ok", true);
            res.put("note", "Phone volume badha diya hai.");
            return res;
        }
        if ("down".equals(m) || "down".equals(v)) {
            am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_LOWER, AudioManager.FLAG_SHOW_UI);
            am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_LOWER, 0);
            res.put("ok", true);
            res.put("note", "Phone volume kam kar diya hai.");
            return res;
        }
        try {
            int pct = Math.max(0, Math.min(100, Integer.parseInt(v.replaceAll("[^0-9]", ""))));
            int max = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC);
            int targetIdx = Math.round((pct / 100.0f) * max);
            am.setStreamVolume(AudioManager.STREAM_MUSIC, targetIdx, AudioManager.FLAG_SHOW_UI);
            res.put("ok", true);
            res.put("note", "Phone media volume " + pct + "% set kar diya hai.");
            return res;
        } catch (Exception e) {
            res.put("ok", false);
            res.put("error", "Invalid volume value.");
            return res;
        }
    }

    public JSONObject controlMedia(String action) throws Exception {
        JSONObject res = new JSONObject();
        AudioManager am = (AudioManager) context.getSystemService(Context.AUDIO_SERVICE);
        if (am == null) {
            res.put("ok", false);
            res.put("error", "AudioManager unavailable.");
            return res;
        }
        String act = action == null ? "play_pause" : action.trim().toLowerCase(Locale.ROOT);
        int keyCode = KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE;
        if ("next".equals(act)) keyCode = KeyEvent.KEYCODE_MEDIA_NEXT;
        else if ("previous".equals(act) || "prev".equals(act)) keyCode = KeyEvent.KEYCODE_MEDIA_PREVIOUS;
        else if ("stop".equals(act) || "pause".equals(act)) keyCode = KeyEvent.KEYCODE_MEDIA_PAUSE;
        else if ("play".equals(act)) keyCode = KeyEvent.KEYCODE_MEDIA_PLAY;

        long now = SystemClock.uptimeMillis();
        am.dispatchMediaKeyEvent(new KeyEvent(now, now, KeyEvent.ACTION_DOWN, keyCode, 0));
        am.dispatchMediaKeyEvent(new KeyEvent(now, now, KeyEvent.ACTION_UP, keyCode, 0));
        res.put("ok", true);
        res.put("note", "Media " + act + " command bhej di hai.");
        return res;
    }

    public JSONObject setAlarm(String timeStr, String label) throws Exception {
        JSONObject res = new JSONObject();
        String[] parts = (timeStr == null ? "" : timeStr).split(":");
        int hour = 7;
        int min = 0;
        if (parts.length >= 2) {
            hour = Math.max(0, Math.min(23, Integer.parseInt(parts[0].replaceAll("[^0-9]", ""))));
            min = Math.max(0, Math.min(59, Integer.parseInt(parts[1].replaceAll("[^0-9]", ""))));
        } else if (!timeStr.replaceAll("[^0-9]", "").isEmpty()) {
            hour = Math.max(0, Math.min(23, Integer.parseInt(timeStr.replaceAll("[^0-9]", ""))));
        }
        Intent i = new Intent(AlarmClock.ACTION_SET_ALARM)
                .putExtra(AlarmClock.EXTRA_HOUR, hour)
                .putExtra(AlarmClock.EXTRA_MINUTES, min)
                .putExtra(AlarmClock.EXTRA_MESSAGE, (label == null || label.isEmpty()) ? "SRASTI Alarm" : label)
                .putExtra(AlarmClock.EXTRA_SKIP_UI, true)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        try {
            context.startActivity(i);
        } catch (Exception e) {
            Intent fallback = new Intent(AlarmClock.ACTION_SET_ALARM)
                    .putExtra(AlarmClock.EXTRA_HOUR, hour)
                    .putExtra(AlarmClock.EXTRA_MINUTES, min)
                    .putExtra(AlarmClock.EXTRA_MESSAGE, (label == null || label.isEmpty()) ? "SRASTI Alarm" : label)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            context.startActivity(fallback);
        }
        res.put("ok", true);
        res.put("note", String.format(Locale.US, "Theek hai, maine %02d:%02d ka alarm laga diya hai!", hour, min));
        return res;
    }

    public JSONObject setTimer(String secondsStr, String label) throws Exception {
        JSONObject res = new JSONObject();
        int sec = Math.max(1, Integer.parseInt(secondsStr.replaceAll("[^0-9]", "")));
        Intent i = new Intent(AlarmClock.ACTION_SET_TIMER)
                .putExtra(AlarmClock.EXTRA_LENGTH, sec)
                .putExtra(AlarmClock.EXTRA_MESSAGE, (label == null || label.isEmpty()) ? "SRASTI Timer" : label)
                .putExtra(AlarmClock.EXTRA_SKIP_UI, true)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        context.startActivity(i);
        res.put("ok", true);
        res.put("note", sec + " seconds ka timer start kar diya hai.");
        return res;
    }

    public JSONObject openSettingsPanel(String panel) throws Exception {
        JSONObject res = new JSONObject();
        String p = panel == null ? "main" : panel.trim().toLowerCase(Locale.ROOT);
        String action = Settings.ACTION_SETTINGS;
        if (p.contains("wifi")) action = Settings.ACTION_WIFI_SETTINGS;
        else if (p.contains("bluetooth")) action = Settings.ACTION_BLUETOOTH_SETTINGS;
        else if (p.contains("display") || p.contains("bright")) action = Settings.ACTION_DISPLAY_SETTINGS;
        else if (p.contains("sound") || p.contains("volume")) action = Settings.ACTION_SOUND_SETTINGS;
        else if (p.contains("access")) action = Settings.ACTION_ACCESSIBILITY_SETTINGS;
        else if (p.contains("battery")) action = Intent.ACTION_POWER_USAGE_SUMMARY;
        Intent i = new Intent(action).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        context.startActivity(i);
        res.put("ok", true);
        res.put("note", "Phone " + p + " settings khol di hain.");
        return res;
    }

    public JSONObject getPhoneStatus() throws Exception {
        JSONObject res = new JSONObject();
        IntentFilter ifilter = new IntentFilter(Intent.ACTION_BATTERY_CHANGED);
        Intent bat = context.registerReceiver(null, ifilter);
        int level = -1;
        boolean charging = false;
        if (bat != null) {
            int raw = bat.getIntExtra(BatteryManager.EXTRA_LEVEL, -1);
            int scale = bat.getIntExtra(BatteryManager.EXTRA_SCALE, 100);
            if (raw >= 0 && scale > 0) level = Math.round((raw * 100.0f) / scale);
            int status = bat.getIntExtra(BatteryManager.EXTRA_STATUS, -1);
            charging = status == BatteryManager.BATTERY_STATUS_CHARGING || status == BatteryManager.BATTERY_STATUS_FULL;
        }
        AudioManager am = (AudioManager) context.getSystemService(Context.AUDIO_SERVICE);
        int volPct = 0;
        if (am != null) {
            int cur = am.getStreamVolume(AudioManager.STREAM_MUSIC);
            int max = Math.max(1, am.getStreamMaxVolume(AudioManager.STREAM_MUSIC));
            volPct = Math.round((cur * 100.0f) / max);
        }
        boolean accEnabled = SrastiAccessibilityService.getInstance() != null;
        res.put("ok", true);
        res.put("battery_percent", level);
        res.put("charging", charging);
        res.put("volume_percent", volPct);
        res.put("torch_on", torchOn);
        res.put("accessibility_enabled", accEnabled);
        res.put("model", Build.MANUFACTURER + " " + Build.MODEL);
        res.put("note", "Phone battery " + level + "%" + (charging ? " (charging)" : "") + ", volume " + volPct + "%, screen control " + (accEnabled ? "ON" : "OFF") + ".");
        return res;
    }

    private void vibrateShort() {
        Vibrator v = (Vibrator) context.getSystemService(Context.VIBRATOR_SERVICE);
        if (v == null) return;
        if (Build.VERSION.SDK_INT >= 26) {
            v.vibrate(VibrationEffect.createOneShot(140, VibrationEffect.DEFAULT_AMPLITUDE));
        } else {
            v.vibrate(140);
        }
    }

    private JSONObject runGlobalAccessibility(String action) throws Exception {
        JSONObject res = new JSONObject();
        SrastiAccessibilityService svc = SrastiAccessibilityService.getInstance();
        if (svc == null) {
            openSettingsPanel("accessibility");
            res.put("ok", false);
            res.put("needs_accessibility", true);
            res.put("error", "Phone screen control ke liye Accessibility Settings khol di hain — 'SRASTI Phone Control' ON kar dijiye.");
            return res;
        }
        boolean ok = svc.performNamedGlobal(action);
        res.put("ok", ok);
        res.put("note", ok ? ("Phone " + action + " action done.") : ("Action unsupported on this Android version."));
        return res;
    }

    private JSONObject runScroll(String dir) throws Exception {
        JSONObject res = new JSONObject();
        SrastiAccessibilityService svc = SrastiAccessibilityService.getInstance();
        if (svc == null) {
            openSettingsPanel("accessibility");
            res.put("ok", false);
            res.put("needs_accessibility", true);
            res.put("error", "Scroll karne ke liye Accessibility Settings mein 'SRASTI Phone Control' ON kar dijiye.");
            return res;
        }
        boolean ok = svc.scrollScreen(dir);
        res.put("ok", ok);
        res.put("note", ok ? ("Screen " + dir + " scroll kar di hai.") : "Scroll failed.");
        return res;
    }

    private JSONObject runClickText(String text) throws Exception {
        JSONObject res = new JSONObject();
        SrastiAccessibilityService svc = SrastiAccessibilityService.getInstance();
        if (svc == null) {
            openSettingsPanel("accessibility");
            res.put("ok", false);
            res.put("needs_accessibility", true);
            res.put("error", "Screen tap ke liye Accessibility Settings mein 'SRASTI Phone Control' ON kar dijiye.");
            return res;
        }
        boolean ok = svc.clickByText(text);
        res.put("ok", ok);
        res.put("note", ok ? ("'" + text + "' par tap kar diya hai.") : ("Screen par '" + text + "' nahi mila."));
        return res;
    }

    private JSONObject runReadScreen() throws Exception {
        JSONObject res = new JSONObject();
        SrastiAccessibilityService svc = SrastiAccessibilityService.getInstance();
        if (svc == null) {
            openSettingsPanel("accessibility");
            res.put("ok", false);
            res.put("needs_accessibility", true);
            res.put("error", "Screen padhne ke liye Accessibility Settings mein 'SRASTI Phone Control' ON kar dijiye.");
            return res;
        }
        String text = svc.readVisibleScreenText();
        res.put("ok", true);
        res.put("screen_text", text);
        res.put("note", text.isEmpty() ? "Screen par koi readable text nahi mila." : text);
        return res;
    }
}
