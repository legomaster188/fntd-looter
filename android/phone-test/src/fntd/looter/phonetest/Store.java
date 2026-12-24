package fntd.looter.phonetest;

import android.app.ActivityManager;
import android.content.ContentValues;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.Point;
import android.hardware.display.DisplayManager;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.os.SystemClock;
import android.provider.MediaStore;
import android.view.Display;
import android.view.DisplayCutout;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

/** The pictures and the log. They are in the app's own folder until the tester makes one file of them. */
final class Store {
    private static final long ROOM = 9_400_000;     // Discord takes files up to 10 MB
    private static final int WIDE = 1600;           // pictures are made that wide, except for a few
    private static final double SAME = 2;           // one that only came with time and is that close to the last one shows nothing new
    private static final int MOST = 900;            // no more than so many, so that they don't fill the phone
    private static Store only;

    private final Context app;
    private final File dir, log;
    private long began = SystemClock.elapsedRealtime();
    private int number;
    private int[] last;

    static synchronized Store of(Context c) {
        if (only == null) only = new Store(c.getApplicationContext());
        return only;
    }

    private Store(Context c) {
        app = c;
        dir = new File(c.getFilesDir(), "night");
        log = new File(dir, "log.txt");
        dir.mkdirs();
        number = pictures().size();
    }

    List<File> pictures() {
        File[] all = dir.listFiles((d, name) -> name.endsWith(".webp"));
        List<File> found = new ArrayList<>(all == null ? List.of() : Arrays.asList(all));
        found.sort(null);
        return found;
    }

    long seconds() {
        return (SystemClock.elapsedRealtime() - began) / 1000;
    }

    synchronized void log(String line) {
        String at = String.format(Locale.ROOT, "%7.1f  ", (SystemClock.elapsedRealtime() - began) / 1000.0);
        try (OutputStream s = new FileOutputStream(log, true)) {
            s.write((at + line + "\n").getBytes(StandardCharsets.UTF_8));
        } catch (IOException e) {
            android.util.Log.w("phonetest", line, e);
        }
    }

    /** REC was pressed. What kind of phone that is belongs to it: the macro has to work on many. */
    synchronized void begin(Context c) {
        began = SystemClock.elapsedRealtime();
        last = null;
        Display d = c.getSystemService(DisplayManager.class).getDisplay(Display.DEFAULT_DISPLAY);
        Point size = new Point();
        d.getRealSize(size);
        DisplayCutout hole = d.getCutout();
        ActivityManager.MemoryInfo memory = new ActivityManager.MemoryInfo();
        c.getSystemService(ActivityManager.class).getMemoryInfo(memory);
        log("==== recording, version 1 of the test");
        log("phone: " + Build.MANUFACTURER + " " + Build.MODEL + ", Android " + Build.VERSION.RELEASE + " (" + Build.VERSION.SDK_INT + "), "
                + Build.SUPPORTED_ABIS[0] + ", " + memory.totalMem / 1_000_000 + " MB, " + memory.availMem / 1_000_000 + " MB free");
        log(String.format(Locale.ROOT, "screen: %d x %d, density %d, turned %d, %.0f Hz, hole %s", size.x, size.y,
                c.getResources().getConfiguration().densityDpi, d.getRotation(), d.getRefreshRate(),
                hole == null ? "none" : hole.getSafeInsetLeft() + " " + hole.getSafeInsetTop() + " " + hole.getSafeInsetRight() + " " + hole.getSafeInsetBottom()));
        for (String name : MainActivity.ROBLOX) {
            try {
                PackageInfo p = c.getPackageManager().getPackageInfo(name, 0);
                log("Roblox: " + p.versionName + " (" + name + ")");
            } catch (PackageManager.NameNotFoundException e) {
                // that one isn't there
            }
        }
    }

