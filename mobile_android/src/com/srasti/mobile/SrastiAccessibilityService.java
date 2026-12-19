package com.srasti.mobile;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.content.Intent;
import android.graphics.Path;
import android.os.Build;
import android.util.DisplayMetrics;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;

import java.util.ArrayList;
import java.util.List;

public class SrastiAccessibilityService extends AccessibilityService {
    private static volatile SrastiAccessibilityService instance;

    public static SrastiAccessibilityService getInstance() {
        return instance;
    }

    @Override
    protected void onServiceConnected() {
        super.onServiceConnected();
        instance = this;
    }

    @Override
    public boolean onUnbind(Intent intent) {
        if (instance == this) {
            instance = null;
        }
        return super.onUnbind(intent);
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) {
        // Commands are triggered on demand by SRASTI.
    }

    @Override
    public void onInterrupt() {
        // Nothing ongoing to interrupt.
    }

    public boolean performNamedGlobal(String name) {
        String key = name == null ? "" : name.trim().toLowerCase();
        if ("home".equals(key)) return performGlobalAction(GLOBAL_ACTION_HOME);
        if ("back".equals(key)) return performGlobalAction(GLOBAL_ACTION_BACK);
        if ("recents".equals(key) || "recent".equals(key)) return performGlobalAction(GLOBAL_ACTION_RECENTS);
        if ("notifications".equals(key) || "notification".equals(key)) return performGlobalAction(GLOBAL_ACTION_NOTIFICATIONS);
        if ("quick_settings".equals(key)) return performGlobalAction(GLOBAL_ACTION_QUICK_SETTINGS);
        if ("lock_screen".equals(key) || "lock".equals(key)) {
            if (Build.VERSION.SDK_INT >= 28) {
                return performGlobalAction(GLOBAL_ACTION_LOCK_SCREEN);
            }
            return false;
        }
        if ("screenshot".equals(key)) {
            if (Build.VERSION.SDK_INT >= 28) {
                return performGlobalAction(GLOBAL_ACTION_TAKE_SCREENSHOT);
            }
            return false;
        }
        return false;
    }

    public boolean scrollScreen(String direction) {
        DisplayMetrics dm = getResources().getDisplayMetrics();
        float x = dm.widthPixels * 0.5f;
        float topY = dm.heightPixels * 0.28f;
        float botY = dm.heightPixels * 0.72f;
        Path path = new Path();
        if ("up".equalsIgnoreCase(direction)) {
            path.moveTo(x, topY);
            path.lineTo(x, botY);
        } else {
            path.moveTo(x, botY);
            path.lineTo(x, topY);
        }
        GestureDescription.Builder builder = new GestureDescription.Builder();
        builder.addStroke(new GestureDescription.StrokeDescription(path, 0, 320));
        return dispatchGesture(builder.build(), null, null);
    }

    public boolean clickByText(String query) {
        if (query == null || query.trim().isEmpty()) return false;
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) return false;
        String needle = query.trim().toLowerCase();
        try {
            List<AccessibilityNodeInfo> nodes = root.findAccessibilityNodeInfosByText(query.trim());
            if (nodes != null) {
                for (AccessibilityNodeInfo node : nodes) {
                    if (tryClickSelfOrParent(node)) return true;
                }
            }
            return searchAndClickRecursive(root, needle);
        } finally {
            root.recycle();
        }
    }

    private boolean searchAndClickRecursive(AccessibilityNodeInfo node, String needle) {
        if (node == null) return false;
        CharSequence txt = node.getText();
        CharSequence desc = node.getContentDescription();
        boolean match = (txt != null && txt.toString().toLowerCase().contains(needle))
                || (desc != null && desc.toString().toLowerCase().contains(needle));
        if (match && tryClickSelfOrParent(node)) {
            return true;
        }
        for (int i = 0; i < node.getChildCount(); i++) {
            AccessibilityNodeInfo child = node.getChild(i);
            if (child != null) {
                boolean hit = searchAndClickRecursive(child, needle);
                child.recycle();
                if (hit) return true;
            }
        }
        return false;
    }

    private boolean tryClickSelfOrParent(AccessibilityNodeInfo node) {
        AccessibilityNodeInfo cur = node;
        int depth = 0;
        while (cur != null && depth < 5) {
            if (cur.isClickable() && cur.performAction(AccessibilityNodeInfo.ACTION_CLICK)) {
                return true;
            }
            cur = cur.getParent();
            depth++;
        }
        return false;
    }

    public String readVisibleScreenText() {
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) return "";
        List<String> lines = new ArrayList<>();
        try {
            collectText(root, lines, 35);
        } finally {
            root.recycle();
        }
        StringBuilder sb = new StringBuilder();
        for (String line : lines) {
            if (sb.length() > 0) sb.append("\n");
            sb.append(line);
        }
        return sb.toString();
    }

    private void collectText(AccessibilityNodeInfo node, List<String> lines, int limit) {
        if (node == null || lines.size() >= limit) return;
        CharSequence txt = node.getText();
        if (txt != null) {
            String s = txt.toString().trim();
            if (!s.isEmpty() && !lines.contains(s)) {
                lines.add(s);
            }
        } else if (node.getContentDescription() != null) {
            String s = node.getContentDescription().toString().trim();
            if (!s.isEmpty() && !lines.contains(s)) {
                lines.add(s);
            }
        }
        for (int i = 0; i < node.getChildCount() && lines.size() < limit; i++) {
            AccessibilityNodeInfo child = node.getChild(i);
            if (child != null) {
                collectText(child, lines, limit);
                child.recycle();
            }
        }
    }
}
