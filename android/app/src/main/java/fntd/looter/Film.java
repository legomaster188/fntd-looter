package fntd.looter;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.graphics.PixelFormat;
import android.graphics.Point;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.Looper;
import android.os.SystemClock;
import android.view.Display;

/** What is on the screen, for Android 9 to 11: those give an app no pictures of it, or one a second at most. There it records the screen, and the player has to
 *  allow that. Android draws whatever changes into this, and only the newest picture stays. */
final class Film {
    /** What is done with a picture. It can't go away meanwhile. */
    interface Reads {
        Object from(Image picture, long at);
    }

    private static final int ROOM = 3;                          // the newest picture, and two that Android needs to hand over the next one
    private static final long NEW_MS = 120;                     // nothing is drawn while nothing changes, so after that the last picture is how it looks now
    private static final long FIRST_MS = 2500;                  // but one has to come
    private static final long TWICE_MS = 2000;                  // a second press on START meanwhile is the same one
    static long rest = 10_000;                                  // when nobody wants a picture for so long, nothing is drawn. That costs power

    static volatile Film on;                                    // while it may record
    static volatile String why;                                 // what the bar says when it needs to be allowed first
    private static long question = -TWICE_MS;                   // when that was asked last

    private final LooterService service;
    private final MediaProjection allowed;
    private final HandlerThread thread = new HandlerThread("film");
    private final Handler hands;
    private ImageReader reader;                                 // from here on: only while it is synchronized
    private VirtualDisplay screen;
    private Image newest;
    private long drawnAt, wanted;

    private Film(LooterService service, MediaProjection allowed) {
        this.service = service;
        this.allowed = allowed;
        thread.start();
        hands = new Handler(thread.getLooper());
        allowed.registerCallback(new MediaProjection.Callback() {
            @Override
            public void onStop() {
                stopped();
            }
        }, new Handler(Looper.getMainLooper()));
    }

    static boolean needed() {
        return Build.VERSION.SDK_INT < 31;
    }

    /** Asks the player, and then it plays. On the main thread, like the next ones. */
    static void ask(Context from) {
        long now = SystemClock.uptimeMillis();
        if (now - question < TWICE_MS) return;
        question = now;
        from.startActivity(new Intent(from, Allow.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_NO_ANIMATION));
    }

    static void answered(int result, Intent data) {
        LooterService s = LooterService.on;
        question = -TWICE_MS;
        if (s == null || LooterService.away) return;
        MediaProjection allowed = null;
        try {
            if (result == Activity.RESULT_OK && data != null) allowed = s.getSystemService(MediaProjectionManager.class).getMediaProjection(result, data);
        } catch (RuntimeException e) {
            Notes.add("it can't record the screen: " + e);
        }
        if (on != null) on.end();
        Notes.add(allowed == null ? "it may not record the screen" : "it may record the screen");
        why = allowed == null ? "It needs your OK to see the game" : null;
        if (allowed != null) {
            on = new Film(s, allowed);
            Brain.play(true);
        }
        s.bar.show("", allowed != null);
    }

    /** The player has stopped it, or records something with another app. Android only lets one of them do that. */
    private void stopped() {
        if (on != this) return;
        end();
        Notes.add("something else has stopped the recording of the screen");
        why = "It needs your OK to see the game";
        if (Brain.playing) Brain.play(false);
        service.bar.show("", false);
    }

    void end() {
        if (on == this) on = null;
        synchronized (this) {
            pause();
        }
        allowed.stop();
        thread.quitSafely();
    }

    private void pause() {
        if (screen != null) screen.release();
        if (newest != null) newest.close();
        if (reader != null) reader.close();
        screen = null;
        newest = null;
        reader = null;
    }

    /** From time to time. */
    synchronized void look() {
        if (reader != null && SystemClock.uptimeMillis() - wanted > rest) pause();
    }

    /** Reads what the screen shows now, or says why that isn't possible. */
    synchronized Object picture(Reads reads) {
        wanted = SystemClock.uptimeMillis();
        long from = wanted;
        Point size = new Point();
        service.getSystemService(DisplayManager.class).getDisplay(Display.DEFAULT_DISPLAY).getRealSize(size);
        try {
            if (reader == null || reader.getWidth() != size.x || reader.getHeight() != size.y) begin(size);
            for (long left = 1; left > 0 && (newest == null || drawnAt < from); ) {
                left = from + (newest == null ? FIRST_MS : NEW_MS) - SystemClock.uptimeMillis();
                if (left > 0) wait(left);
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return "interrupted";
        } catch (RuntimeException e) {                          // it was stopped at this moment
            return e.toString();
        }
        return newest == null ? "Android has drawn none" : reads.from(newest, drawnAt < from ? SystemClock.uptimeMillis() : drawnAt);
    }

    private void begin(Point size) {
        pause();
        reader = ImageReader.newInstance(size.x, size.y, PixelFormat.RGBA_8888, ROOM);
        reader.setOnImageAvailableListener(this::drawn, hands);
        screen = allowed.createVirtualDisplay("FNTD Looter 2", size.x, size.y, service.getResources().getDisplayMetrics().densityDpi,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, reader.getSurface(), null, null);
    }

    private synchronized void drawn(ImageReader by) {
        if (by != reader) return;                               // the one before it was turned
        Image next = by.acquireLatestImage();
        if (next == null) return;
        if (newest != null) newest.close();
        newest = next;
        long now = SystemClock.uptimeMillis(), at = next.getTimestamp() / 1_000_000;                    // the clock of some phones is another one
        drawnAt = at <= now && at > now - 1000 ? at : now;
        notifyAll();
    }
}
