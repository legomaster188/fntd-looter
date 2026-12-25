package fntd.looter;

import android.accessibilityservice.AccessibilityService;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.content.res.Configuration;
import android.graphics.Rect;
import android.graphics.Region;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.accessibility.AccessibilityWindowInfo;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * What Android only lets an app do that is switched on under Accessibility: see the screen, tap on it, and show a bar over the game. This one knows
 * whether the game is in front, and notices when the phone has held the app up.
 */
public class LooterService extends AccessibilityService {
    static volatile LooterService on;                           // while it is switched on

    private static final long LOOK_MS = 1000;                   // so often it looks what is in front, if Android doesn't tell it anyway
    private static final long SOON_MS = 100;
    private static final long SETTLE_MS = 1200;                 // the app that was there before can still be in sight for so long
    private static final long TICK_MS = 500;
    private static final long STILL_MS = 3000;                  // when its clock comes so much too late, the phone has held it up
    private static final double SMALL = 0.06;                   // what is narrower than that, as a part of the game's height, is a handle and not a message,
    private static final double LARGE = 0.5;                    // and in a window that is larger than so much of the game, nobody knows where something can be seen
    private static final String THE_PHONES = "android|com\\.(android|google\\.android|samsung|sec|miui|xiaomi|oplus|coloros|oneplus|vivo|huawei|hihonor|motorola)\\..*";
    private static final int MOST = 30;                         // lines about what lies on top of the game

    private final Handler main = new Handler(Looper.getMainLooper());
    private ExecutorService work;                               // for looking: that can take a moment
    Eyes eyes;
    Fingers fingers;
    Bar bar;

    private final Set<Integer> told = ConcurrentHashMap.newKeySet();                     // the windows on top of the game that are in the log
    private volatile int known = -1;                            // a window that is the game's
    private volatile boolean there;                             // the game is in front, and since when
    private boolean met;                                        // it was once, since this was switched on
    private volatile long cameAt, tick, woke;                   // woke: when it noticed that the phone had held it up
    private boolean soon;

    @Override
    protected void onServiceConnected() {
        end();
        work = Executors.newSingleThreadExecutor();
        eyes = new Eyes(this);
        fingers = new Fingers(this);
        bar = new Bar(this);
        tick = SystemClock.uptimeMillis();
        on = this;
        Notes.add("switched on");
        App.kept().edit().putLong("off", 0).apply();
        stayInFront();
        main.post(look);
        main.postDelayed(clock, TICK_MS);
        if (App.goesOn) {                                       // nobody is there to press START. Python does it once it is loaded,
            App.goesOn = false;
            Notes.add("it was playing, so it goes on");
            Brain.play(true);
            bar.awake(true);                                    // and until then the screen must not go off
        }
    }