    synchronized void save(Bitmap img, String why, boolean full, long ms) {
        int[] small = small(img);
        if (number >= MOST || why.equals("time") && last != null && apart(small, last) < SAME) return;
        last = small;
        int w = img.getWidth(), h = img.getHeight(), wide = Math.max(w, h);
        Bitmap out = full || wide <= WIDE ? img : Bitmap.createScaledBitmap(img, w * WIDE / wide, h * WIDE / wide, true);
        String name = String.format(Locale.ROOT, "%04d_%05ds_%s.webp", ++number, seconds(), why);
        try (OutputStream s = new FileOutputStream(new File(dir, name))) {
            out.compress(Bitmap.CompressFormat.WEBP_LOSSY, full ? 90 : 80, s);
        } catch (IOException e) {
            log("could not keep " + name + ": " + e);
            return;
        }
        log(name + "  " + w + " x " + h + ", came after " + ms + " ms, " + img.getColorSpace());
    }

    /** The picture as 32 x 18 grey values, to see whether two show about the same. */
    static int[] small(Bitmap img) {
        int[] p = new int[32 * 18];
        Bitmap.createScaledBitmap(img, 32, 18, true).getPixels(p, 0, 32, 0, 0, 32, 18);
        for (int i = 0; i < p.length; i++) p[i] = ((p[i] >> 16 & 255) * 3 + (p[i] >> 8 & 255) * 6 + (p[i] & 255)) / 10;
        return p;
    }

    static double apart(int[] a, int[] b) {
        double sum = 0;
        for (int i = 0; i < a.length; i++) sum += Math.abs(a[i] - b[i]);
        return sum / a.length;
    }

    /** All of it as one file in Downloads. If it gets too big, some of the pictures that only came with time are left out. */
    synchronized Uri zip() throws IOException {
        List<File> tests = new ArrayList<>(), others = new ArrayList<>();
        long room = ROOM - log.length(), wanted = 0;
        for (File f : pictures()) {
            boolean test = !f.getName().endsWith("_time.webp") && !f.getName().endsWith("_touch.webp");
            (test ? tests : others).add(f);
            if (test) room -= f.length();
            else wanted += f.length();
        }
        List<File> files = new ArrayList<>(tests);
        double share = wanted == 0 ? 1 : Math.max(0, Math.min(1, (double) room / wanted)), due = 0;
        for (File f : others) {
            due += share;
            if (due < 1 && share < 1) continue;
            due -= 1;
            if (room < f.length()) continue;
            room -= f.length();
            files.add(f);
        }
        files.sort(null);
        files.add(0, log);

        SharedPreferences kept = app.getSharedPreferences("kept", Context.MODE_PRIVATE);
        String old = kept.getString("zip", null);
        if (old != null) {
            try {
                app.getContentResolver().delete(Uri.parse(old), null, null);
            } catch (RuntimeException e) {
                // the tester has deleted it already
            }
        }
        ContentValues v = new ContentValues();
        v.put(MediaStore.MediaColumns.DISPLAY_NAME, "looter-phone-test-" + Build.MODEL.replaceAll("[^A-Za-z0-9]+", "-") + ".zip");
        v.put(MediaStore.MediaColumns.MIME_TYPE, "application/zip");
        v.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS);
        v.put(MediaStore.MediaColumns.IS_PENDING, 1);
        Uri uri = app.getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
        if (uri == null) throw new IOException("Downloads can't be written");
        try (ZipOutputStream z = new ZipOutputStream(app.getContentResolver().openOutputStream(uri))) {
            for (File f : files) {
                z.putNextEntry(new ZipEntry(f.getName()));
                try (InputStream in = new FileInputStream(f)) {
                    byte[] part = new byte[1 << 16];
                    for (int n; (n = in.read(part)) > 0; ) z.write(part, 0, n);
                }
                z.closeEntry();
            }
        }
        v.clear();
        v.put(MediaStore.MediaColumns.IS_PENDING, 0);
        app.getContentResolver().update(uri, v, null, null);
        kept.edit().putString("zip", uri.toString()).apply();
        return uri;
    }

    synchronized void forget() {
        for (File f : pictures()) f.delete();
        log.delete();
        number = 0;
        last = null;
    }
}
