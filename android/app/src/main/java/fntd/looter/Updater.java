package fntd.looter;

import android.app.Activity;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.SystemClock;
import android.provider.Settings;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Looks whether there is a newer version of this app, downloads it when you want it, and hands it to Android. That asks you once more, and only takes one that is
 * signed with the same key.
 */
public final class Updater extends BroadcastReceiver {
    static String from = "https://github.com/legomaster188/fntd-looter/releases/download/android/";                // release.py puts these two there:
    private static final String ABOUT = "version.json", APK = "FNTD-Looter-2.apk";
    private static final String MAKER = "android.content.pm.extra.DEVELOPER_VERIFICATION_FAILURE_REASON";        // newer than what this is built with
    private static final int NOT_REGISTERED = 2;                // 0 and 1: the phone couldn't find out
    private static final long AGAIN_MS = 3_600_000, SOONER_MS = 300_000;                                           // sooner if there was no answer
    private static final String THEN = "Your phone will ask whether to install it. The app closes then. Open it again afterwards.";
    private static final ExecutorService work = Executors.newSingleThreadExecutor();

    private static volatile JSONObject newer;                   // what version.json says about it, once there is one
    private static volatile String says = "";
    private static volatile boolean busy;
    private static volatile long next, looked;                  // when it looks again, and when it did the last time
    private static Activity page;                               // while that is in front
    private static Intent question;                             // what Android wants to ask you there, until it has an answer,
    private static int asks;                                    // for which session,
    private static boolean seen;                                // and whether you have seen it
    private static boolean ends;                                // you know that it ends the night

    /** Something went wrong. The text is for the player. */
    private static final class Sorry extends Exception {
        Sorry(String text, Throwable why) {
            super(text, why);
        }
    }

    /** What the page says about it. */
    static String says() {
        return says;
    }

    static boolean canGet() {
        return newer != null && !busy;
    }

    /** The one that is here has just come. */
    static void done() {
        says = "This is version " + App.version().versionName + " now.";
    }

    /** The page has come to the front, or null: it isn't any more. */
    static void on(Activity now) {
        page = now;
        ends = false;
        ask();
        if (now != null) next = Math.min(next, looked + 60_000);                 // whoever opens the page may just have heard of a new one
        look();
    }

    /** Looks for a newer one, but only once an hour. Also while it plays: many never press STOP, they just close the game, and would never hear of it. */
    static void look() {
        long now = SystemClock.elapsedRealtime();
        if (busy || now < next) return;
        next = (looked = now) + AGAIN_MS;
        work.execute(() -> {
            try {
                JSONObject v = told();
                if (v.getLong("code") <= App.version().getLongVersionCode()) {
                    if (newer != null) says = "";
                    newer = null;
                    return;
                }
                if (newer == null) Notes.add("there is a newer version: " + v.getString("name"));
                // Only what is new: else it may be saying what you have to do in the phone's settings, or that the next press ends the night
                if (newer == null || newer.getLong("code") != v.getLong("code")) says = "Version " + v.getString("name") + " is there. " + v.optString("news");
                newer = v;
                LooterService s = LooterService.on;
                if (s != null) s.bar.paint();
            } catch (FileNotFoundException e) {
                Notes.add("nothing is published for phones yet");
            } catch (IOException | JSONException e) {           // no internet, for example. It doesn't matter much, so nobody has to know
                next = SystemClock.elapsedRealtime() + SOONER_MS;
                Notes.add("couldn't look for a newer version: " + e);
            }
        });
    }

    /** What version.json says now. */
    private static JSONObject told() throws IOException, JSONException {
        try (InputStream in = Sender.open(from + ABOUT).getInputStream()) {
            return new JSONObject(new String(all(in), StandardCharsets.UTF_8));
        }
    }

