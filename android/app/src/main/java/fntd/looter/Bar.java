package fntd.looter;

import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.KeyCharacterMap;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/**
 * The small bar over the game, with START or STOP and what the macro is doing. It stays where the macro has nothing to read: at the right edge, between
 * the game's buttons there. While something else is in front only a dot of it is left, because phones pause apps that show nothing at all. While it
 * doesn't play there is also a button that turns the app off, see turn() in LooterService.
 */
final class Bar {
    static final String NAME = "FNTD Looter bar";
    private static final double TOP = 0.12, LOW = 0.74, WIDE = 0.105;                  // see PHONE in looter/layout.py
    private static final long BUSY_MS = 1000;                                          // so late the main thread may be
    private static final long READ_MS = 5000;                                          // so long it says how to turn it on again
    private static final int BACK = 0xE61B1D20, GO = 0xFF1677E6, END = 0xFF3A3F45, DIM = 0xFFB4BAC0;       // no red: a path can be red

    private final LooterService service;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final WindowManager windows;
    private final WindowManager.LayoutParams at;
    private final FrameLayout root;
    private final LinearLayout box;
    private final TextView press, off, says;
    private final int slop;
    private volatile Rect covers = new Rect();
    private Rect game = new Rect();                             // where its window is
    volatile boolean held;                                      // the player's finger is on it: up to Android 14 a tap would take that away
    private boolean there, stays, playing, awake, dragged, gone;
    private String text = "";
    private float height, touchY, touchAt;                      // height: how far down it is, as a part of the way it can go
    private boolean through;                                    // taps go through it to the game
    private boolean leaves;                                     // it was turned off, and is only still there to say so
    private boolean up, refused;                                // Android has let its window up, or didn't

    Bar(LooterService service) {
        this.service = service;
        windows = service.getSystemService(WindowManager.class);
        slop = ViewConfiguration.get(service).getScaledTouchSlop();
        height = App.kept().getFloat("bar", 0.1f);

        TextView handle = text(10);
        handle.setText("\u2022\u2022\u2022");
        press = text(14);
        press.setTypeface(Typeface.DEFAULT_BOLD);
        press.setTextColor(Color.WHITE);
        press.setMinHeight(dp(44));
        off = text(12);
        off.setText("Turn off");
        off.setMinHeight(dp(34));
        says = text(11);
        says.setMaxLines(3);
        says.setPadding(0, dp(4), 0, 0);
        box = new LinearLayout(service);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setBackground(plate(BACK, 10));
        box.setPadding(dp(5), 0, dp(5), dp(6));
        for (View v : new View[] {handle, press, off, says}) box.addView(v, new LinearLayout.LayoutParams(-1, -2));
        root = new FrameLayout(service);
        root.addView(box, new FrameLayout.LayoutParams(-1, -2));
        root.setOnTouchListener((v, e) -> touch(e));
        root.addOnLayoutChangeListener((v, l, t, r, b, l0, t0, r0, b0) -> {
            moved();
            if (b - t != b0 - t0) main.post(this::place);       // with more lines it may have to begin higher up
        });

        at = new WindowManager.LayoutParams(1, 1, WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY, 0, PixelFormat.TRANSLUCENT);
        at.setTitle(NAME);
        at.gravity = Gravity.TOP | Gravity.LEFT;
        at.layoutInDisplayCutoutMode = Build.VERSION.SDK_INT < 30 ? WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
                : WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS;
        if (Build.VERSION.SDK_INT >= 30) at.setFitInsetsTypes(0);
        comesUp();
        show("", Brain.playing);
        place();
    }

    private TextView text(int size) {
        TextView t = new TextView(service);
        t.setTextSize(TypedValue.COMPLEX_UNIT_DIP, size);       // it has to fit, whatever the size of the phone's texts
        t.setTextColor(DIM);
        t.setGravity(Gravity.CENTER);
        return t;
    }

