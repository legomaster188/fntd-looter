package fntd.looter;

import android.annotation.TargetApi;
import android.app.ActivityManager;
import android.app.Application;
import android.app.ApplicationExitInfo;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.graphics.Point;
import android.hardware.display.DisplayManager;
import android.os.Build;
import android.os.PowerManager;
import android.os.SystemClock;
import android.system.Os;
import android.system.OsConstants;
import android.util.Log;
import android.view.Display;

import java.util.List;

/** Is there before anything else: it starts Python, and writes down whatever closes this app. */
public class App extends Application {
    static final String[] ROBLOX = {"com.roblox.client", "com.roblox.client.vnggames"};
    static volatile String played = ROBLOX[0];                  // the one that was in front last: there can be both on a phone
    private static final String[] WHY = {"it doesn't say why", "it ended itself", "another program ended it", "too little memory", "a mistake in the app",
            "a crash", "it didn't answer any more", "it couldn't begin", "a permission was changed", "it used too much", "you closed it", "you stopped it",
            "something it needs was closed", "something else", "it was frozen for too long", "it was switched off", "it was updated"};
    private static final long LATE_MS = 5 * 60_000;             // so long after it was closed it still goes on. Android opens it again within a minute, but after two
    //                                                             crashes in two minutes only half an hour later, and by then the game has thrown the player out
    private static final long BACK_MS = 10_000;                 // Android switches it on again right after it has opened it. When you do that, it takes longer
    private static App app;
    static long opened;                                         // when this app has begun
    private static long closed;                                 // when Android has closed it in the middle of a night. 0: it hasn't

    @Override
    public void onCreate() {
        super.onCreate();
        app = this;
        opened = SystemClock.uptimeMillis();
        Notes.open(getFilesDir());
        Thread.UncaughtExceptionHandler android = Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler((thread, mistake) -> {
            Notes.add("a mistake on " + thread.getName() + " closes the app: " + Log.getStackTraceString(mistake));
            if (android != null) android.uncaughtException(thread, mistake);
        });
        Notes.add("==== opened, " + about());
        long was = kept().getLong("version", 0), is = version().getLongVersionCode();
        kept().edit().putLong("version", is).apply();
        boolean updated = was != is && (was > 0 || kept().contains("loading"));     // 0.3 didn't write down which one it is, but that it was loading
        if (updated) {
            Notes.add("it is another version than before, that was number " + was);
            Updater.done();
        }
        boolean played = kept().getBoolean("playing", false), loading = kept().getBoolean("loading", false);
        boolean silent = Build.VERSION.SDK_INT < 30;            // those phones don't tell how it ended. It only knows that it did, in the middle of something
        End end = silent ? null : End.last();
        String why = end == null ? "Android doesn't say why" : end.why;
        if (end != null) Notes.add((System.currentTimeMillis() - end.at) / 1000 + " s ago Android closed this app" + (played ? " while it played" : "") + ": " + why + end.more);
        if (silent && (played || loading)) Notes.add("it was closed while it " + (loading ? "was loading" : "played"));
        // a crash while Python was loading would come again and again, and then nobody could send a report or get an update
        if (end != null && end.crash && loading) Brain.leave("it crashed while it was loading");
        else if (silent && loading) Brain.leave("it was closed while it was loading. Restart your phone to try it again");
        else {
            Brain.start(this);
            // short of memory, Android can close it once more before it is switched on again. Then it still goes on, and the first time counts
            long first = !played || end == null && !silent ? kept().getLong("closed", 0) : silent ? kept().getLong("alive", 0) : end.at;
            closed = updated || end != null && end.yours ? 0 : first;
        }
        kept().edit().putBoolean("playing", false).putLong("closed", closed).apply();
        if ((end != null || silent) && played && !updated) Brain.ask(null, "wrong", "the app was closed while it played: " + why);
    }

    /** Whether it plays on now that it is switched on: Android has closed it in the middle of a night. Only once, and not after the phone was started anew. */
    static boolean goesOn() {
        boolean on = closed > 0 && System.currentTimeMillis() - closed < Math.min(LATE_MS, SystemClock.elapsedRealtime())
                && (Build.VERSION.SDK_INT >= 30 || SystemClock.uptimeMillis() - opened < BACK_MS);
        closed = 0;
        return on;
    }

    /** What the Java part remembers. The macro keeps its own settings. */
    static SharedPreferences kept() {
        return app.getSharedPreferences("app", MODE_PRIVATE);
    }

    /** How this app was closed the last time. Only from Android 11 on. */
    @TargetApi(30)
    private static final class End {
        final long at;
        final boolean crash, yours;                             // yours: you have closed or stopped it, changed what it may do, or got a newer one
        final String why, more;

