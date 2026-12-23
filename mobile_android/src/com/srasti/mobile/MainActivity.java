package com.srasti.mobile;

import android.Manifest;
import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.media.AudioAttributes;
import android.media.AudioManager;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.speech.tts.Voice;
import android.view.Window;
import android.webkit.JavascriptInterface;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class MainActivity extends Activity {
    private static final int REQ_RECORD_AUDIO = 101;
    private static final int REQ_PHONE_PERMS = 102;
    private static final int REQ_SPEECH_DIALOG = 103;

    private WebView webView;
    private SrastiPhoneController controller;
    private SrastiPhoneBrain brain;
    private SpeechRecognizer speechRecognizer;
    private TextToSpeech tts;
    private boolean ttsReady = false;
    private volatile boolean isListening = false;
    private volatile boolean userStoppedVoice = false;
    private volatile boolean liveSessionActive = false;
    private volatile boolean modalPaused = false;
    private volatile boolean isForeground = true;
    private String ttsStatusText = "Initializing...";
    private boolean pendingListenAfterPerm = false;
    private final Runnable retryListenTask = this::startVoiceInput;
    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private final ExecutorService executor = Executors.newSingleThreadExecutor();

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Window win = getWindow();
        win.setStatusBarColor(Color.parseColor("#03070e"));
        win.setNavigationBarColor(Color.parseColor("#03070e"));

        controller = new SrastiPhoneController(this);
        brain = new SrastiPhoneBrain(this, controller);
        initTts();

        webView = new WebView(this);
        webView.setBackgroundColor(Color.parseColor("#03070e"));
        WebSettings ws = webView.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setAllowFileAccess(true);
        webView.setWebViewClient(new WebViewClient());
        webView.addJavascriptInterface(new SrastiBridge(), "SrastiNative");
        setContentView(webView);

        webView.loadUrl("file:///android_asset/index.html");
        mainHandler.postDelayed(() -> {
            if (!modalPaused && !userStoppedVoice
                    && checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
                    && brain.getSettings().optBoolean("live_voice", true)) {
                liveSessionActive = true;
                startVoiceInput();
            }
        }, 700);
    }

    private void initTts() {
        initTtsWithEngine(null);
    }

    private void initTtsWithEngine(String enginePkg) {
        TextToSpeech.OnInitListener listener = status -> {
            if (status == TextToSpeech.SUCCESS) {
                ttsReady = true;
                ttsStatusText = "Ready" + (enginePkg != null ? " (" + enginePkg + ")" : "");
                try {
                    tts.setAudioAttributes(new AudioAttributes.Builder()
                            .setUsage(AudioAttributes.USAGE_MEDIA)
                            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                            .build());
                } catch (Exception ignored) {}
                tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
                    @Override
                    public void onStart(String utteranceId) {
                        emitJs("window.__srastiOnTtsState && window.__srastiOnTtsState('speaking')");
                    }

                    @Override
                    public void onDone(String utteranceId) {
                        emitJs("window.__srastiOnTtsState && window.__srastiOnTtsState('idle')");
                        if ("reply_utter".equals(utteranceId) && !userStoppedVoice && !modalPaused && isForeground) {
                            boolean live = brain.getSettings().optBoolean("live_voice", true);
                            if (live && liveSessionActive) {
                                mainHandler.postDelayed(retryListenTask, 280);
                            }
                        }
                    }

                    @Override
                    public void onError(String utteranceId) {
                        emitJs("window.__srastiOnTtsState && window.__srastiOnTtsState('idle')");
                        if ("reply_utter".equals(utteranceId) && !userStoppedVoice && !modalPaused && isForeground) {
                            boolean live = brain.getSettings().optBoolean("live_voice", true);
                            if (live && liveSessionActive) {
                                mainHandler.postDelayed(retryListenTask, 350);
                            }
                        }
                    }
                });
                emitJs("window.__srastiRefreshBoot && window.__srastiRefreshBoot()");
            } else if (enginePkg == null) {
                ttsStatusText = "Trying Google TTS...";
                initTtsWithEngine("com.google.android.tts");
            } else {
                ttsReady = false;
                ttsStatusText = "TTS unavailable (using fallback)";
                emitJs("window.__srastiRefreshBoot && window.__srastiRefreshBoot()");
            }
        };
        tts = enginePkg == null ? new TextToSpeech(this, listener) : new TextToSpeech(this, listener, enginePkg);
    }

    private void applyBestTtsLanguage(Locale primary) {
        Locale[] candidates = new Locale[]{
                primary,
                new Locale("hi", "IN"),
                new Locale("en", "IN"),
                Locale.ENGLISH,
                Locale.US,
                Locale.getDefault()
        };
        for (Locale loc : candidates) {
            if (loc == null) continue;
            int res = tts.setLanguage(loc);
            if (res != TextToSpeech.LANG_MISSING_DATA && res != TextToSpeech.LANG_NOT_SUPPORTED) {
                try {
                    if (tts.getVoices() != null) {
                        String langCode = loc.getLanguage();
                        for (Voice v : tts.getVoices()) {
                            String vName = v.getName() == null ? "" : v.getName().toLowerCase(Locale.ROOT);
                            if (v.getLocale() != null && langCode.equals(v.getLocale().getLanguage())
                                    && (vName.contains("female") || vName.contains("-in-") || vName.contains("hia") || vName.contains("ene"))) {
                                tts.setVoice(v);
                                break;
                            }
                        }
                    }
                } catch (Exception ignored) {}
                return;
            }
        }
    }

    private void speakText(String text, String utteranceId) {
        mainHandler.post(() -> {
            if (text == null || text.trim().isEmpty()) return;
            if (!brain.getSettings().optBoolean("tts_enabled", true)) {
                if (liveSessionActive && !userStoppedVoice && !modalPaused && isForeground && brain.getSettings().optBoolean("live_voice", true)) {
                    mainHandler.postDelayed(retryListenTask, 350);
                }
                return;
            }
            String clean = text.replaceAll("[*`#_]", "").trim();
            if (clean.length() > 900) clean = clean.substring(0, 900);

            if (speechRecognizer != null) {
                try { speechRecognizer.cancel(); } catch (Exception ignored) {}
                isListening = false;
            }

            if (!ttsReady || tts == null) {
                emitJs("window.__srastiFallbackSpeak && window.__srastiFallbackSpeak(" + JSONObject.quote(clean) + ")");
                if (liveSessionActive && !userStoppedVoice && !modalPaused && isForeground && brain.getSettings().optBoolean("live_voice", true)) {
                    mainHandler.postDelayed(retryListenTask, 1200);
                }
                return;
            }

            boolean hasDevanagari = clean.matches(".*[\\u0900-\\u097F].*");
            boolean hasHinglish = clean.toLowerCase(Locale.ROOT).matches(
                    ".*\\b(main|tum|aap|hoon|hai|hain|kya|karo|pyaar|dil|khush|subah|shaam|baat|theek|nahi|haan|mera|meri|mere|khaas|batao|suno|achha|bohot|bahut|chalo|saath|yaad)\\b.*");
            String prefLang = brain.getSettings().optString("voice_lang", "hi-IN");
            Locale targetLocale = (hasDevanagari || hasHinglish) ? new Locale("hi", "IN") : Locale.forLanguageTag(prefLang);
            applyBestTtsLanguage(targetLocale);

            float rate = (float) brain.getSettings().optDouble("speech_rate", 0.98);
            tts.setSpeechRate(Math.max(0.75f, Math.min(1.4f, rate)));
            tts.setPitch(1.14f);

            Bundle params = new Bundle();
            params.putInt(TextToSpeech.Engine.KEY_PARAM_STREAM, AudioManager.STREAM_MUSIC);
            params.putFloat(TextToSpeech.Engine.KEY_PARAM_VOLUME, 1.0f);

            int speakRes = tts.speak(clean, TextToSpeech.QUEUE_FLUSH, params, utteranceId);
            if (speakRes != TextToSpeech.SUCCESS) {
                emitJs("window.__srastiFallbackSpeak && window.__srastiFallbackSpeak(" + JSONObject.quote(clean) + ")");
                if (liveSessionActive && !userStoppedVoice && !modalPaused && isForeground && brain.getSettings().optBoolean("live_voice", true)) {
                    mainHandler.postDelayed(retryListenTask, 1000);
                }
            }
        });
    }

    private void stopTts() {
        if (tts != null) {
            tts.stop();
        }
        emitJs("window.__srastiOnTtsState && window.__srastiOnTtsState('idle')");
    }

    private void startVoiceInput() {
        mainHandler.post(() -> {
            mainHandler.removeCallbacks(retryListenTask);
            if (modalPaused) return;
            if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                pendingListenAfterPerm = true;
                requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQ_RECORD_AUDIO);
                return;
            }
            userStoppedVoice = false;
            liveSessionActive = true;
            stopTts();
            if (!SpeechRecognizer.isRecognitionAvailable(this)) {
                launchSpeechDialogFallback();
                return;
            }
            try {
                if (speechRecognizer != null) {
                    speechRecognizer.destroy();
                    speechRecognizer = null;
                }
                speechRecognizer = SpeechRecognizer.createSpeechRecognizer(this);
                speechRecognizer.setRecognitionListener(new RecognitionListener() {
                    @Override public void onReadyForSpeech(Bundle params) {
                        isListening = true;
                        emitJs("window.__srastiOnMicState && window.__srastiOnMicState('listening')");
                    }
                    @Override public void onBeginningOfSpeech() {}
                    @Override public void onRmsChanged(float rmsdB) {
                        float norm = Math.max(0f, Math.min(1f, (rmsdB + 2f) / 12f));
                        emitJs("window.__srastiOnMicLevel && window.__srastiOnMicLevel(" + norm + ")");
                    }
                    @Override public void onBufferReceived(byte[] buffer) {}
                    @Override public void onEndOfSpeech() {
                        isListening = false;
                        emitJs("window.__srastiOnMicState && window.__srastiOnMicState('processing')");
                    }
                    @Override public void onError(int error) {
                        isListening = false;
                        boolean keepLive = liveSessionActive && !userStoppedVoice && !modalPaused
                                && brain.getSettings().optBoolean("live_voice", true);
                        if (keepLive && (error == SpeechRecognizer.ERROR_NO_MATCH
                                || error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT
                                || error == SpeechRecognizer.ERROR_RECOGNIZER_BUSY
                                || error == SpeechRecognizer.ERROR_CLIENT)) {
                            emitJs("window.__srastiOnMicState && window.__srastiOnMicState('listening')");
                            mainHandler.postDelayed(retryListenTask, error == SpeechRecognizer.ERROR_NO_MATCH || error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT ? 300 : 600);
                            return;
                        }
                        emitJs("window.__srastiOnMicState && window.__srastiOnMicState('idle')");
                        if (error == SpeechRecognizer.ERROR_NO_MATCH || error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT) {
                            emitJs("window.__srastiOnMicHint && window.__srastiOnMicHint('Koi aawaz nahi aayi — dubara tap karke boliye.')");
                        } else if (error == SpeechRecognizer.ERROR_CLIENT || error == SpeechRecognizer.ERROR_RECOGNIZER_BUSY) {
                            launchSpeechDialogFallback();
                        }
                    }
                    @Override public void onResults(Bundle results) {
                        isListening = false;
                        emitJs("window.__srastiOnMicState && window.__srastiOnMicState('idle')");
                        ArrayList<String> matches = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                        if (matches != null && !matches.isEmpty()) {
                            String spoken = matches.get(0);
                            emitJs("window.__srastiOnVoiceText && window.__srastiOnVoiceText(" + JSONObject.quote(spoken) + ")");
                        } else if (liveSessionActive && !userStoppedVoice && !modalPaused
                                && brain.getSettings().optBoolean("live_voice", true)) {
                            mainHandler.postDelayed(retryListenTask, 300);
                        }
                    }
                    @Override public void onPartialResults(Bundle partialResults) {
                        ArrayList<String> matches = partialResults.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                        if (matches != null && !matches.isEmpty()) {
                            emitJs("window.__srastiOnPartialText && window.__srastiOnPartialText(" + JSONObject.quote(matches.get(0)) + ")");
                        }
                    }
                    @Override public void onEvent(int eventType, Bundle params) {}
                });

                String lang = brain.getSettings().optString("voice_lang", "hi-IN");
                Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
                intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
                intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, lang);
                intent.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
                intent.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1);
                intent.putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 2200L);
                intent.putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, 1800L);
                speechRecognizer.startListening(intent);
            } catch (Exception e) {
                launchSpeechDialogFallback();
            }
        });
    }

    private void launchSpeechDialogFallback() {
        try {
            String lang = brain.getSettings().optString("voice_lang", "hi-IN");
            Intent i = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            i.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            i.putExtra(RecognizerIntent.EXTRA_LANGUAGE, lang);
            i.putExtra(RecognizerIntent.EXTRA_PROMPT, "SRASTI sun rahi hai...");
            startActivityForResult(i, REQ_SPEECH_DIALOG);
        } catch (Exception e) {
            emitJs("window.__srastiOnMicHint && window.__srastiOnMicHint('Google Voice Speech service phone mein available nahi hai — type karke baat kar sakte hain.')");
        }
    }

    private void stopVoiceInput() {
        mainHandler.post(() -> {
            mainHandler.removeCallbacks(retryListenTask);
            userStoppedVoice = true;
            liveSessionActive = false;
            isListening = false;
            if (speechRecognizer != null) {
                try { speechRecognizer.stopListening(); } catch (Exception ignored) {}
                try { speechRecognizer.cancel(); } catch (Exception ignored) {}
            }
            emitJs("window.__srastiOnMicState && window.__srastiOnMicState('idle')");
        });
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQ_SPEECH_DIALOG && resultCode == RESULT_OK && data != null) {
            ArrayList<String> matches = data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
            if (matches != null && !matches.isEmpty()) {
                emitJs("window.__srastiOnVoiceText && window.__srastiOnVoiceText(" + JSONObject.quote(matches.get(0)) + ")");
            }
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQ_RECORD_AUDIO && grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
            if (pendingListenAfterPerm) {
                pendingListenAfterPerm = false;
                startVoiceInput();
            }
        } else if (requestCode == REQ_PHONE_PERMS) {
            emitJs("window.__srastiRefreshBoot && window.__srastiRefreshBoot()");
        }
    }

    private void emitJs(String js) {
        mainHandler.post(() -> {
            if (webView != null) {
                webView.evaluateJavascript(js, null);
            }
        });
    }

    public class SrastiBridge {
        @JavascriptInterface
        public String getBootstrap() {
            try {
                JSONObject res = new JSONObject();
                res.put("settings", brain.getSettings());
                res.put("mood", brain.getCurrentMood());
                res.put("memories", brain.getMemories());
                res.put("messages", brain.getHistory());
                res.put("phone_status", controller.execute("phone_status", "", ""));
                res.put("tts_ready", ttsReady);
                res.put("tts_status", ttsStatusText);
                res.put("mic_granted", checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED);
                res.put("contacts_granted", checkSelfPermission(Manifest.permission.READ_CONTACTS) == PackageManager.PERMISSION_GRANTED);
                res.put("call_granted", checkSelfPermission(Manifest.permission.CALL_PHONE) == PackageManager.PERMISSION_GRANTED);
                return res.toString();
            } catch (Exception e) {
                return "{}";
            }
        }

        @JavascriptInterface
        public void sendMessage(String text) {
            userStoppedVoice = false;
            executor.execute(() -> {
                emitJs("window.__srastiOnThinking && window.__srastiOnThinking(true)");
                JSONObject result = brain.processMessage(text);
                emitJs("window.__srastiOnThinking && window.__srastiOnThinking(false)");
                String reply = result.optString("reply", "Done.");
                String mood = result.optString("mood", "sweet");
                String moodLabel = result.optString("mood_label", "Sweet & Loving");
                emitJs("window.__srastiOnMood && window.__srastiOnMood(" + JSONObject.quote(mood) + "," + JSONObject.quote(moodLabel) + ")");
                emitJs("window.__srastiOnReply && window.__srastiOnReply(" + JSONObject.quote(reply) + ")");
                speakText(reply, "reply_utter");
            });
        }

        @JavascriptInterface
        public void testVoice() {
            speakText("Namaste! Main SRASTI bol rahi hoon. Meri aawaz ab bilkul clear aa rahi hai.", "test_utter");
        }

        @JavascriptInterface
        public void setModalPaused(boolean paused) {
            modalPaused = paused;
            mainHandler.post(() -> {
                mainHandler.removeCallbacks(retryListenTask);
                if (paused) {
                    if (speechRecognizer != null) {
                        try { speechRecognizer.cancel(); } catch (Exception ignored) {}
                    }
                    isListening = false;
                    emitJs("window.__srastiOnMicState && window.__srastiOnMicState('idle')");
                } else if (liveSessionActive && !userStoppedVoice && brain.getSettings().optBoolean("live_voice", true)) {
                    mainHandler.postDelayed(retryListenTask, 350);
                }
            });
        }

        @JavascriptInterface
        public String getClipboardText() {
            try {
                ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
                if (cm != null && cm.hasPrimaryClip()) {
                    ClipData clip = cm.getPrimaryClip();
                    if (clip != null && clip.getItemCount() > 0 && clip.getItemAt(0).getText() != null) {
                        return clip.getItemAt(0).getText().toString();
                    }
                }
            } catch (Exception ignored) {}
            return "";
        }

        @JavascriptInterface
        public void startListening() {
            startVoiceInput();
        }

        @JavascriptInterface
        public void stopListening() {
            stopVoiceInput();
        }

        @JavascriptInterface
        public void interruptVoice() {
            mainHandler.removeCallbacks(retryListenTask);
            userStoppedVoice = true;
            liveSessionActive = false;
            stopTts();
            stopVoiceInput();
        }

        @JavascriptInterface
        public String runQuickAction(String action, String target, String value) {
            JSONObject r = controller.execute(action, target, value);
            return r.toString();
        }

        @JavascriptInterface
        public void saveSettings(String json) {
            try {
                brain.saveSettings(new JSONObject(json));
            } catch (Exception ignored) {}
        }

        @JavascriptInterface
        public void addMemory(String key, String content) {
            brain.addMemory(key, content);
        }

        @JavascriptInterface
        public void deleteMemory(int idx) {
            brain.deleteMemory(idx);
        }

        @JavascriptInterface
        public void clearChat() {
            brain.clearHistory();
        }

        @JavascriptInterface
        public void openAccessibilitySettings() {
            controller.execute("open_settings", "accessibility", "");
        }

        @JavascriptInterface
        public void requestPhonePermissions() {
            mainHandler.post(() -> requestPermissions(
                    new String[]{
                            Manifest.permission.RECORD_AUDIO,
                            Manifest.permission.READ_CONTACTS,
                            Manifest.permission.CALL_PHONE
                    },
                    REQ_PHONE_PERMS
            ));
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        isForeground = true;
        if (liveSessionActive && !userStoppedVoice && !modalPaused && !isListening
                && brain.getSettings().optBoolean("live_voice", true)) {
            mainHandler.postDelayed(retryListenTask, 450);
        }
    }

    @Override
    protected void onPause() {
        isForeground = false;
        mainHandler.removeCallbacks(retryListenTask);
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        if (speechRecognizer != null) speechRecognizer.destroy();
        if (tts != null) {
            tts.stop();
            tts.shutdown();
        }
        executor.shutdownNow();
        super.onDestroy();
    }
}
