package fntd.looter;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.graphics.Path;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.SystemClock;
import android.view.KeyCharacterMap;
import android.view.MotionEvent;

import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.TimeUnit;

/** Taps and swipes, one after the other. Knows which touches of the screen weren't its own: those are the player's. */
final class Fingers {
    static volatile boolean stopped = true;                     // until START, and from STOP on

    private static final long LATE_MS = 2000;                   // so much later than it should be over Android may say so
    private static final long MINE_MS = 60;                     // a touch so shortly before or after its own is its own
    private static final long AWAY_MS = 80;                     // so long it takes until taps go through the bar

    private final LooterService service;
    private final HandlerThread thread = new HandlerThread("fingers");
    private final Handler answers;
    private volatile long from, to;                             // when its own last touch began, and when it was over
    volatile long yours = SystemClock.uptimeMillis();           // when the player has touched the screen last

    Fingers(LooterService service) {
        this.service = service;
        thread.start();
        answers = new Handler(thread.getLooper());
    }

    boolean tap(int x, int y, int ms) {
        Path way = new Path();
        way.moveTo(x, y);
        return touch(way, x, y, ms);
    }

    boolean swipe(int x0, int y0, int x1, int y1, int ms) {
        Path way = new Path();
        way.moveTo(x0, y0);
        way.lineTo(x1, y1);
        return touch(way, x0, y0, ms);
    }

    private synchronized boolean touch(Path way, int x, int y, int ms) {
        if (stopped || service.isHeldUp() || service.bar.held) return false;
        boolean under = service.bar.covers(x, y);
        if (under) {
            service.bar.letThrough(true);
            pause(AWAY_MS);
        }
        BlockingQueue<Boolean> over = new ArrayBlockingQueue<>(1);
        GestureDescription what = new GestureDescription.Builder().addStroke(new GestureDescription.StrokeDescription(way, 0, ms)).build();
        from = SystemClock.uptimeMillis();
        to = Long.MAX_VALUE;
        try {
            if (!service.dispatchGesture(what, new AccessibilityService.GestureResultCallback() {
                @Override
                public void onCompleted(GestureDescription g) {
                    over.offer(true);
                }

                @Override
                public void onCancelled(GestureDescription g) {
                    over.offer(false);
                }
            }, answers)) {
                Notes.add("Android refused a touch");
                return false;
            }
            Boolean went = over.poll(ms + LATE_MS, TimeUnit.MILLISECONDS);
            if (went == null) Notes.add("Android doesn't say what came of a touch");
            else if (!went) yours = SystemClock.uptimeMillis();                         // a finger of the player got in the way
            return went != null && went && yours < from;         // from Android 16 on it is "completed" also when a finger has cut it short
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return false;
        } finally {
            to = SystemClock.uptimeMillis();
            if (under) service.bar.letThrough(false);
        }
    }

    /** Somebody has touched the screen. A finger always comes from a real device, and its own touches never do. */
    void touched(MotionEvent e) {
        long at = e.getEventTime();
        if (e.getDeviceId() != KeyCharacterMap.VIRTUAL_KEYBOARD || at + MINE_MS < from || at - MINE_MS > to) yours = Math.max(yours, at);
    }

    static void pause(long ms) {
        if (ms > 0) SystemClock.sleep(ms);
    }

    void end() {
        thread.quitSafely();
    }
}