        private End(ApplicationExitInfo end) {
            int what = end.getReason();
            at = end.getTimestamp();
            crash = what == ApplicationExitInfo.REASON_CRASH_NATIVE;
            yours = what == ApplicationExitInfo.REASON_USER_REQUESTED || what == ApplicationExitInfo.REASON_USER_STOPPED || what == ApplicationExitInfo.REASON_PERMISSION_CHANGE
                    || what == 15 || what == 16;                // switched off, or updated: Android 12 and 13 don't have names for these
            why = (what >= 0 && what < WHY.length ? WHY[what] : "reason " + what) + (end.getDescription() == null ? "" : " (" + end.getDescription() + ")");
            more = (end.getPss() == 0 ? "" : ", it had " + (end.getPss() >> 10) + " MB") + Crash.of(end);
        }

        /** Null if Android doesn't know, or if that was looked at already. */
        static End last() {
            List<ApplicationExitInfo> ends = app.getSystemService(ActivityManager.class).getHistoricalProcessExitReasons(null, 0, 1);
            if (ends.isEmpty() || ends.get(0).getTimestamp() <= kept().getLong("ended", 0)) return null;
            kept().edit().putLong("ended", ends.get(0).getTimestamp()).apply();
            return new End(ends.get(0));
        }
    }

    static boolean samsung() {
        return Build.MANUFACTURER.equalsIgnoreCase("samsung");
    }

    /** Android runs in a window there, and only takes apps from outside the Play Store by adb. */
    static boolean chromebook() {
        return app.getPackageManager().hasSystemFeature("org.chromium.arc") || app.getPackageManager().hasSystemFeature("org.chromium.arc.device_management");
    }

    static PackageInfo version() {
        try {
            return app.getPackageManager().getPackageInfo(app.getPackageName(), 0);
        } catch (PackageManager.NameNotFoundException e) {
            throw new IllegalStateException(e);                 // this app itself is always there
        }
    }

    /** What the phone lets it do right now. Some of that changes from one day to the next, and nothing else tells why it doesn't play then. */
    static String now() {
        PowerManager power = app.getSystemService(PowerManager.class);
        ActivityManager.MemoryInfo memory = new ActivityManager.MemoryInfo();
        ActivityManager apps = app.getSystemService(ActivityManager.class);
        apps.getMemoryInfo(memory);
        LooterService s = LooterService.on;
        return "now: " + (s == null ? "switched off" : LooterService.away ? "turned off" : "switched on")
                + (!Film.needed() ? "" : Film.on == null ? ", may not record the screen" : ", records the screen") + (Brain.ready ? "" : ", Python isn't there") + (power.isIgnoringBatteryOptimizations(app.getPackageName())
                ? "" : ", with battery limits") + (apps.isBackgroundRestricted() ? ", not allowed in the background" : "") + (power.isPowerSaveMode() ? ", power saving" : "")
                + (Build.VERSION.SDK_INT < 29 ? "" : ", heat " + power.getCurrentThermalStatus()) + ", " + (memory.availMem >> 20) + " MB free" + (memory.lowMemory ? ", too few" : "");
    }

    /** What opens Roblox, or brings it back to the front. Null if it isn't there. */
    static Intent roblox() {
        for (String name : new String[] {played, ROBLOX[0], ROBLOX[1]}) {
            Intent i = app.getPackageManager().getLaunchIntentForPackage(name);
            if (i != null) return i.addFlags(Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED);         // like its icon: a game that a link has opened goes on
        }
        return null;
    }

    /** The versions, and what kind of phone this is. */
    static String about() {
        Point s = new Point();
        app.getSystemService(DisplayManager.class).getDisplay(Display.DEFAULT_DISPLAY).getRealSize(s);
        ActivityManager.MemoryInfo memory = new ActivityManager.MemoryInfo();
        app.getSystemService(ActivityManager.class).getMemoryInfo(memory);
        String roblox = "no Roblox";
        for (String name : ROBLOX) {
            try {
                roblox = "Roblox " + app.getPackageManager().getPackageInfo(name, 0).versionName;
                break;
            } catch (PackageManager.NameNotFoundException e) {
                // then maybe the other one
            }
        }
        return "Android app " + version().versionName + ", " + Build.MANUFACTURER + " " + Build.MODEL + ", Android " + Build.VERSION.RELEASE + " (" + Build.VERSION.SDK_INT
                + "), " + Math.max(s.x, s.y) + " x " + Math.min(s.x, s.y) + " at " + app.getResources().getDisplayMetrics().densityDpi + ", " + (memory.totalMem >> 20)
                + " MB, pages of " + (Os.sysconf(OsConstants._SC_PAGESIZE) >> 10) + " KB, " + roblox;
    }
}