    /** You have pressed Update. */
    static void get(MainActivity here) {
        if (!canGet()) return;
        if (App.chromebook()) {                                 // and what it would download is for phones
            says = "A Chromebook doesn't let an app install its own updates. Download the new FNTD-Looter-2-Chromebook.apk from the place where you got this one, and "
                    + "install it the same way as the first time, with adb install -r.";
            return;
        }
        if (Brain.playing && !ends) {                           // Android closes this app to put the new one in its place
            ends = true;
            says = "It is still playing, and an update ends that night. If you want that, press Update once more.";
            return;
        }
        ends = false;
        if (Brain.playing) Brain.play(false);
        PackageManager android = here.getPackageManager();
        if (question != null && android.getPackageInstaller().getSessionInfo(asks) != null) {
            seen = false;                                       // you have left Android's window without an answer
            ask();
            return;
        }
        if (!android.canRequestPackageInstalls()) {
            says = "Allow FNTD Looter 2 to install apps on the page that has opened. Then come back here and press Update once more."
                    + (App.samsung() ? " Is the switch grey there, or does it say \"Unknown app blocked\"? Then switch off Auto Blocker for the update, under Security and "
                    + "privacy." : " Is the switch grey there? With Family Link a parent has to allow apps from unknown sources first.");
            here.open(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.fromParts("package", here.getPackageName(), null)));
            return;
        }
        busy = true;
        says = "Downloading. " + THEN;                          // now: once Android asks, the page behind that isn't drawn any more
        Context c = here.getApplicationContext();
        work.execute(() -> {
            try {
                download(c);
                says = THEN;
            } catch (Sorry e) {
                says = e.getMessage();
                Notes.add("no update: " + e.getMessage() + " " + e.getCause());
            } finally {
                busy = false;
            }
        });
    }

    private static void download(Context c) throws Sorry {
        JSONObject v;
        try {
            v = newer = told();                                 // there may be an even newer one since it looked
        } catch (IOException | JSONException e) {
            throw new Sorry("The download stopped. Is the phone online? Press Update to try it again.", e);
        }
        PackageInstaller android = c.getPackageManager().getPackageInstaller();
        long size = v.optLong("size");
        int id;
        try {
            for (PackageInstaller.SessionInfo old : android.getMySessions()) android.abandonSession(old.getSessionId());
            PackageInstaller.SessionParams p = new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
            p.setAppPackageName(c.getPackageName());
            p.setSize(size);
            id = android.createSession(p);
        } catch (IOException e) {
            throw new Sorry("There isn't enough room on your phone. The update needs " + size / 500_000 + " MB.", e);
        } catch (RuntimeException e) {
            throw new Sorry("Your phone doesn't let this app install the update: " + e.getMessage(), e);
        }
        boolean given = false;
        try (PackageInstaller.Session s = android.openSession(id)) {
            fill(s, size, v.optString("sha256"));
            s.commit(PendingIntent.getBroadcast(c, 0, new Intent(c, Updater.class), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_MUTABLE).getIntentSender());
            given = true;
        } catch (IOException e) {
            throw new Sorry("The download stopped. Is the phone online? Press Update to try it again.", e);
        } catch (RuntimeException e) {
            throw new Sorry("Your phone doesn't let this app install the update: " + e.getMessage(), e);
        } finally {
            if (!given) android.abandonSession(id);
        }
    }

    /** Puts the APK in there, if it is the right one. */
    private static void fill(PackageInstaller.Session s, long size, String sum) throws IOException, Sorry {
        HttpURLConnection there = Sender.open(from + APK);
        MessageDigest digest;
        try {
            digest = MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);                 // every Android has it
        }
        long got = 0;
        try (InputStream in = there.getInputStream(); OutputStream out = s.openWrite("app", 0, size)) {
            byte[] part = new byte[1 << 16];
            for (int n; got <= size && (n = in.read(part)) >= 0; got += n) {
                digest.update(part, 0, n);
                out.write(part, 0, n);
                says = "Downloading: " + Math.min(100, 100 * (got + n) / Math.max(1, size)) + " %. " + THEN;
            }
            s.fsync(out);
        } finally {
            there.disconnect();
        }
        StringBuilder hex = new StringBuilder();
        for (byte b : digest.digest()) hex.append(String.format("%02x", b));
        if (got != size || !hex.toString().equals(sum)) {
            throw new Sorry("What was downloaded isn't the update that was announced, so it wasn't used. Try it again in a few minutes.", null);
        }
    }

    private static byte[] all(InputStream in) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] part = new byte[4096];
        for (int n; out.size() < 100_000 && (n = in.read(part)) >= 0; ) out.write(part, 0, n);
        return out.toByteArray();
    }

    // ---- what Android says to it
    @Override
    public void onReceive(Context c, Intent i) {
        int status = i.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
        if (status == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            question = i.getParcelableExtra(Intent.EXTRA_INTENT);
            asks = i.getIntExtra(PackageInstaller.EXTRA_SESSION_ID, 0);
            seen = false;
            ask();
            return;
        }
        if (i.getIntExtra(PackageInstaller.EXTRA_SESSION_ID, 0) == asks) question = null;
        String more = String.valueOf(i.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE));
        Notes.add("Android says to the update: " + status + " " + more);
        int maker = i.getIntExtra(MAKER, -1);
        if (maker == NOT_REGISTERED) says = "Your phone only takes updates from makers that are registered with Google, and the maker of this app isn't. The version that you have goes on working.";
        else if (maker >= 0) says = "Your phone couldn't check who made the update. Is it online? Press Update to try it again.";
        else if (status != PackageInstaller.STATUS_SUCCESS) says = why(status, more);
    }

    /** Android's own window belongs to this app's page. It must not come up over the game. */
    private static void ask() {
        if (page == null || question == null || seen || Brain.playing) return;
        seen = true;
        page.startActivity(question);
    }

    private static String why(int status, String more) {
        if (more.contains("unknown source")) {                  // only a Samsung says that, also when you have said yes
            return "Samsung's Auto Blocker has stopped the update. Switch it off in the phone's settings, under Security and privacy, press Update again, and switch it on "
                    + "again afterwards.";
        }
        if (status == PackageInstaller.STATUS_FAILURE_BLOCKED || more.contains("VERIFICATION")) {
            return "Your phone has stopped the update. If that was Play Protect, choose More details and Install anyway. If it has no such button, it doesn't let this one in, and "
                    + "the version that you have goes on working. If it was Samsung's Auto Blocker, switch that off for the update, under Security and privacy.";
        }
        switch (status) {
            case PackageInstaller.STATUS_FAILURE_ABORTED:
                return "The update wasn't installed. Press Update if you want it after all.";
            case PackageInstaller.STATUS_FAILURE_STORAGE:
                return "There isn't enough room on your phone for the update.";
            case PackageInstaller.STATUS_FAILURE_CONFLICT:
                return "The update can't take the place of this version. Delete this app, and install it again from the link that you got it from.";
            default:
                return "The update couldn't be installed: " + more;
        }
    }
}
