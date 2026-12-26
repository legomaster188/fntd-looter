package fntd.looter;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Python with the macro in it. What the app asks of it goes through a thread of its own, so neither the page nor the bar ever waits for it. */
final class Brain {
    /** What Python gave back, as text, or null if that went wrong. On the main thread. */
    interface Then {
        void got(String text);
    }

    private static final int STACK = 8 << 20;                   // what Python is used to
    private static final ExecutorService calls = Executors.newSingleThreadExecutor(r -> new Thread(null, r, "brain", STACK));
    private static final Handler main = new Handler(Looper.getMainLooper());
    private static volatile PyObject phone;                     // looter/phone.py
    static volatile boolean ready;                              // it is there,
    static volatile String broken;                              // or this is why it can't be
    static volatile boolean playing;

    private Brain() {
    }

    static void start(Context c) {
        calls.execute(() -> {
            App.kept().edit().putBoolean("loading", true).commit();                      // at once: it has to be there after a crash
            try {
                if (!Python.isStarted()) Python.start(new AndroidPlatform(c));
                PyObject module = Python.getInstance().getModule("looter.phone");
                module.callAttr("begin", new Bridge(), App.about());
                phone = module;
                ready = true;
            } catch (Throwable e) {                             // also what isn't an Exception: a library that can't be loaded here
                broken = String.valueOf(e.getMessage());
                Notes.add("Python doesn't run on this phone: " + Log.getStackTraceString(e));
            }
            App.kept().edit().putBoolean("loading", false).apply();
            LooterService s = LooterService.on;
            if (s != null) s.bar.paint();
        });
    }

    /** It isn't started at all this time. */
    static void leave(String why) {
        broken = why;
        App.kept().edit().putBoolean("loading", false).apply();
    }

    /** Calls that function of looter/phone.py. */
    static void ask(Then then, String what, Object... with) {
        calls.execute(() -> call(then, what, with));
    }

    /** The same for something that can take a while: START and the page don't wait for it. */
    static void askAside(Then then, String what, Object... with) {
        new Thread(null, () -> call(then, what, with), what, STACK).start();
    }

    private static void call(Then then, String what, Object... with) {
        String got = null;
        try {
            if (phone != null) got = String.valueOf(phone.callAttr(what, with));
        } catch (Throwable e) {
            Notes.add(what + " went wrong: " + Log.getStackTraceString(e));
        }
        String text = got;
        if (then != null) main.post(() -> then.got(text));
    }

    /** START and STOP. */
    static void play(boolean on) {
        Fingers.stopped = !on;                                  // STOP counts at once, also in the middle of a step
        App.kept().edit().putBoolean("playing", on).putLong("closed", 0).apply();
        ask(null, "play", on);
    }
}
