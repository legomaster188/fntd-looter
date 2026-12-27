package fntd.looter;

import android.accessibilityservice.AccessibilityService;
import android.annotation.SuppressLint;
import android.app.KeyguardManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.content.res.Configuration;
import android.graphics.Point;
import android.graphics.Rect;
import android.graphics.Region;
import android.hardware.display.DisplayManager;
import android.media.AudioAttributes;
import android.media.AudioManager;
import android.media.AudioPlaybackConfiguration;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.os.SystemClock;
import android.view.Display;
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
    static volatile boolean away;                               // the player has turned it off, see turn()

    private static final long LOOK_MS = 1000;                   // so often it looks what is in front, if Android doesn't tell it anyway
    private static final long SOON_MS = 100;
    private static final long SETTLE_MS = 1200;                 // the app that was there before can still be in sight for so long
    private static final long TICK_MS = 500;
    private static final long STILL_MS = 3000;                  // when its clock comes so much too late, the phone has held it up
    private static final long ALIVE_MS = 20_000;
    private static final double SMALL = 0.06;                   // what is narrower than that, as a part of the game's height, is a handle and not a message,
    private static final double LARGE = 0.5;                    // and in a window that is larger than so much of the game, nobody knows where something can be seen
    private static final double FLAT = 0.1;                     // no window of a game is less wide or high than that, as a part of the screen's shorter side
    private static final String THE_PHONES = "android|com\\.android\\.(systemui|settings|phone|server\\.telecom|permissioncontroller|packageinstaller|cellbroadcast.*)"
            + "|com\\.google\\.android\\.(gms|permissioncontroller|packageinstaller|cellbroadcast.*|inputmethod.*)"
            + "|com\\.(samsung|sec|miui|xiaomi|oplus|coloros|oneplus|vivo|huawei|hihonor|motorola)\\..*(game|edge|cocktailbar|systemui|sidebar|securitycenter).*";
    private static final String HOME = "(?i).*(launcher|\\.miui\\.home).*";          // that is there when Roblox has crashed, and each phone has another one
    private static final int MOST = 30;                         // lines about what lies on top of the game
    static long opens = 10_000;                                 // a slow phone can need so long until something that you have opened is in front
    static long back = 60_000;                                  // so long after your last touch it closes the keyboard, and what has come up by itself may stay so long
    static long first = 20_000;                                 // and the first time only so long: behind another app Roblox loses a match soon
    static long hour = 3_600_000;                               // so often it writes down how the phone is, while it plays
    // An alert, an alarm, a call, the time that parents allow: it never covers those
    private static final String FOR_YOU = "(?i).*(cellbroadcast|cmas|clock|alarm|sleep|incall|dialer|telecom"
            + "|family|kids|parental|supervis|wellbeing|forest).*";
    private static final int BACKS = 10;                        // so often it opens the game again then. The box of an app that has crashed goes away after five minutes

    private final Handler main = new Handler(Looper.getMainLooper());
    private ExecutorService work;                               // for looking: that can take a moment
    Eyes eyes;
    Fingers fingers;
    Bar bar;

    private final Set<Integer> told = ConcurrentHashMap.newKeySet();                     // the windows on top of the game that are in the log, and its own places
    private volatile int known = -1;                            // a window that is the game's
    private volatile boolean there;                             // the game is in front, and since when
    private volatile long cameAt, tick, woke;                   // woke: when it noticed that the phone had held it up
    private volatile long wentOn;                               // when it was back in the middle of a night. 0 as soon as the log says what is in front then
    private volatile boolean forYou;                            // what is in front instead is one of those
    private volatile int changes;                               // how many events about windows have come
    private boolean soon;
    private boolean asks;                                       // it goes on as soon as it may record the screen, see Film
    private int backs;
    private long shut;                                          // when it has closed a keyboard last
    private long noted;                                         // when it has written down last how the phone is
    private long alive = -ALIVE_MS;                             // and that it is still there: Android 9 and 10 don't tell later when they have closed it

    @Override
    protected void onServiceConnected() {
        end();
        work = Executors.newSingleThreadExecutor();
        eyes = new Eyes(this);
        fingers = new Fingers(this);
        bar = new Bar(this);
        tick = SystemClock.uptimeMillis();
        on = this;
        away = App.kept().getBoolean("away", false) && App.kept().getLong("off", 0) == 0;          // whoever switches it off and on there wants it back
        Notes.add("switched on" + (away ? ", but turned off" : ""));
        App.kept().edit().putLong("off", 0).putBoolean("away", away).apply();
        if (away) return;
        begin();
        if (App.goesOn()) {                                     // nobody is there to press START. Python does it once it is loaded,
            Notes.add("it was playing, so it goes on");
            Notes.add(App.now());
            wentOn = tick;
            Brain.ask(null, "again");
            if (Film.needed()) asks = true;
            else Brain.play(true);
            bar.awake(true);                                    // and until then the screen must not go off
        }
    }

    private void begin() {
        tick = SystemClock.uptimeMillis();
        stayInFront();
        main.post(look);
        main.postDelayed(clock, TICK_MS);
    }

    /** Turn off and Turn on, on the bar and on the app's page. While it is off there is no bar, and it neither looks nor taps. Under Accessibility it stays
     *  switched on, because that is hard to find on many phones. On the main thread. */
    void turn(boolean on) {
        if (on != away) return;
        away = !on;
        App.kept().edit().putBoolean("away", away).apply();
        Notes.add(on ? "turned on" : "turned off");
        if (on) begin();
        else {
            Brain.play(false);
            there = false;
            main.removeCallbacks(look);
            main.removeCallbacks(clock);
            if (Film.on != null) Film.on.end();
            stopForeground(STOP_FOREGROUND_REMOVE);
        }
        bar.turned(on);
    }

    /** Android leaves an app alone that has a notification like this one. If it doesn't allow that, the rest works all the same. */
    @SuppressLint("InlinedApi")                                 // Android 12 and 13 don't know specialUse, but its number is in the manifest, and they only compare that
    private void stayInFront() {
        try {
            getSystemService(NotificationManager.class).createNotificationChannel(
                    new NotificationChannel("on", "While it is switched on", NotificationManager.IMPORTANCE_LOW));
            Notification n = new Notification.Builder(this, "on").setSmallIcon(R.drawable.small).setContentTitle("FNTD Looter 2")
                    .setContentText("Its bar is in the game. Tap here to turn it off.").setOngoing(true)
                    .setContentIntent(PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE)).build();
            if (Film.needed()) startForeground(1, n);           // with all that the manifest says: Android 10 and 11 want to see that before the screen is recorded
            else startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        } catch (RuntimeException e) {
            Notes.add("it can't stay in front: " + e);
        }
    }

    // ---- what is on the screen
    /** What is there at this moment. Android keeps the list of the windows ready, so this is quick. Nothing while the screen is off: without a
     *  lock screen the game stays in front then. */
    Screen look() {
        if (away || !getSystemService(PowerManager.class).isInteractive()) return Screen.OTHER;
        int then = changes;
        List<AccessibilityWindowInfo> all = getWindows();
        if (then != changes && Build.VERSION.SDK_INT < 33) {    // Android 12 can keep a list that was old by the time it came, until the next event
            setServiceInfo(getServiceInfo());                   // this makes it forget that
            all = getWindows();
        }
        for (AccessibilityWindowInfo w : all) {
            if (w.getType() != AccessibilityWindowInfo.TYPE_APPLICATION || !(w.isFocused() || w.isActive()) || !isGame(w)) continue;
            Rect at = new Rect();
            w.getBoundsInScreen(at);
            onTheScreen(at);
            boolean typing = false, clear = true;
            List<Region> above = new ArrayList<>();
            StringBuilder over = new StringBuilder();
            for (AccessibilityWindowInfo other : all) {
                if (other.getLayer() <= w.getLayer() || Bar.NAME.contentEquals(other.getTitle() == null ? "" : other.getTitle())) continue;
                Region r = new Region();
                Rect its = new Rect();
                other.getBoundsInScreen(its);
                if (Build.VERSION.SDK_INT >= 30) other.getRegionInScreen(r);
                else r.set(its);                                // Android 9 and 10 only tell of the part that takes touches
                above.add(r);
                typing |= other.getType() == AccessibilityWindowInfo.TYPE_INPUT_METHOD;
                Rect touched = r.getBounds();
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

    /** Samsungs can show a game with fewer dots, so that it runs faster. A Galaxy S8+ with Android 9 says then that its window is larger than the screen by as much, or
     *  that it has no height at all. */
    private void onTheScreen(Rect at) {
        Point s = new Point();
        getSystemService(DisplayManager.class).getDisplay(Display.DEFAULT_DISPLAY).getRealSize(s);
        boolean flat = Math.min(at.width(), at.height()) < FLAT * Math.min(s.x, s.y);
        if (!flat && (at.right <= s.x && at.bottom <= s.y || at.right <= s.y && at.bottom <= s.x)) return;              // it can hear late that the phone was turned
        int wide = at.width() > at.height() ? Math.max(s.x, s.y) : Math.min(s.x, s.y), high = s.x + s.y - wide;
        if (told.size() < MOST && told.add(at.hashCode())) Notes.add("Android says that the game is at " + at.toShortString() + ", on a screen of " + s.x + " x " + s.y);
        if (flat || at.left >= wide || at.top >= high) {
            at.set(0, 0, wide, high);
        } else {
            double larger = Math.max(1, Math.max(at.width() / (double) (wide - at.left), at.height() / (double) (high - at.top)));
            at.set(at.left, at.top, at.left + (int) Math.round(at.width() / larger), at.top + (int) Math.round(at.height() / larger));
        }
    }

    private static void tell(AccessibilityWindowInfo w, Rect at, Rect touched) {
        Notes.add("on top of the game: " + what(w, at) + (touched.equals(at) ? "" : ", touches " + touched.toShortString()));
    }

    /** Each kind of phone has something of its own there, and the log shows what. Which other apps somebody has is nobody's business. */
    private static String what(AccessibilityWindowInfo w, Rect at) {
        AccessibilityNodeInfo root = w.getRoot();
        return called(root == null ? "" : String.valueOf(root.getPackageName())) + ", kind " + w.getType() + ", " + at.toShortString();
    }

    /** What the log calls an app: only the parts of the phone have a name there. */
    static String called(String app) {
        return app.startsWith("com.roblox.") ? "Roblox" : app.matches(HOME) ? "the home screen" : app.matches(THE_PHONES) ? app : app.isEmpty() ? "something" : "another app";
    }

    /** What has the screen instead of the game. */
    private String instead() {
        for (AccessibilityWindowInfo w : getWindows()) {
            if (!w.isFocused()) continue;
            AccessibilityNodeInfo root = w.getRoot();
            if (root != null) forYou = isForYou(String.valueOf(root.getPackageName()));
            Rect at = new Rect();
            w.getBoundsInScreen(at);
            return what(w, at);
        }
        return "no window that Android tells of";
    }

    static boolean isForYou(String app) {
        return app.matches(FOR_YOU);
    }

    /** Whether an alarm or a call rings now. Many apps for that have other names. */
    private boolean rings() {
        for (AudioPlaybackConfiguration one : getSystemService(AudioManager.class).getActivePlaybackConfigurations()) {
            int what = one.getAudioAttributes().getUsage();
            if (what == AudioAttributes.USAGE_ALARM || what == AudioAttributes.USAGE_NOTIFICATION_RINGTONE) return true;
        }
        return false;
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
        if (app == null || !app.toString().startsWith("com.roblox.")) return false;
        App.played = app.toString();
        return true;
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
                long at = SystemClock.uptimeMillis();           // what has just opened can need seconds until it says whose window it is
                Screen now = look();
                if (now.there()) forYou = false;
                String instead = !now.there() && (there || wentOn > 0 || Brain.playing && byItself()) ? instead() : ""; // again and again: a call can come later
                main.post(() -> found(now, instead, at));
            });
            main.postDelayed(this, LOOK_MS);
        }
    };

    private void found(Screen s, String instead, long at) {
        if (on != this || away) return;
        boolean now = s.there();
        if (now != there) {
            cameAt = now ? SystemClock.uptimeMillis() : at;
            there = now;
            String place = s.at.toShortString();                // Roblox's own pages can have another place than the game
            if (now && (told.add(place.hashCode()) || Brain.playing)) Notes.add("Roblox is in front, " + place);
            if (!now && Brain.playing) Notes.add((byItself() ? "something else has come to the front by itself: " : "something else is in front: ") + instead
                    + (getSystemService(PowerManager.class).isInteractive() ? "" : ", the screen is off"));
        }
        if (wentOn > 0 && (now || at - wentOn > SETTLE_MS)) {   // while it was away nobody saw whether Roblox was closed as well, or the screen went dark
            if (!now) Notes.add("but the game isn't in front: " + instead + (getSystemService(PowerManager.class).isInteractive() ? "" : ", the screen is off"));
            wentOn = 0;
        }
        if (now && asks) Film.ask(this);                        // that is a page of its own, so it only comes up over the game
        asks &= !now;
        long time = SystemClock.uptimeMillis();
        if (s.typing && Brain.playing && time - Math.max(fingers.yours, shut) > back) {
            shut = time;                                        // whoever types touches the screen. So you have gone away, or one of its own taps has opened it
            Notes.add("nobody types, so it closes the keyboard");
            performGlobalAction(GLOBAL_ACTION_BACK);
        }
        bar.there(now, s.at, Brain.playing && byItself() && backs < BACKS && !locked());
    }

    /** Whether nobody had touched the phone when the game went away: an alert has come up then, or the box of an app that has crashed. */
    private boolean byItself() {
        return !there && fingers.yours < cameAt - opens;
    }

    private boolean locked() {
        return getSystemService(KeyguardManager.class).isKeyguardLocked();
    }

    /** At night nobody is there to close it. */
    private void openAgain() {
        backs++;
        if (locked() || !getSystemService(PowerManager.class).isInteractive()) return;
        Notes.add("nobody has touched the phone, so it opens Roblox again");
        if (backs == 1) Brain.ask(null, "wrong", "the game went away by itself");           // that night is over if Roblox has closed it
        Intent i = App.roblox();
        try {
            if (i != null) startActivity(i);
        } catch (RuntimeException e) {
            Notes.add("that isn't possible: " + e);
        }
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent e) {
        changes++;
        if (e.getEventType() == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED && isRoblox(e.getPackageName()) && e.getWindowId() >= 0) known = e.getWindowId();
        if (soon || on != this || away) return;                 // while windows keep changing it would be put off again and again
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
                if (Brain.playing && (there || byItself())) Brain.ask(null, "wrong", "the phone held the app up");     // else you do something else
            }
            if (Brain.playing && byItself() && !forYou && backs < BACKS && now - cameAt > first + back * backs && !rings()) openAgain();
            if (there && now - cameAt > back) backs = 0;
            if (!Brain.playing) noted = now;
            else if (now - noted > hour) {
                noted = now;
                Notes.add(App.now());
                told.clear();                                   // it stays switched on for weeks, and a report only has the last hours of the log
            }
            Updater.look();
            if (Film.on != null) Film.on.look();
            if (Film.on != null && Brain.playing && now - alive > ALIVE_MS) {
                alive = now;
                App.kept().edit().putLong("alive", System.currentTimeMillis()).apply();
            }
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
        if (Film.on != null) Film.on.end();
        bar.gone();
        eyes.end();
        fingers.end();
        work.shutdown();
        work = null;
        stopForeground(STOP_FOREGROUND_REMOVE);
    }
}