    private GradientDrawable plate(int colour, int round) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(colour);
        d.setCornerRadius(dp(round));
        return d;
    }

    private int dp(int n) {
        return Math.round(n * service.getResources().getDisplayMetrics().density);
    }

    // ---- where it is
    /** Puts it where it belongs, with what it can do now. No window of the service may ever be as large as the screen, not even an invisible one: OnePlus,
     *  OPPO and realme phones take one that covers 95 % of it for a fraud, and switch the service off 2 seconds later. */
    void place() {
        place(false);
    }

    /** anew: it is taken off and comes up there. A window that only gets another place glides to it, right across the game. */
    private void place(boolean anew) {
        if (gone) return;
        box.setVisibility(there ? View.VISIBLE : View.GONE);
        held &= there && !anew;                                 // nobody may say when the finger leaves the screen then
        at.width = there ? (int) Math.min(dp(84), WIDE * Math.max(game.width(), game.height())) : 1;
        at.height = there ? WindowManager.LayoutParams.WRAP_CONTENT : 1;
        root.measure(View.MeasureSpec.makeMeasureSpec(at.width, View.MeasureSpec.EXACTLY), View.MeasureSpec.UNSPECIFIED);        // for room()
        at.x = there ? game.right - at.width : 0;
        at.y = there ? game.top + (int) (game.height() * TOP + height * room()) : 0;
        at.flags = WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL
                | WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN
                | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS | ((there || stays) && awake && Brain.broken == null ? WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON : 0)
                | WindowManager.LayoutParams.FLAG_SPLIT_TOUCH            // else it gets no finger while another one is on the game, up to Android 15
                | (there ? 0 : WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE);
        if (through) at.flags |= WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE;
        if (anew && up) {
            windows.removeViewImmediate(root);
            up = false;
        }
        if (up) windows.updateViewLayout(root, at);
        else comesUp();
        moved();
    }

    /** Android refuses that while it switches the service off, and only tells the service so a moment later. If it stays on after all, the next look tries again. */
    private void comesUp() {
        try {
            windows.addView(root, at);
            up = true;
        } catch (WindowManager.BadTokenException e) {
            if (!refused) Notes.add("Android doesn't let its bar up");
            refused = true;
        }
    }

    /** How far down it can go. */
    private float room() {
        return Math.max(0, (float) (game.height() * (LOW - TOP)) - Math.max(root.getMeasuredHeight(), dp(70)));
    }

    private void moved() {
        covers = there && up ? new Rect(at.x, at.y, at.x + root.getWidth(), at.y + root.getHeight()) : new Rect();
    }

    /** Whether it is on top of the game there. From any thread, like the next one. */
    boolean covers(int x, int y) {
        return covers.contains(x, y);
    }

    /** Lets taps go through to what is below it, or no longer. False if the main thread was too busy for that: then a tap would press STOP. */
    boolean letThrough(boolean on) {
        CountDownLatch done = new CountDownLatch(1);
        main.post(() -> {
            through = on;
            place();
            main.post(done::countDown);                         // its turn comes after Android has passed that on
        });
        try {
            return !on || done.await(BUSY_MS, TimeUnit.MILLISECONDS);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return false;
        }
    }

    /** The player's finger. On the bar it presses the button, or moves the bar up and down, wherever it takes hold of it. */
    private boolean touch(MotionEvent e) {
        switch (e.getActionMasked()) {
            case MotionEvent.ACTION_OUTSIDE:
                service.fingers.touched(e);
                return false;
            case MotionEvent.ACTION_DOWN:
                held = true;
                dragged = through && e.getDeviceId() == KeyCharacterMap.VIRTUAL_KEYBOARD;       // on a slow phone it still gets the app's own tap: that is no press
                touchY = e.getRawY();
                touchAt = height;
                return true;
            case MotionEvent.ACTION_MOVE:
                dragged |= Math.abs(e.getRawY() - touchY) > slop;
                if (dragged && room() > 0) {
                    height = Math.max(0, Math.min(1, touchAt + (e.getRawY() - touchY) / room()));
                    place();
                }
                return true;
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_CANCEL:                     // Android has taken the finger away
                held = false;
                if (dragged) App.kept().edit().putFloat("bar", height).apply();
                else if (e.getActionMasked() == MotionEvent.ACTION_UP && on(press, e)) pressed();
                else if (e.getActionMasked() == MotionEvent.ACTION_UP && on(off, e)) service.turn(false);
                return true;
            default:
                return true;
        }
    }

    private static boolean on(View button, MotionEvent e) {
        return button.getVisibility() == View.VISIBLE && e.getY() >= button.getTop() && e.getY() < button.getBottom();
    }

    // ---- what it shows
    /** Whether the game is in front, and where its window is. The size of the screen won't do for that: Android 12 can go on telling an app the one from
     *  before the phone was turned. stays: whether the screen stays on all the same, because it is about to open the game again. */
    void there(boolean now, Rect at, boolean stays) {
        if (up && now == there && stays == this.stays && (!now || at.equals(game))) return;
        boolean anew = now || there;                            // else only the screen may go off now, or no longer
        there = now;
        this.stays = stays;
        if (now) game = at;
        place(anew);
    }

    /** From any thread, like the next one. */
    void show(String text, boolean plays) {
        main.post(() -> {
            this.text = text;
            playing = plays;
            paint();
        });
    }

    void paint() {
        main.post(() -> {
            press.setText(playing ? "STOP" : "START");
            press.setBackground(plate(playing ? END : GO, 8));
            press.setVisibility(Brain.broken == null && !leaves ? View.VISIBLE : View.GONE);
            press.setAlpha(Brain.ready ? 1 : 0.5f);
            off.setVisibility(playing || leaves ? View.GONE : View.VISIBLE);
            says.setText(leaves ? "Off now. Open the app to turn it on" : Brain.broken != null ? "This phone can't run it yet" : !Brain.ready ? "Loading"
                    : !playing && Film.why != null ? Film.why : playing || !Updater.canGet() ? text : "Update: see the app");
            says.setVisibility(says.getText().length() > 0 ? View.VISIBLE : View.GONE);
        });
    }

    /** It was turned off or on again. On the main thread, like there(). */
    void turned(boolean on) {
        leaves = !on;
        main.removeCallbacks(leave);
        if (leaves) main.postDelayed(leave, READ_MS);
        paint();
    }

    private final Runnable leave = () -> there(false, null, false);

    void awake(boolean on) {
        main.post(() -> {
            awake = on;
            place();
        });
    }

    private void pressed() {
        if (!Brain.ready) return;
        if (!playing && Film.needed() && Film.on == null) {     // it plays as soon as that is allowed
            Film.ask(service);
            return;
        }
        show("", !playing);                                     // the finger is there now. First this: Python says only once what it does
        Brain.play(!playing);
    }

    void gone() {
        gone = true;
        main.removeCallbacksAndMessages(null);
        if (up) windows.removeView(root);
    }
}
