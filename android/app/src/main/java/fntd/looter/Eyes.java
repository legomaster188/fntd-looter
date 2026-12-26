package fntd.looter;

import android.accessibilityservice.AccessibilityService;
import android.annotation.TargetApi;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.ColorSpace;
import android.graphics.Rect;
import android.hardware.HardwareBuffer;
import android.media.Image;
import android.os.SystemClock;
import android.view.Display;

import java.nio.ByteBuffer;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

/** Takes pictures of the game. */
final class Eyes {
    private static final long APART_MS = 340;                   // Android refuses more than three a second
    private static final long AGAIN_MS = 40;                    // when it does, it is asked again so soon,
    private static final long WAIT_MS = 2500;                   // and for so long in all

    private final LooterService service;
    private final ExecutorService hands = Executors.newSingleThreadExecutor();          // where Android hands them over
    private final Set<String> said = new HashSet<>();
    private long asked;
    volatile long seen;                                         // when the last one was taken
    private byte[] pixels = new byte[0];

    Eyes(LooterService service) {
        this.service = service;
    }

    synchronized Shot picture() {
        long end = SystemClock.uptimeMillis() + WAIT_MS;
        do {
            if (!service.settled()) return null;
            Fingers.pause(asked + APART_MS - SystemClock.uptimeMillis());
            asked = SystemClock.uptimeMillis();
            Object got = Film.needed() ? film() : take();
            if (got instanceof Shot) return (Shot) got;
            if (!got.equals(AccessibilityService.ERROR_TAKE_SCREENSHOT_INTERVAL_TIME_SHORT)) {
                sayOnce("no picture: " + got);
                return null;
            }
            asked += AGAIN_MS - APART_MS;
        } while (SystemClock.uptimeMillis() < end);
        sayOnce("Android gives no pictures for a while");
        return null;
    }

    /** The picture, or the number or a text that says why there is none. */
    @TargetApi(31)
    private Object take() {
        BlockingQueue<Object> answer = new ArrayBlockingQueue<>(1);
        Screen before = service.look();
        service.takeScreenshot(Display.DEFAULT_DISPLAY, hands, new AccessibilityService.TakeScreenshotCallback() {
            @Override
            public void onSuccess(AccessibilityService.ScreenshotResult r) {
                try (HardwareBuffer b = r.getHardwareBuffer()) {
                    answer.add(read(Bitmap.wrapHardwareBuffer(b, r.getColorSpace()), r.getTimestamp(), before));
                } catch (RuntimeException | OutOfMemoryError e) {
                    answer.add(e.toString());
                }
            }

            @Override
            public void onFailure(int error) {
                answer.add(error);
            }
        });
        try {
            Object got = answer.poll(WAIT_MS, TimeUnit.MILLISECONDS);
            return got == null ? "Android didn't answer" : got;
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return "interrupted";
        }
    }

    private Object read(Bitmap hard, long at, Screen before) {
        if (hard == null) return "Android gave an empty one";
        Bitmap img = hard.copy(Bitmap.Config.ARGB_8888, false);
        sayOnce("pictures: " + hard.getWidth() + " x " + hard.getHeight() + ", " + hard.getColorSpace());
        hard.recycle();
        if (img == null) return "too little memory for one";
        if (img.getColorSpace() != null && !img.getColorSpace().isSrgb()) {             // the macro knows the colours as they are on a PC
            Bitmap other = Bitmap.createBitmap(img.getWidth(), img.getHeight(), Bitmap.Config.ARGB_8888, false, ColorSpace.get(ColorSpace.Named.SRGB));
            new Canvas(other).drawBitmap(img, 0, 0, null);
            img.recycle();
            img = other;
        }
        Rect game = new Rect(before.at);                        // beside another app it doesn't have the whole screen
        if (!before.there() || !game.intersect(0, 0, img.getWidth(), img.getHeight())) return "the game isn't on it";
        if (game.width() != img.getWidth() || game.height() != img.getHeight()) {
            Bitmap whole = img;
            img = Bitmap.createBitmap(whole, game.left, game.top, game.width(), game.height());
            whole.recycle();
        }
        if (pixels.length < img.getByteCount()) pixels = new byte[img.getByteCount()];
        img.copyPixelsToBuffer(ByteBuffer.wrap(pixels));
        int row = img.getRowBytes();
        img.recycle();
        return shot(game, row, at, before);
    }

    private Shot shot(Rect game, int row, long at, Screen before) {
        Screen after = service.look();
        seen = at;
        return new Shot(pixels, game.width(), game.height(), row, game.left, game.top, (int) (SystemClock.uptimeMillis() - at),
                before.over != null && before.over.equals(after.over) ? before.over : null);
    }

    /** The same where the screen is recorded. */
    private Object film() {
        Film film = Film.on;
        if (film == null) return "it may not record the screen";
        Screen before = service.look();
        return film.picture((all, at) -> read(all, at, before));
    }

    private Object read(Image all, long at, Screen before) {
        sayOnce("pictures: " + all.getWidth() + " x " + all.getHeight() + ", recorded");
        Rect game = new Rect(before.at);
        if (!before.there() || !game.intersect(0, 0, all.getWidth(), all.getHeight())) return "the game isn't on it";
        int row = all.getPlanes()[0].getRowStride();
        ByteBuffer from = all.getPlanes()[0].getBuffer();
        if (pixels.length < row * game.height()) pixels = new byte[row * game.height()];
        from.position(row * game.top + 4 * game.left);
        from.get(pixels, 0, row * (game.height() - 1) + 4 * game.width());      // the last line can be shorter
        return shot(game, row, at, before);
    }

    private void sayOnce(String text) {
        synchronized (said) {
            if (said.add(text)) Notes.add(text);
        }
    }

    void end() {
        hands.shutdown();
    }
}
