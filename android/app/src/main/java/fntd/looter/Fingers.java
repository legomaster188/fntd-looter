package fntd.looter;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.graphics.Path;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.SystemClock;
import android.view.MotionEvent;

import java.util.Queue;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.TimeUnit;

/** Taps and swipes, one after the other. Knows which touches of the screen weren't its own: those are the player's. */
final class Fingers {
    static volatile boolean stopped = true;                     // until START, and from STOP on

    private static final long LATE_MS = 2000;                   // so much later than it should be over Android may say so
    private static final long MINE_MS = 60;                     // a touch so shortly before or after its own is its own
    private static final long AWAY_MS = 80;                     // so long it takes until taps go through the bar
    private static final long OLD_MS = 10_000;                  // so long it remembers its own touches: a busy phone tells late of them
    private static final float BACK = 0.25f;                    // so much of its way out the finger goes back while it walks
    private static final int WAITS_MS = Build.VERSION.SDK_INT < 30 ? 70 : 0;                    // up to Android 10 the game hears only every tenth of a second
    //                                                             where the finger is, so there you start to walk so much later

    private static final class Mine {
        final long from = SystemClock.uptimeMillis();
        volatile long to = Long.MAX_VALUE;                      // when it was over
    }

    private final LooterService service;
    private final HandlerThread thread = new HandlerThread("fingers");
    private final Handler answers;
    private final Queue<Mine> mine = new ConcurrentLinkedQueue<>();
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

    /** Walks: holds Roblox's thumbstick, which is wherever a touch on the left begins. The finger goes from there to the second place in a tenth of a
     *  second and stays about there. In a gesture it moves at the same speed all the time, so there it goes a bit back and out again until the time
     *  is up: to the stick all of that is as far out as it gets, and always the same way. */
    boolean walk(int x0, int y0, int x1, int y1, int asked) {
        int ms = asked + WAITS_MS;
        Path way = new Path();
        way.moveTo(x0, y0);
        way.lineTo(x1, y1);
        for (int turns = Math.round((ms / 100f - 1) / BACK), i = 1; i <= turns; i++) {
            float out = i % 2 == 0 ? 1 : 1 - BACK;
            way.lineTo(x0 + (x1 - x0) * out, y0 + (y1 - y0) * out);
        }
        return touch(way, x0, y0, ms);
    }

    private synchronized boolean touch(Path way, int x, int y, int ms) {
        if (stopped || service.isHeldUp() || service.bar.held) return false;
        boolean under = service.bar.covers(x, y);
        if (under) {
            boolean away = service.bar.letThrough(true);
            pause(AWAY_MS);
            if (!away || service.look().covered(x, y) || stopped || service.bar.held) {         // another app has come up just now, or your finger was quicker
                service.bar.letThrough(false);
                return false;
            }
        }
        BlockingQueue<Boolean> over = new ArrayBlockingQueue<>(1);
        GestureDescription what = new GestureDescription.Builder().addStroke(new GestureDescription.StrokeDescription(way, 0, ms)).build();
        Mine now = new Mine();
        mine.removeIf(one -> one.to < now.from - OLD_MS);
        mine.add(now);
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
            return went != null && went && yours < now.from;         // from Android 16 on it is "completed" also when a finger has cut it short
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return false;
        } finally {
            now.to = SystemClock.uptimeMillis();
            if (under) service.bar.letThrough(false);
        }
    }

    /** Somebody has touched the screen. A finger always comes from a real device, and its own touches never do: those have the number 0 up to Android 11,
     *  and -1 since then. */
    void touched(MotionEvent e) {
        long at = e.getEventTime();
        if (e.getDeviceId() <= 0) for (Mine one : mine) if (at + MINE_MS >= one.from && at - MINE_MS <= one.to) return;
        yours = Math.max(yours, at);
    }

    static void pause(long ms) {
        if (ms > 0) SystemClock.sleep(ms);
    }

    void end() {
        thread.quitSafely();
    }
}