    /** Android leaves an app alone that has a notification like this one. If it doesn't allow that, the rest works all the same. */
    private void stayInFront() {
        try {
            getSystemService(NotificationManager.class).createNotificationChannel(
                    new NotificationChannel("on", "While it is switched on", NotificationManager.IMPORTANCE_LOW));
            Notification n = new Notification.Builder(this, "on").setSmallIcon(R.drawable.small).setContentTitle("FNTD Looter 2")
                    .setContentText("Ready. The bar with START is in the game.").setOngoing(true)
                    .setContentIntent(PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE)).build();
            if (Build.VERSION.SDK_INT >= 34) startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
            else startForeground(1, n);
        } catch (RuntimeException e) {
            Notes.add("it can't stay in front: " + e);
        }
    }

    // ---- what is on the screen
    /** What is there at this moment. Android keeps the list of the windows ready, so this is quick. */
    Screen look() {
        List<AccessibilityWindowInfo> all = getWindows();
        for (AccessibilityWindowInfo w : all) {
            if (w.getType() != AccessibilityWindowInfo.TYPE_APPLICATION || !(w.isFocused() || w.isActive()) || !isGame(w)) continue;
            Rect at = new Rect();
            w.getBoundsInScreen(at);
            boolean typing = false, clear = true;
            List<Region> above = new ArrayList<>();
            StringBuilder over = new StringBuilder();
            for (AccessibilityWindowInfo other : all) {
                if (other.getLayer() <= w.getLayer() || Bar.NAME.contentEquals(other.getTitle() == null ? "" : other.getTitle())) continue;
                Region r = new Region();
                other.getRegionInScreen(r);
                above.add(r);
                typing |= other.getType() == AccessibilityWindowInfo.TYPE_INPUT_METHOD;
                Rect touched = r.getBounds(), its = new Rect();
                other.getBoundsInScreen(its);
                if (told.size() < MOST && told.add(other.getId())) tell(other, its, touched);
                if (Math.min(touched.width(), touched.height()) < SMALL * Math.min(at.width(), at.height())) continue;
                its.union(touched);
                clear &= (double) its.width() * its.height() < LARGE * at.width() * at.height();
                over.append(its.left).append(' ').append(its.top).append(' ').append(its.right).append(' ').append(its.bottom).append(' ');
            }
            return new Screen(w.getId(), at, typing, above, clear ? over.toString().trim() : null);
        }
        return Screen.OTHER;
    }

    /** Each kind of phone has something of its own there, and the log shows what. Which other apps somebody has is nobody's business. */
    private static void tell(AccessibilityWindowInfo w, Rect at, Rect touched) {
        AccessibilityNodeInfo root = w.getRoot();
        String app = root == null ? "" : String.valueOf(root.getPackageName());
        Notes.add("on top of the game: " + (app.matches(THE_PHONES) ? app : app.isEmpty() ? "something" : "another app") + ", kind " + w.getType() + ", " + at.toShortString()
                + (touched.equals(at) ? "" : ", touches " + touched.toShortString()));
    }

    /** What is in a window has to be asked for, so that is only done once for each of the game's. Other apps can keep it to themselves whose a window is, when
     *  you type a password there, for example. Such a one is never taken for the game. */
    private boolean isGame(AccessibilityWindowInfo w) {
        if (w.getId() == known) return true;
        AccessibilityNodeInfo root = w.getRoot();
        if (root == null) {
            if (told.size() < MOST && told.add(w.getId())) Notes.add("the window in front doesn't say whose it is");
            return false;
        }
        if (!isRoblox(root.getPackageName())) return false;
        known = w.getId();
        return true;
    }

    private static boolean isRoblox(CharSequence app) {
        return app != null && app.toString().startsWith("com.roblox.");
    }

    /** Whether the game is in front, and nothing of the app before it can still be seen. */
    boolean settled() {
        return there && SystemClock.uptimeMillis() - cameAt >= SETTLE_MS && look().there();
    }

    private final Runnable look = new Runnable() {
        @Override
        public void run() {
            main.removeCallbacks(this);
            soon = false;
            work.execute(() -> {
                boolean now = look().there();
                main.post(() -> found(now));
            });
            main.postDelayed(this, LOOK_MS);
        }
    };

    private void found(boolean now) {
        if (on != this) return;
        if (now != there) {
            cameAt = SystemClock.uptimeMillis();
            there = now;
            if (Brain.playing || now && !met) Notes.add(now ? "Roblox is in front" : "something else is in front");
            met |= now;
        }
        bar.there(now);
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent e) {
        if (e.getEventType() == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED && isRoblox(e.getPackageName()) && e.getWindowId() >= 0) known = e.getWindowId();
        if (soon || on != this) return;                         // while windows keep changing it would be put off again and again
        soon = true;
        main.removeCallbacks(look);
        main.postDelayed(look, SOON_MS);
    }

    // ---- whether the phone holds it up
    private final Runnable clock = new Runnable() {
        @Override
        public void run() {
            long now = SystemClock.uptimeMillis(), gone = now - tick;
            tick = now;
            if (gone > STILL_MS) woke = now;
            if (gone > STILL_MS && (Brain.playing || there)) {
                Notes.add("the phone held this app up for " + gone / 1000 + " seconds");
                if (Brain.playing) Brain.ask(null, "wrong", "the phone held the app up");
            }
            Updater.look();
            main.postDelayed(this, TICK_MS);
        }
    };

    /** Whether it is held up right now, so that STOP doesn't work, or was and hasn't taken a picture since: all that it knows is old then. */
    boolean isHeldUp() {
        return SystemClock.uptimeMillis() - tick > STILL_MS || eyes.seen < woke;
    }

    // ---- the rest
    @Override
    public void onConfigurationChanged(Configuration c) {
        super.onConfigurationChanged(c);
        if (on == this) bar.place();                            // the phone was turned
    }

    @Override
    public void onInterrupt() {
    }

    @Override
    public boolean onUnbind(Intent intent) {
        end();
        Notes.add("switched off");
        App.kept().edit().putLong("off", System.currentTimeMillis()).apply();
        return super.onUnbind(intent);
    }

    /** The bar and the others stay known: Python may be in the middle of something with them. */
    private void end() {
        if (work == null) return;
        if (on == this) on = null;
        there = false;
        Brain.play(false);
        main.removeCallbacksAndMessages(null);
        bar.gone();
        eyes.end();
        fingers.end();
        work.shutdown();
        work = null;
        stopForeground(STOP_FOREGROUND_REMOVE);
    }
}
