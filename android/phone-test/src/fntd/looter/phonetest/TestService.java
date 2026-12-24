package fntd.looter.phonetest;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.content.Intent;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.Point;
import android.graphics.Rect;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.LayerDrawable;
import android.hardware.HardwareBuffer;
import android.hardware.display.DisplayManager;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.Display;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.accessibility.AccessibilityWindowInfo;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Takes pictures of the game while the tester plays, and taps where the ring is. All of it only while Roblox is in front:
 * a small bar is there then, and nothing happens until REC is pressed on it.
 */
public class TestService extends AccessibilityService {
    static TestService on;                          // while it is switched on

    private static final long LOOK_MS = 1000;       // how often it checks whether Roblox is in front
    private static final long EVERY_MS = 5000;      // a picture at least so often
    private static final long APART_MS = 360;       // Android refuses more than about three pictures a second
    private static final String REC = "\u25CF REC";
    private static final long SETTLE_MS = 1500;     // Roblox has to be in front for so long: the app before it may still be in sight
    private static final long SURE_MS = 300;        // and still be there so long after a picture, or that isn't kept
    private static final int FAST = 8;              // so many pictures tell how fast they come

    /** A picture has come, or null if there is none, after so many milliseconds. On the work thread. */
    private interface Then {
        void got(Bitmap img, long ms);
    }

    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService work = Executors.newSingleThreadExecutor();
    private WindowManager windows;
    private Store store;
    private LinearLayout bar;
    private View ring;
    private WindowManager.LayoutParams barAt, ringAt;
    private TextView rec, tap, swipe;

    private volatile int game = -1;                 // the number of its window, or -1 while it isn't in front
    private volatile int comings;                   // how often it has come to the front or gone from there
    private long cameAt;                            // when that was the last time
    private volatile String front = "";             // the app that came to the front last
    private boolean recording, testing;             // testing: the bar is away, and it taps
    private long lastShot, lastTouch, ownTouch;

    @Override
    protected void onServiceConnected() {
        on = this;
        store = Store.of(this);
        windows = getSystemService(WindowManager.class);

        rec = button(REC, () -> {
            if (recording) stop();
            else start();
        });
        tap = button("TAP", () -> {
            int[] at = new int[2];
            ring.getLocationOnScreen(at);
            int x = at[0] + ring.getWidth() / 2, y = at[1] + ring.getHeight() / 2;
            Path way = new Path();
            way.moveTo(x, y);
            tryOut("tap", way, 80, x, y);
        });
        swipe = button("SWIPE", () -> {
            Point s = size();
            Path way = new Path();
            way.moveTo(s.x * 0.72f, s.y * 0.42f);
            way.lineTo(s.x * 0.52f, s.y * 0.42f);
            tryOut("swipe", way, 500, (int) (s.x * 0.72f), (int) (s.y * 0.42f));
        });
        TextView handle = button("\u2022\u2022\u2022", () -> { });
        handle.setMinHeight(dp(28));

        bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.VERTICAL);
        GradientDrawable back = new GradientDrawable();
        back.setColor(0xD0101418);
        back.setCornerRadius(dp(12));
        bar.setBackground(back);
        for (View v : new View[] {handle, rec, tap, swipe}) bar.addView(v);
        barAt = params(WindowManager.LayoutParams.WRAP_CONTENT, WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH);
        drag(handle, bar, barAt);
        bar.setOnTouchListener((v, e) -> {
            if (e.getActionMasked() == MotionEvent.ACTION_OUTSIDE) touched();
            return false;
        });

        GradientDrawable circle = new GradientDrawable(), dot = new GradientDrawable();
        circle.setShape(GradientDrawable.OVAL);
        circle.setStroke(dp(3), 0xFFFFD400);
        dot.setShape(GradientDrawable.OVAL);
        dot.setColor(0xFFFFD400);
        LayerDrawable both = new LayerDrawable(new GradientDrawable[] {circle, dot});
        both.setLayerInset(1, dp(29), dp(29), dp(29), dp(29));
        ring = new View(this);
        ring.setBackground(both);
        ringAt = params(dp(64), 0);
        drag(ring, ring, ringAt);

