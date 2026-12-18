package com.srasti.mobile;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.os.Bundle;
import android.text.InputType;
import android.text.TextUtils;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.Window;
import android.webkit.CookieManager;
import android.webkit.PermissionRequest;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

public class MainActivity extends Activity {
    private static final String PREFS_NAME = "srasti_mobile_prefs";
    private static final String KEY_URL = "server_url";

    private WebView webView;
    private LinearLayout errorOverlay;
    private TextView errorSubText;
    private TextView hostBadge;
    private String currentUrl;
    private boolean pageFailed = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        Window win = getWindow();
        win.setStatusBarColor(Color.parseColor("#03070e"));
        win.setNavigationBarColor(Color.parseColor("#03070e"));

        SharedPreferences prefs = getSharedPreferences(PREFS_NAME, MODE_PRIVATE);
        currentUrl = normalizeUrl(prefs.getString(KEY_URL, BuildConfig.DEFAULT_SERVER_URL));

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.parseColor("#03070e"));

        // Slim top connection bar
        LinearLayout topBar = new LinearLayout(this);
        topBar.setOrientation(LinearLayout.HORIZONTAL);
        topBar.setGravity(Gravity.CENTER_VERTICAL);
        topBar.setBackgroundColor(Color.parseColor("#071120"));
        int padH = dp(12);
        int padV = dp(6);
        topBar.setPadding(padH, padV, padH, padV);

        TextView brand = new TextView(this);
        brand.setText("SRASTI");
        brand.setTextColor(Color.parseColor("#00e5ff"));
        brand.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        brand.setTypeface(Typeface.DEFAULT_BOLD);
        topBar.addView(brand);

        hostBadge = new TextView(this);
        hostBadge.setText("  " + currentUrl);
        hostBadge.setTextColor(Color.parseColor("#7ba4c4"));
        hostBadge.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        hostBadge.setSingleLine(true);
        hostBadge.setEllipsize(TextUtils.TruncateAt.END);
        LinearLayout.LayoutParams hostLp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        topBar.addView(hostBadge, hostLp);

        Button changeBtn = makeSmallButton("Server IP");
        changeBtn.setOnClickListener(v -> promptServerUrl());
        topBar.addView(changeBtn);

        View spacer = new View(this);
        topBar.addView(spacer, new LinearLayout.LayoutParams(dp(6), dp(1)));

        Button reloadBtn = makeSmallButton("Reload");
        reloadBtn.setOnClickListener(v -> loadCurrentUrl());
        topBar.addView(reloadBtn);

        root.addView(topBar, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));

        // Main stage: WebView + clean offline fallback
        FrameLayout stage = new FrameLayout(this);
        stage.setBackgroundColor(Color.parseColor("#03070e"));

        webView = new WebView(this);
        webView.setBackgroundColor(Color.parseColor("#03070e"));
        WebSettings ws = webView.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setDatabaseEnabled(true);
        ws.setMediaPlaybackRequiresUserGesture(false);
        ws.setUseWideViewPort(true);
        ws.setLoadWithOverviewMode(true);
        ws.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);

        CookieManager cm = CookieManager.getInstance();
        cm.setAcceptCookie(true);
        cm.setAcceptThirdPartyCookies(webView, true);

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onPermissionRequest(PermissionRequest request) {
                runOnUiThread(() -> request.grant(request.getResources()));
            }
        });

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                CookieManager.getInstance().flush();
                if (!pageFailed) {
                    errorOverlay.setVisibility(View.GONE);
                    webView.setVisibility(View.VISIBLE);
                }
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request != null && request.isForMainFrame()) {
                    showOfflineState(String.valueOf(error.getDescription()));
                }
            }
        });

        stage.addView(webView, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        errorOverlay = buildOfflineOverlay();
        errorOverlay.setVisibility(View.GONE);
        stage.addView(errorOverlay, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        root.addView(stage, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f));

        setContentView(root);
        loadCurrentUrl();
    }

    private LinearLayout buildOfflineOverlay() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        box.setBackgroundColor(Color.parseColor("#03070e"));
        int pad = dp(24);
        box.setPadding(pad, pad, pad, pad);

        TextView title = new TextView(this);
        title.setText("Cannot Reach SRASTI on Laptop");
        title.setTextColor(Color.parseColor("#00e5ff"));
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 18);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setGravity(Gravity.CENTER);
        box.addView(title);

        errorSubText = new TextView(this);
        errorSubText.setTextColor(Color.parseColor("#b9d6ec"));
        errorSubText.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        errorSubText.setGravity(Gravity.CENTER);
        errorSubText.setPadding(0, dp(12), 0, dp(18));
        box.addView(errorSubText);

        LinearLayout btnRow = new LinearLayout(this);
        btnRow.setOrientation(LinearLayout.HORIZONTAL);
        btnRow.setGravity(Gravity.CENTER);

        Button retryBtn = makeActionButton("Retry Connection", "#00e5ff", "#03101d");
        retryBtn.setOnClickListener(v -> loadCurrentUrl());
        btnRow.addView(retryBtn);

        View gap = new View(this);
        btnRow.addView(gap, new LinearLayout.LayoutParams(dp(12), dp(1)));

        Button ipBtn = makeActionButton("Change Laptop IP", "#0c2238", "#e6f4ff");
        ipBtn.setOnClickListener(v -> promptServerUrl());
        btnRow.addView(ipBtn);

        box.addView(btnRow);
        return box;
    }

    private void showOfflineState(String reason) {
        pageFailed = true;
        webView.setVisibility(View.INVISIBLE);
        errorOverlay.setVisibility(View.VISIBLE);
        errorSubText.setText(
                "Tried: " + currentUrl +
                "\n\n1. Make sure SRASTI is running on your Windows laptop." +
                "\n2. Connect phone and laptop to the same Wi-Fi." +
                "\n3. Tap 'Change Laptop IP' if your laptop's IP changed." +
                "\n4. Allow port 8795 in Windows Firewall if blocked." +
                "\n\n(" + reason + ")"
        );
    }

    private void loadCurrentUrl() {
        pageFailed = false;
        hostBadge.setText("  " + currentUrl);
        errorOverlay.setVisibility(View.GONE);
        webView.setVisibility(View.VISIBLE);
        webView.loadUrl(currentUrl);
    }

    private void promptServerUrl() {
        EditText input = new EditText(this);
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        input.setText(currentUrl);
        input.setSelection(currentUrl.length());

        new AlertDialog.Builder(this)
                .setTitle("SRASTI Laptop Wi-Fi URL")
                .setMessage("Enter the Wi-Fi URL shown in 'Phone App' on your laptop (e.g. http://10.138.166.181:8795)")
                .setView(input)
                .setPositiveButton("Connect", (d, which) -> {
                    currentUrl = normalizeUrl(input.getText().toString());
                    getSharedPreferences(PREFS_NAME, MODE_PRIVATE)
                            .edit()
                            .putString(KEY_URL, currentUrl)
                            .apply();
                    loadCurrentUrl();
                })
                .setNegativeButton("Cancel", null)
                .show();
    }

    private String normalizeUrl(String raw) {
        String s = raw == null ? "" : raw.trim();
        if (s.isEmpty()) s = BuildConfig.DEFAULT_SERVER_URL;
        if (!s.startsWith("http://") && !s.startsWith("https://")) {
            s = "http://" + s;
        }
        while (s.endsWith("/")) {
            s = s.substring(0, s.length() - 1);
        }
        return s;
    }

    private Button makeSmallButton(String label) {
        Button b = new Button(this);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextColor(Color.parseColor("#00e5ff"));
        b.setBackgroundColor(Color.parseColor("#0c2238"));
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        b.setPadding(dp(10), dp(4), dp(10), dp(4));
        b.setMinHeight(0);
        b.setMinimumHeight(0);
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        return b;
    }

    private Button makeActionButton(String label, String bgHex, String fgHex) {
        Button b = new Button(this);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextColor(Color.parseColor(fgHex));
        b.setBackgroundColor(Color.parseColor(bgHex));
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setPadding(dp(16), dp(10), dp(16), dp(10));
        return b;
    }

    private int dp(int v) {
        return Math.round(TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics()));
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) {
            webView.goBack();
        } else {
            super.onBackPressed();
        }
    }
}