        show(false);
        windows.addView(ring, ringAt);
        windows.addView(bar, barAt);
        place();
        main.post(look);
    }

    // ---- whether Roblox is in front
    private final Runnable look = new Runnable() {
        @Override
        public void run() {
            main.removeCallbacks(this);
            if (on == null) return;
            work.execute(() -> {
                AccessibilityWindowInfo w = findGame();
                int id = w == null ? -1 : w.getId();
                main.post(() -> found(id));
            });
            main.postDelayed(this, LOOK_MS);
        }
    };

    private AccessibilityWindowInfo findGame() {
        for (AccessibilityWindowInfo w : getWindows()) {
            if (w.getType() != AccessibilityWindowInfo.TYPE_APPLICATION || !(w.isFocused() || w.isActive())) continue;
            AccessibilityNodeInfo root = w.getRoot();
            CharSequence app = root == null ? front : root.getPackageName();
            if (app != null && app.toString().startsWith("com.roblox.")) return w;
        }
        return null;
    }

    private void found(int id) {
        if (on == null) return;
        if ((id < 0) != (game < 0)) {
            comings++;
            cameAt = SystemClock.elapsedRealtime();
            if (recording) store.log(id < 0 ? "Roblox isn't in front any more" : "Roblox is in front");
        }
        game = id;
        show(id >= 0 && !testing);
        if (!recording) return;
        long s = store.seconds();
        rec.setText(String.format(Locale.ROOT, "STOP\n%d:%02d", s / 60, s % 60));
        if (id >= 0 && !testing && SystemClock.elapsedRealtime() - lastShot >= EVERY_MS) shoot("time", false);
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent e) {
        CharSequence app = e.getPackageName();
        if (e.getEventType() == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED && app != null && !app.equals(getPackageName())
                && !app.toString().equals("com.android.systemui")) front = app.toString();
        main.removeCallbacks(look);
        main.postDelayed(look, 150);
    }

    // ---- recording
    private void start() {
        recording = true;
        store.begin(this);
        lastShot = SystemClock.elapsedRealtime();
        work.execute(() -> {
            AccessibilityWindowInfo w = findGame();
            Rect r = new Rect();
            if (w != null) w.getBoundsInScreen(r);
            store.log("the game's window: " + r.toShortString());
        });
        found(game);
        picture(20, (img, ms) -> {
            keep(img, "start", true, ms);
            main.post(() -> fast(FAST, SystemClock.elapsedRealtime()));
        });
    }

    private void stop() {
        recording = false;
        store.log("stopped");
        rec.setText(REC);
        show(true);
        work.execute(() -> main.post(() -> startActivity(new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))));
    }

    /** How fast pictures can come, one right after the other. */
    private void fast(int left, long since) {
        if (left == 0) {
            store.log(String.format(Locale.ROOT, "%d pictures in a row took %d ms", FAST, SystemClock.elapsedRealtime() - since));
            return;
        }
        picture(20, (img, ms) -> {
            if (img != null) main.post(() -> fast(left - 1, since));
        });
    }

    private void shoot(String why, boolean full) {
        picture(12, (img, ms) -> keep(img, why, full, ms));
    }

    /** Keeps it only if Roblox stays in front a little longer: nothing of another app may be on a picture. */
    private void keep(Bitmap img, String why, boolean full, long ms) {
        if (img == null) return;
        int before = comings;
        main.postDelayed(() -> work.execute(() -> {
            if (comings == before && findGame() != null) store.save(img, why, full, ms);
        }), SURE_MS);
    }

    private void picture(int tries, Then then) {
        if (game < 0 || SystemClock.elapsedRealtime() - cameAt < SETTLE_MS) {
            work.execute(() -> then.got(null, 0));
            return;
        }
        long asked = SystemClock.elapsedRealtime();
        lastShot = asked;
        TakeScreenshotCallback answer = new TakeScreenshotCallback() {
            @Override
            public void onSuccess(ScreenshotResult r) {
                long ms = SystemClock.elapsedRealtime() - asked;
                Bitmap img = null;
                try (HardwareBuffer b = r.getHardwareBuffer()) {
                    Bitmap hard = Bitmap.wrapHardwareBuffer(b, r.getColorSpace());
                    if (hard != null) img = hard.copy(Bitmap.Config.ARGB_8888, false);
                }
                then.got(img, ms);
            }

            @Override
            public void onFailure(int error) {
                if (error == ERROR_TAKE_SCREENSHOT_INTERVAL_TIME_SHORT && tries > 0) {
                    main.postDelayed(() -> picture(tries - 1, then), 40);
                    return;
                }
                store.log("no picture: error " + error);
                then.got(null, SystemClock.elapsedRealtime() - asked);
            }
        };
        takeScreenshot(Display.DEFAULT_DISPLAY, work, answer);
    }

    /** The tester has touched the game. What that did is on the pictures right after it. */
    private void touched() {
        long now = SystemClock.elapsedRealtime();
        main.postDelayed(() -> {
            if (!recording || testing || game < 0 || Math.abs(now - ownTouch) < 200 || now - lastTouch < 900) return;
            lastTouch = now;
            store.log("touched");
            for (long later : new long[] {300, 900}) main.postDelayed(() -> {
                if (recording && !testing && SystemClock.elapsedRealtime() - lastShot >= APART_MS) shoot("touch", false);
            }, later);
        }, 60);
    }

    // ---- tapping
    /** Does that on the screen, with a picture before it and three after it. The bar and the ring are away for that. */
    private void tryOut(String what, Path way, long ms, int x, int y) {
        if (testing) return;
        testing = true;
        show(false);
        Point s = size();
        main.postDelayed(() -> shoot(what + "-before", true), 200);
        main.postDelayed(() -> {
            store.log(String.format(Locale.ROOT, "%s at %d, %d of %d x %d (%.3f, %.3f)", what, x, y, s.x, s.y, x / (double) s.x, y / (double) s.y));
            GestureDescription g = new GestureDescription.Builder().addStroke(new GestureDescription.StrokeDescription(way, 0, ms)).build();
            boolean may = dispatchGesture(g, new GestureResultCallback() {
                @Override
                public void onCompleted(GestureDescription d) {
                    store.log(what + ": done");
                }

                @Override
                public void onCancelled(GestureDescription d) {
                    store.log(what + ": cancelled");
                }
            }, main);
            if (!may) store.log(what + ": refused");
        }, 650);
        for (long later : new long[] {250, 700, 1500}) main.postDelayed(() -> shoot(what + "-after", false), 650 + ms + later);
        main.postDelayed(() -> {
            testing = false;
            found(game);
        }, 650 + ms + 1800);
    }

    // ---- the bar and the ring
    private void show(boolean there) {
        bar.setVisibility(there ? View.VISIBLE : View.GONE);
        ring.setVisibility(there && recording ? View.VISIBLE : View.GONE);
        tap.setVisibility(recording ? View.VISIBLE : View.GONE);
        swipe.setVisibility(recording ? View.VISIBLE : View.GONE);
    }

    private void place() {
        Point s = size();
        barAt.x = s.x - dp(76);
        barAt.y = s.y * 3 / 10;
        ringAt.x = s.x / 2 - dp(32);
        ringAt.y = s.y / 2 - dp(32);
        windows.updateViewLayout(bar, barAt);
        windows.updateViewLayout(ring, ringAt);
    }

    @Override
    public void onConfigurationChanged(Configuration c) {
        super.onConfigurationChanged(c);
        if (bar != null) place();                   // the phone was turned
    }

    private Point size() {
        Point s = new Point();
        getSystemService(DisplayManager.class).getDisplay(Display.DEFAULT_DISPLAY).getRealSize(s);
        return s;
    }

    private int dp(int n) {
        return Math.round(n * getResources().getDisplayMetrics().density);
    }

    private TextView button(String text, Runnable press) {
        TextView b = new TextView(this);
        b.setText(text);
        b.setTextColor(Color.WHITE);
        b.setTextSize(12);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setGravity(Gravity.CENTER);
        b.setMinWidth(dp(60));
        b.setMinHeight(dp(44));
        b.setOnClickListener(v -> press.run());
        return b;
    }

    /** Where a window of its own goes: anywhere on the screen, also beside the camera hole. */
    private WindowManager.LayoutParams params(int size, int flags) {
        WindowManager.LayoutParams p = new WindowManager.LayoutParams(size, size, WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                flags | WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL
                        | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
                PixelFormat.TRANSLUCENT);
        p.gravity = Gravity.TOP | Gravity.LEFT;
        p.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS;
        p.setFitInsetsTypes(0);
        return p;
    }

    /** Lets that part of a window drag the window. */
    private void drag(View part, View window, WindowManager.LayoutParams at) {
        part.setOnTouchListener(new View.OnTouchListener() {
            private float dx, dy;

            @Override
            public boolean onTouch(View v, MotionEvent e) {
                ownTouch = SystemClock.elapsedRealtime();
                if (e.getActionMasked() == MotionEvent.ACTION_DOWN) {
                    dx = at.x - e.getRawX();
                    dy = at.y - e.getRawY();
                } else if (e.getActionMasked() == MotionEvent.ACTION_MOVE) {
                    at.x = Math.round(e.getRawX() + dx);
                    at.y = Math.round(e.getRawY() + dy);
                    windows.updateViewLayout(window, at);
                }
                return true;
            }
        });
    }

    @Override
    public void onInterrupt() {
    }

    @Override
    public boolean onUnbind(Intent intent) {
        on = null;
        recording = false;
        main.removeCallbacksAndMessages(null);
        windows.removeView(bar);
        windows.removeView(ring);
        work.shutdown();
        return super.onUnbind(intent);
    }
}
