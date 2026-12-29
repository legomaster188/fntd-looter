package fntd.looter;

import android.app.ApplicationExitInfo;
import android.content.Intent;
import android.content.pm.PackageInstaller;
import android.graphics.Bitmap;
import android.graphics.ColorSpace;
import android.graphics.Rect;
import android.os.Looper;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.widget.Switch;
import android.widget.TextView;

import com.chaquo.python.Python;
import com.sun.net.httpserver.HttpServer;

import org.json.JSONObject;
import org.json.JSONTokener;

import java.io.File;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;
import java.util.function.BooleanSupplier;

import sim.Phone;

/** The app's own code on a pretend phone (android.txt). One check a run, because the app is only there once. test_phone_java.py runs them. */
public final class Check {
    static final String GAME = "com.roblox.client", OTHER = "com.discord";
    static final List<String> asked = new CopyOnWriteArrayList<>();             // what Java asked of Python
    static final CountDownLatch loaded = new CountDownLatch(1);
    static volatile CountDownLatch sending;                                     // with a bad connection: until it gives up a report
    static volatile Object went = false;                                        // and what comes of it
    static JSONObject settings;
    static int endless;
    static boolean runs;                                        // what Python says about that
    static Bridge bridge;
    static Page page;

    public static void main(String[] a) throws Exception {
        Phone.files = new File(a[1]);
        settings = new JSONObject(Files.readString(new File(a[1], "settings.json").toPath()));
        Python.module = Check::python;
        Sender.to = Updater.from = "http://127.0.0.1:9/";                       // nothing here goes out
        Thread.setDefaultUncaughtExceptionHandler((thread, mistake) -> Phone.crash = mistake);              // on any thread, that is the end of the app
        try {
            Check.class.getDeclaredMethod(a[0]).invoke(null);
            must(Phone.crash == null, "the app crashed: " + Phone.crash);
            System.out.println("ok");
        } catch (java.lang.reflect.InvocationTargetException | AssertionError e) {
            (e instanceof AssertionError ? e : e.getCause()).printStackTrace(System.out);
            System.out.println("asked: " + asked + "\ndid: " + Phone.did + "\nopened: " + Phone.opened.stream().map(i -> i.action).toList() + "\nlog:\n" + log());
        }
        System.exit(0);
    }

    /** In place of looter/phone.py. */
    static Object python(String what, Object[] with) throws Exception {
        if (what.equals("begin")) {
            bridge = (Bridge) with[0];
            if (Boolean.getBoolean("slow")) loaded.await();
            return null;
        }
        if (what.equals("nothing")) return null;                                // see quiet()
        asked.add(what + " " + Arrays.toString(with));
        switch (what) {
            case "play" -> bridge.show((Boolean) with[0] ? "Wave 1 of 15" : "", (Boolean) with[0]);
            case "state" -> {
                return "{\"running\": " + runs + ", \"text\": \"\", \"todo\": \"Can't see the money. Move it away.\", \"wins\": 3, \"losses\": 1, \"runs\": " + endless + ", \"best_wave\": 151, \"night\": \"Game 1, Night 1 on Easy\"}";
            }
            case "change" -> settings.put((String) with[0], new JSONTokener((String) with[1]).nextValue());
            case "report" -> {
                if (fails) throw new IllegalStateException("ValueError: too many values to unpack");
                if (sending == null) return true;
                sending.await();
                return went;
            }
            default -> {
            }
        }
        return what.equals("play") ? with[0] : settings.toString();
    }

    // ---- what a player does
    static void main(Runnable r) {
        Looper.getMainLooper().run(r);
        must(Phone.crash == null, "the app crashed: " + Phone.crash);
    }

    static void open() {
        main(() -> new App().onCreate());
    }

    static void on() {
        main(() -> new LooterService().connect());
    }

    static void page() {
        page(new MainActivity());
    }

    static void page(Page which) {
        page = which;
        main(page::open);
    }

    /** All of it, until it can play. */
    static void ready() {
        open();
        on();
        until("Python is there", () -> Brain.ready);
        Phone.front(GAME);
        until("the bar is there", () -> bar() != null && bar().width() > 10);
        until("the app before it is out of sight", () -> LooterService.on.settled());
        drawn();
    }

    interface Is {
        boolean so() throws Exception;
    }

    static void must(boolean ok, String otherwise) {
        if (!ok) throw new AssertionError(otherwise);
    }

    static void until(String what, Is is) {
        long end = System.nanoTime() + 20_000_000_000L;                         // the PC may be busy
        try {
            while (!is.so()) {
                must(Phone.crash == null, "the app crashed: " + Phone.crash);
                must(System.nanoTime() < end, "never came: " + what);
                Phone.sleep(5);
            }
        } catch (RuntimeException e) {
            throw e;
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    /** A picture, as soon as it gets one: it may have to notice first that the game is in front, and then the app before that has to be out of sight. */
    static Shot shot() {
        Shot[] it = new Shot[1];
        until("a picture", () -> (it[0] = bridge.picture()) != null);
        return it[0];
    }

    /** Whether that touch goes through. When the PC has held the app up it has to see first what is there now, so it may try again. */
    static boolean goes(BooleanSupplier touch) {
        for (int i = 0; i < 5; i++) {
            if (touch.getAsBoolean()) return true;
            shot();
        }
        return false;
    }

    /** Until the bar is as it will stay: a moment after a new text it gets another height, and with that maybe another place. */
    static void drawn() {
        until("the bar is drawn", () -> Looper.getMainLooper().idle());
    }

    /** Time for something that must not happen. What has begun by then is over afterwards, however busy the PC is: on the main thread, and in Python. */
    static void quiet(long ms) {
        Phone.sleep(ms);
        main(() -> { });
        CountDownLatch over = new CountDownLatch(1);
        Brain.ask(text -> over.countDown(), "nothing");
        until("all of it is over", () -> over.getCount() == 0);
    }

    /** The phone has other things to do for so long. The app's main thread waits. */
    static void busy(long ms) {
        new android.os.Handler(Looper.getMainLooper()).post(() -> Phone.sleep(ms));
    }

    static String log() {
        return Notes.end(100_000);
    }

    /** The bar's. There is none for a moment while it is taken to another place. */
    static Phone.Window window() {
        for (int i = 0; i < 20; i++) {
            for (Phone.Window w : Phone.windows) if (Bar.NAME.equals(w.title)) return w;
            Phone.sleep(1);
        }
        return null;
    }

    static Rect bar() {
        return window() == null ? null : window().place();
    }

    /** The text with these words in it that can be seen there, or null. */
    static TextView see(View in, String words) {
        if (in.getVisibility() != View.VISIBLE) return null;
        if (in instanceof TextView t && t.text.toString().contains(words)) return t;
        if (in instanceof ViewGroup g) for (View v : g.kids) if (see(v, words) != null) return see(v, words);
        return null;
    }

    /** The button that says exactly that, or null. */
    static TextView button(View in, String text) {
        if (in.getVisibility() != View.VISIBLE) return null;
        if (in instanceof TextView t && t.text.toString().equals(text)) return t;
        if (in instanceof ViewGroup g) for (View v : g.kids) if (button(v, text) != null) return button(v, text);
        return null;
    }

    /** Until the page shows that, and the main thread has put the rest of it there, too. */
    static void shows(String words) {
        until(words, () -> see(page.root, words) != null);
        main(() -> {
        });
    }

    static void press(String button) {
        TextView t = button(page.root, button);
        must(t != null, "there is no " + button + " on the page");
        main(t::performClick);
    }

    static void bar(String button) {
        until("the bar", () -> bar().width() > 10);
        TextView t = button(window().root, button);
        must(t != null, "there is no " + button + " on the bar");
        Phone.finger(bar().left + 20, bar().top + t.top + t.high / 2f);
    }

    // ---- the bar
    static void theBar() {
        open();
        on();
        Phone.front(OTHER);
        until("only a dot while something else is in front", () -> bar().width() <= 1 && bar().height() <= 1);
        Phone.front(GAME);
        until("the bar", () -> bar().width() > 10);
        must(see(window().root, "Loading") != null, "it says that Python is loading");
        bar("START");
        Phone.sleep(100);
        drawn();
        must(Fingers.stopped && see(window().root, "STOP") == null, "nothing can be started yet");
        must(App.kept().getBoolean("loading", false), "if it crashes now, it leaves Python out the next time");
        loaded.countDown();
        until("ready", () -> see(window().root, "Loading") == null);
        quiet(100);
        must(asked.isEmpty(), "nor does it start by itself afterwards, but " + asked);
        must(!App.kept().getBoolean("loading", true), "it has loaded without a crash");
        drawn();
        Rect at = bar();
        must(at.right == Phone.wide && at.width() <= 0.105 * Phone.wide && at.top >= 0.12 * Phone.high && at.bottom <= 0.74 * Phone.high, "its place: " + at.left + " " + at.top + " " + at.right + " " + at.bottom);
        Phone.slow = 50;
        bar("START");
        until("it plays, and says what it does",
                () -> asked.contains("play [true]") && see(window().root, "STOP") != null && see(window().root, "Wave 1 of 15") != null);
        Phone.slow = 0;
        must(!Fingers.stopped && App.kept().getBoolean("playing", false), "it may tap now");
        bridge.awake(true);
        until("the screen stays on", () -> (window().now.flags & WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) != 0);
        bar("STOP");
        until("STOP", () -> Fingers.stopped);
        until("it has stopped", () -> asked.contains("play [false]") && see(window().root, "START") != null);
        Phone.front(OTHER);
        until("a dot again", () -> bar().width() <= 1);
        must((window().now.flags & (WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE)) == WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE,
                "the screen may go off, and nothing gets in the way");
    }

    /** Whoever plays without it wants it out of the way. Closing the app doesn't do that, and the switch under Accessibility is hard to find. */
    static void turnedOffOnTheBar() {
        ready();
        shot();
        must(button(window().root, "Turn off").top >= button(window().root, "START").top + button(window().root, "START").high, "it is below START");
        Phone.did.clear();
        bar("Turn off");
        until("it says how to turn it on again", () -> see(window().root, "Open the app to turn it on") != null);
        must(button(window().root, "START") == null && button(window().root, "Turn off") == null, "and nothing else");
        must(!bridge.front() && bridge.picture() == null && bridge.covered(500, 600) && !bridge.tap(500, 600, 60), "it neither looks nor taps any more");
        must(Phone.did.contains("no longer in front"), "its notification goes away as well: " + Phone.did);
        until("then the bar goes away, too", () -> bar().width() <= 1);
        Phone.front(OTHER);
        Phone.sleep(300);
        Phone.front(GAME);
        quiet(2500);
        must(bar().width() <= 1 && LooterService.on != null, "it doesn't come back with the game, although it is still switched on under Accessibility");
        page();
        until("the page says so", () -> see(page.root, "It is turned off") != null);
        press("Turn on");
        must(see(page.root, "It is turned on") != null && button(page.root, "Turn off") != null, "at once");
        until("the bar is back", () -> bar().width() > 10 && button(window().root, "START") != null);
        until("and the notification", () -> Phone.did.contains("stays in front"));
        shot();
        bar("START");
        until("it plays", () -> !Fingers.stopped && see(window().root, "Wave 1 of 15") != null);
        must(goes(() -> bridge.tap(500, 600, 60)), "as before");
        must(log().contains("turned off") && log().contains("turned on"), "in the log");
    }

    /** A finger that slips must not end the night like that. */
    static void noTurnOffWhileItPlays() {
        plays();
        must(button(window().root, "Turn off") == null, "only STOP");
        bar("STOP");
        until("it is there again", () -> button(window().root, "START") != null && button(window().root, "Turn off") != null);
    }

    /** The phone was started anew, or has closed the app. */
    static void staysTurnedOff() {
        open();
        App.kept().edit().putBoolean("away", true).apply();
        on();
        until("Python is there", () -> Brain.ready);
        Phone.front(GAME);
        quiet(2500);
        must(bar().width() <= 1 && bridge.picture() == null && !Phone.did.contains("stays in front"), "it comes back by itself: " + Phone.did);
        main(() -> Phone.service.onUnbind(null));
        on();
        until("whoever switches it off and on under Accessibility wants it back", () -> bar().width() > 10);
    }

    static void turnedOffOnThePage() {
        plays();
        page();
        until("it says that it is on", () -> see(page.root, "It is turned on") != null);
        press("Turn off");
        until("that ends the night, too", () -> Fingers.stopped && asked.contains("play [false]"));
        must(!App.kept().getBoolean("playing", true), "nor does it go on by itself later");
        until("the bar goes away", () -> bar().width() <= 1);
        press("Open Roblox");
        must(Phone.did.stream().anyMatch(d -> d.startsWith("says: It is turned off")), "nobody waits for a bar that can't come: " + Phone.did);
        press("Turn on");
        until("the bar is back", () -> bar().width() > 10 && button(window().root, "START") != null);
    }

    static void turnedOffWhereItCantRun() {
        Python.broken = new UnsatisfiedLinkError("dlopen failed");
        open();
        on();
        Phone.front(GAME);
        until("it says so", () -> bar() != null && bar().width() > 10 && see(window().root, "This phone can't run it yet") != null);
        drawn();
        bar("Turn off");
        until("the bar goes away", () -> bar().width() <= 1);
    }

    static void dragging() {
        ready();
        int top = bar().top;
        Phone.drag(bar().left + 20, bar().top + 80, bar().left + 25, bar().top + 280);               // by its button
        until("it has moved", () -> Math.abs(bar().top - top - 200) <= 3);
        quiet(100);
        must(asked.isEmpty(), "that was no press: " + asked);
        Phone.drag(bar().left + 20, bar().top + 20, bar().left + 20, 1070);
        until("it is at the bottom", () -> bar().bottom > 0.7 * Phone.high);
        must(bar().bottom <= 0.74 * Phone.high, "and no further: " + bar().bottom);
        must(App.kept().getFloat("bar", 0) == 1, "it stays there");
        Phone.finger(bar().left + 20, bar().top + 10);
        quiet(100);
        must(asked.isEmpty(), "the three dots are no button: " + asked);
        bar("START");
        until("it plays", () -> see(window().root, "Wave 1 of 15") != null);    // python() says that after it has noted down the press
        bridge.show("Waits: something is in front", true);                    // as many lines as there can be
        until("it says so", () -> see(window().root, "something is in front") != null);
        drawn();
        must(bar().bottom > 0.7 * Phone.high && bar().bottom <= 0.74 * Phone.high, "it covers the jump button: " + bar().bottom);
    }

    private static float[] on(String button) {
        TextView t = button(window().root, button);
        return new float[] {bar().left + 20, bar().top + t.top + t.high / 2f};
    }

    private static void plays() {
        ready();
        bar("START");
        until("it plays", () -> !Fingers.stopped && button(window().root, "STOP") != null && see(window().root, "Wave 1 of 15") != null);
        drawn();
    }

    /** Up to Android 14 every tap of the app takes away a finger that is on the screen. */
    static void stopWhileItTaps() {
        plays();
        Phone.older = true;
        Phone.press(on("STOP")[0], on("STOP")[1]);
        bridge.tap(500, 600, 60);
        Phone.lift();
        drawn();
        must(Fingers.stopped, "STOP was pressed, and it goes on playing");
    }

    static void movingItWhileItTaps() {
        plays();
        Phone.older = true;
        int top = bar().top;
        float x = bar().left + 20, y = bar().top + 10;
        Phone.press(x, y);
        Phone.slide(x, y + 60);
        bridge.tap(500, 600, 60);
        Phone.slide(x, y + 200);
        Phone.lift();
        drawn();
        must(Math.abs(bar().top - top - 200) <= 3, "it was pulled down by 200, but went " + (bar().top - top));
        must(App.kept().getFloat("bar", 0.1f) > 0.2f, "it stays there: " + App.kept().getFloat("bar", 0.1f));
        must(goes(() -> bridge.tap(500, 600, 60)), "and then it goes on");
    }

    /** The phone itself can take a finger away as well: that is no press, and it isn't on the bar any more. */
    static void takenAway() {
        ready();
        Phone.press(on("START")[0], on("START")[1]);
        Phone.cancel();
        quiet(300);
        must(Fingers.stopped && !asked.contains("play [true]"), "nobody has pressed START");
        bar("START");
        until("it plays", () -> !Fingers.stopped);
        must(goes(() -> bridge.tap(500, 600, 60)), "and it can tap");
    }

    /** The game goes away under the finger, and nobody says when that one leaves the screen. */
    static void leftWithAFingerOnIt() {
        plays();
        Phone.press(on("STOP")[0], on("STOP")[1]);
        must(!bridge.tap(500, 600, 60), "not while the finger is there");
        Phone.front(OTHER);
        until("the bar is gone", () -> button(window().root, "STOP") == null);
        Phone.front(GAME);
        until("it is back", () -> button(window().root, "STOP") != null);
        until("and it taps", () -> shot() != null && bridge.tap(500, 600, 60));
    }

    /** Then it comes up at another place, and nobody says when the finger leaves the old one. */
    static void turnedWithAFingerOnIt() {
        plays();
        Phone.press(on("STOP")[0], on("STOP")[1]);
        Phone.turn();
        until("it is at the edge there", () -> bar().right == 1080);
        Phone.lift();
        until("and it taps", () -> shot() != null && bridge.tap(500, 600, 60));
        must(!Fingers.stopped, "that was no press");
    }

    /** One thumb walks, the other one presses START. */
    static void startWhileYouWalk() {
        ready();
        Phone.second(on("START")[0], on("START")[1]);
        quiet(0);
        must(!Fingers.stopped && asked.contains("play [true]"), "START was pressed, and nothing came of it: " + Phone.did);
    }

    static void smallScreen() {
        Phone.wide = 1280;
        Phone.high = 720;
        Phone.density = 2;
        Phone.sdk = 31;                                                         // an old phone, too: Android 12
        ready();
        must(Phone.did.contains("stays in front"), "else Android 12 closes it soon");
        bridge.show("Walk into an elevator, and more", true);
        until("it says so", () -> see(window().root, "elevator") != null);
        drawn();
        Rect at = bar();
        must(at.right == 1280 && at.left >= 0.89 * 1280 && at.top >= 0.12 * 720 && at.bottom <= 0.74 * 720, "its place: " + at.left + " " + at.top + " " + at.bottom);
    }

    /** Android 12 without 12L: once the app's page is gone, nobody tells the app any more that the phone was turned. */
    static void nobodySaysThatItWasTurned() {
        Phone.told = new android.graphics.Point();
        Phone.told.x = 1080;
        Phone.told.y = 2340;
        ready();
        Rect at = bar();
        must(at.right == 2340 && at.top >= 0.12 * 1080 && at.bottom <= 0.74 * 1080, "the bar lies in the middle of the game: " + at.left + " " + at.top + " " + at.right + " " + at.bottom);
        Phone.drag(at.left + 20, at.top + 20, at.left + 20, 1070);
        until("it is at the bottom", () -> bar().bottom > 0.7 * 1080);
        must(bar().bottom <= 0.74 * 1080, "and no further: " + bar().bottom);
    }

    /** Whenever a player closed the notifications, START came out of the corner and flew right across the game. */
    static void neverFlies() {
        ready();
        Phone.drag(bar().left + 20, bar().top + 20, bar().left + 20, 1070);
        until("it is at the bottom", () -> bar().bottom > 0.7 * Phone.high);
        drawn();
        Rect at = bar();
        Phone.glided.clear();
        for (int i = 0; i < 3; i++) {
            Phone.front("com.android.systemui");
            until("only a dot", () -> bar().width() <= 1);
            Phone.front(GAME);
            until("it is back", () -> bar().width() > 10);
            drawn();
            must(bar().equals(at), "it is somewhere else now: " + bar().toShortString() + ", not " + at.toShortString());
        }
        Phone.turn();
        until("the phone is upright, and it is at the edge there", () -> bar().right == 1080);
        drawn();
        must(Phone.glided.isEmpty(), "it flies: " + Phone.glided);
        bar("START");
        until("it plays", () -> asked.contains("play [true]"));
    }

    /** Roblox opens upright, and only the game turns the phone sideways. */
    static void turned() {
        Phone.wide = 1080;
        Phone.high = 2340;
        ready();
        must(bar().right == 1080 && shot().wide == 1080, "upright");
        Phone.turn();
        until("at the edge again", () -> bar().right == 2340 && bar().top >= 0.12 * 1080 && bar().bottom <= 0.74 * 1080);
        must(shot().wide == 2340, "all of the game");
        bar("START");
        until("it plays", () -> asked.contains("play [true]"));
    }

    // ---- pictures
    /** Roblox's chat was left open, and it has tapped on the line for typing there. */
    static void aKeyboardThatNobodyUses() {
        LooterService.back = 2000;
        LooterService.first = 2000;
        ready();
        Brain.play(true);
        until("it plays", () -> !Fingers.stopped);
        Phone.finger(500, 600);
        Phone.above(2, "com.samsung.android.honeyboard", 90, 500, 2200, 1080);
        for (int i = 0; i < 5; i++) {
            Phone.sleep(1000);
            Phone.finger(500 + i, 900);
        }
        must(!bridge.front() && !Phone.did.contains("global action 1"), "you are typing: " + Phone.did);
        until("it closes the keyboard", () -> Phone.did.contains("global action 1"));
        until("it can go on", bridge::front);
        Phone.sleep(3000);
        must(Phone.did.stream().filter(d -> d.equals("global action 1")).count() == 1, "in the game that would open its menu: " + Phone.did);
    }

    static boolean staysOn() {
        return (window().now.flags & WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) != 0;
    }

    /** An alert, or the box of an app that has crashed, and nobody is there. */
    static void comesByItself() {
        LooterService.opens = 3000;
        LooterService.back = 1000;
        LooterService.first = 1000;
        ready();
        Brain.play(true);
        bridge.awake(true);
        until("it plays, and the screen stays on", () -> !Fingers.stopped && staysOn());
        Phone.sleep(3500);
        Phone.front(OTHER);
        until("the log says it", () -> log().contains("something else has come to the front by itself: another app, kind 1, "));
        must(!log().contains(OTHER), "which app that is is nobody's business");
        Phone.sleep(300);
        must(staysOn() && Phone.opened.isEmpty(), "the phone doesn't lock itself in the meantime");
        until("it opens the game again", () -> Phone.opened.stream().anyMatch(i -> i.action.equals("open " + GAME)));
        Phone.sleep(12_000);
        must(Phone.opened.size() == 10 && !staysOn(), "it gives up after ten times: " + Phone.opened.size());
        must(asked.stream().filter(a -> a.equals("wrong [the game went away by itself]")).count() == 1, "whoever makes this gets to know it once: " + asked);
        Phone.front(GAME);
        until("it goes on", bridge::front);
    }

    /** The log goes out with every report, and players post it. It only names what is a part of the phone. */
    static void whichAppsYouOpen() {
        for (String app : List.of("com.google.android.youtube", "com.google.android.gm", "com.google.android.apps.messaging", "com.google.android.dialer", "com.android.chrome",
                "com.google.android.apps.authenticator2", "com.sec.android.app.sbrowser", "com.sec.android.app.shealth", "com.samsung.knox.securefolder", "com.samsung.android.incallui", "com.whatsapp"))
            must(LooterService.called(app).equals("another app"), "which app that is is nobody's business: " + app);
        for (String app : List.of("android", "com.android.systemui", "com.google.android.permissioncontroller", "com.samsung.android.app.cocktailbarservice",
                "com.samsung.android.game.gametools", "com.miui.securitycenter", "com.oplus.games", "com.coloros.gamespaceui", "com.huawei.gameassistant",
                "com.motorola.gamemode", "com.google.android.inputmethod.latin"))
            must(LooterService.called(app).equals(app), "nobody knows what lies on top of the game there: " + app);
        for (String app : List.of("com.sec.android.app.launcher", "com.google.android.apps.nexuslauncher", "com.miui.home", "com.mi.android.globallauncher", "com.oppo.launcher",
                "com.bbk.launcher2", "net.oneplus.launcher", "com.motorola.launcher3", "com.huawei.android.launcher"))
            must(LooterService.called(app).equals("the home screen"), "nobody knows that Roblox was closed: " + app);
        must(LooterService.called("com.roblox.client").equals("Roblox") && LooterService.called("").equals("something"), "the game itself, and one that says nothing");
    }

    /** Behind another app Roblox loses a match soon. So the first time it doesn't wait as long as after that. */
    static void comesBackSoonTheFirstTime() {
        LooterService.opens = 3000;
        LooterService.back = 9000;
        LooterService.first = 1000;
        ready();
        Brain.play(true);
        bridge.awake(true);
        until("it plays, and the screen stays on", () -> !Fingers.stopped && staysOn());
        Phone.sleep(3500);
        Phone.front(OTHER);
        Phone.sleep(5000);
        must(Phone.opened.size() == 1, "so often in five seconds: " + Phone.opened.size());
    }

    /** Both are on the phone, and it plays in the one from Vietnam. */
    static void theOtherRoblox() {
        LooterService.opens = 3000;
        LooterService.back = 1000;
        LooterService.first = 1000;
        Phone.apps = java.util.Set.of("com.roblox.client", "com.roblox.client.vnggames");
        ready();
        Phone.front("com.roblox.client.vnggames");
        Phone.sleep(2500);
        Brain.play(true);
        bridge.awake(true);
        until("it plays, and the screen stays on", () -> !Fingers.stopped && staysOn());
        Phone.sleep(3500);
        Phone.front(OTHER);
        until("it opens the game again", () -> !Phone.opened.isEmpty());
        must(Phone.opened.get(0).action.equals("open com.roblox.client.vnggames"), "it has opened the wrong one: " + Phone.opened.get(0).action);
    }

    /** Roblox can't be opened at this moment, because it is being updated for example. */
    static void robloxCantBeOpened() {
        LooterService.opens = 3000;
        LooterService.back = 1000;
        LooterService.first = 1000;
        ready();
        Phone.prefs.put("missing page", "open " + GAME);
        Brain.play(true);
        bridge.awake(true);
        until("it plays, and the screen stays on", () -> !Fingers.stopped && staysOn());
        Phone.sleep(3500);
        Phone.front(OTHER);
        Phone.sleep(5000);
        must(Phone.crash == null, "the app crashed: " + Phone.crash);
    }

    /** The time that parents have allowed is over. */
    static void theTimeIsUp() {
        LooterService.opens = 3000;
        LooterService.back = 1000;
        LooterService.first = 1000;
        ready();
        Brain.play(true);
        bridge.awake(true);
        until("it plays, and the screen stays on", () -> !Fingers.stopped && staysOn());
        Phone.sleep(3500);
        Phone.front("com.google.android.apps.kids.familylinkhelper");
        Phone.sleep(5000);
        must(Phone.opened.isEmpty(), "it opens the game against what the parents have set, " + Phone.opened.size() + " times");
    }

    /** With Roblox in its memory a phone can need some seconds until another app has its window. Android says nothing before that. */
    static void youOpenItSlowly() {
        LooterService.back = 2000;
        LooterService.first = 2000;
        ready();
        Brain.play(true);
        bridge.awake(true);
        until("it plays, and the screen stays on", () -> !Fingers.stopped && staysOn());
        Phone.finger(1100, 1075);
        Phone.sleep(4200);
        Phone.front(OTHER);
        Phone.sleep(5000);
        must(Phone.opened.isEmpty(), "you have opened that yourself and only read it, and it takes you back to the game");
    }

    static void anAlarmOfAVivo() {
        LooterService.opens = 3000;
        LooterService.back = 1000;
        LooterService.first = 1000;
        ready();
        Brain.play(true);
        bridge.awake(true);
        until("it plays, and the screen stays on", () -> !Fingers.stopped && staysOn());
        Phone.sleep(3500);
        Phone.front("com.android.BBKClock");
        Phone.sleep(5000);
        must(Phone.opened.isEmpty(), "it opens the game over an alarm");
    }

    static void anAlert() {
        LooterService.opens = 3000;
        LooterService.back = 1000;
        LooterService.first = 1000;
        ready();
        Brain.play(true);
        bridge.awake(true);
        until("it plays, and the screen stays on", () -> !Fingers.stopped && staysOn());
        Phone.sleep(3500);
        Phone.front("com.google.android.cellbroadcastreceiver");
        until("the log says it", () -> log().contains("by itself: com.google.android.cellbroadcastreceiver, kind 1, "));
        Phone.sleep(5000);
        must(Phone.opened.isEmpty() && staysOn(), "whoever comes sees it");
        Phone.front(GAME);
        until("it goes on", bridge::front);
    }

    /** It plays, and nobody has touched the phone for a while. */
    private static void leftAlone() {
        LooterService.opens = 3000;
        LooterService.back = 1000;
        LooterService.first = 2000;
        ready();
        Brain.play(true);
        bridge.awake(true);
        until("it plays, and the screen stays on", () -> !Fingers.stopped && staysOn());
        Phone.sleep(3500);
    }

    /** What listens after "Hey Google" comes first, for example. */
    static void aCallAfterSomethingElse() {
        leftAlone();
        Phone.front("com.google.android.googlequicksearchbox");
        Phone.sleep(1000);
        Phone.front("com.google.android.dialer");
        Phone.sleep(5000);
        must(Phone.opened.isEmpty(), "it opens the game over a call, " + Phone.opened.size() + " times");
    }

    /** You have pressed the power button, and the phone has no lock screen. */
    static void aCallWhileTheScreenIsOff() {
        leftAlone();
        Phone.dark = true;
        until("it knows", () -> log().contains("the screen is off"));
        Phone.sleep(500);
        Phone.dark = false;
        Phone.front("com.samsung.android.incallui");
        Phone.sleep(5000);
        must(Phone.opened.isEmpty(), "it opens the game over a call, " + Phone.opened.size() + " times");
    }

    /** The game was closed meanwhile, or another page comes after a call. */
    static void afterTheAlarm() {
        leftAlone();
        Phone.front("com.google.android.deskclock");
        Phone.sleep(4000);
        must(Phone.opened.isEmpty(), "it opens the game over an alarm");
        Phone.front("com.sec.android.app.launcher");
        until("it opens the game again", () -> !Phone.opened.isEmpty());
    }

    /** Its name says nothing, but Android tells every app what kind of sound can be heard now. */
    static void anAlarmOfAnotherApp() {
        leftAlone();
        Phone.sounds.add(1);                                                    // the game's music
        Phone.sounds.add(4);
        Phone.front("com.example.wakes");
        Phone.sleep(5000);
        must(Phone.opened.isEmpty(), "it opens the game over an alarm, " + Phone.opened.size() + " times");
        Phone.sounds.remove((Integer) 4);
        until("it opens the game again", () -> !Phone.opened.isEmpty());
    }

    /** The page about it that Truecaller leaves there isn't for anybody: at night it would end the game. While it rings the sound tells. */
    static void afterAMissedCall() {
        leftAlone();
        Phone.sounds.add(6);
        Phone.front("com.truecaller");
        Phone.sleep(5000);
        must(Phone.opened.isEmpty(), "it opens the game while the phone rings, " + Phone.opened.size() + " times");
        Phone.sounds.remove((Integer) 6);
        until("it opens the game again", () -> !Phone.opened.isEmpty());
    }

    /** You have opened something yourself and not pressed STOP: that can stay so for the whole day. */
    static void letsYourAppsAlone() {
        LooterService.opens = 3000;
        ready();
        Brain.play(true);
        bridge.awake(true);
        until("it plays, and the screen stays on", () -> !Fingers.stopped && staysOn());
        Phone.finger(1100, 1075);
        Phone.sleep(300);
        Phone.front(OTHER);
        until("it knows", () -> log().contains("something else is in front"));
        Phone.sleep(300);
        int before = android.view.accessibility.AccessibilityWindowInfo.asked.get();
        Phone.sleep(5000);
        int often = android.view.accessibility.AccessibilityWindowInfo.asked.get() - before;
        must(often <= 6, "it asks your app " + often + " times in 5 seconds what it is");
    }

    static void othersThatAreForYou() {
        for (String app : List.of("droom.sleepIfUCan", "com.urbandroid.sleep", "com.google.android.gms.supervision", "com.microsoft.familysafety",
                "com.kaspersky.safekids", "com.google.android.apps.kids.familylinkhelper", "com.samsung.android.incallui", "com.android.BBKClock"))
            must(LooterService.isForYou(app), "it opens the game over " + app);
        for (String app : List.of("com.sec.android.app.launcher", "com.google.android.youtube", "com.discord", "com.whatsapp", "com.truecaller", "com.android.vending", "android",
                "com.google.android.googlequicksearchbox", "com.samsung.android.game.gametools", "com.google.android.permissioncontroller"))
            must(!LooterService.isForYou(app), "it never comes back from " + app);
    }

    /** It has its window at once, but on a slow phone it needs some time until it says whose that is. */
    static void youOpenItAndItIsBusy() {
        LooterService.opens = 3000;
        LooterService.back = 2000;
        LooterService.first = 2000;
        ready();
        Brain.play(true);
        bridge.awake(true);
        until("it plays, and the screen stays on", () -> !Fingers.stopped && staysOn());
        Phone.finger(1100, 1075);
        Phone.sleep(1500);
        Phone.busy = Phone.now() + 3000;
        Phone.front(OTHER);
        Phone.sleep(9000);
        must(Phone.opened.isEmpty(), "you have opened that yourself and only read it, and it takes you back to the game");
    }

    static void youHaveOpenedIt() {
        LooterService.opens = 3000;
        LooterService.back = 2000;
        LooterService.first = 2000;
        ready();
        Brain.play(true);
        bridge.awake(true);
        until("it plays, and the screen stays on", () -> !Fingers.stopped && staysOn());
        Phone.sleep(3500);
        Phone.finger(1100, 1075);
        Phone.sleep(300);
        Phone.front(OTHER);
        until("it knows", () -> log().contains("something else is in front"));
        Phone.sleep(5000);
        must(Phone.opened.isEmpty() && !staysOn(), "you are doing something else, so it leaves you alone");
        must(asked.stream().noneMatch(a -> a.startsWith("wrong")), "that is no problem: " + asked);
    }

    static void theScreenWasLocked() {
        LooterService.opens = 3000;
        LooterService.back = 2000;
        LooterService.first = 2000;
        ready();
        Brain.play(true);
        Phone.sleep(3500);
        Phone.locked = true;
        Phone.dark = true;
        Phone.front("com.android.systemui");
        Phone.sleep(5000);
        must(Phone.opened.isEmpty(), "nothing is opened on a locked phone");
        must(log().matches("(?s).*something else has come to the front by itself: [^\n]*, the screen is off.*"), "the log says why");
    }

    /** Whether the phone runs short of memory or gets too hot can only be seen in the log of a whole night. */
    static void howItIsNowAndThen() {
        LooterService.hour = 2000;
        ready();
        Phone.sleep(2500);
        must(!log().contains("now: "), "nobody needs that while it doesn't play");
        Brain.play(true);
        until("it writes that down", () -> log().split("now: switched on, .*heat 0, 2048 MB free", -1).length == 3);
    }

    /** Without a lock screen the game stays in front then, but Android gives no pictures of it. */
    static void theScreenIsOff() {
        ready();
        Brain.play(true);
        until("it plays", () -> !Fingers.stopped && bridge.front());
        Phone.dark = true;
        until("nothing can be seen", () -> !bridge.front() && bridge.picture() == null);
        until("the log says why", () -> log().contains("the screen is off"));
        Phone.dark = false;
        shot();
        must(goes(() -> bridge.tap(500, 600, 60)), "then it goes on");
    }

    /** On Android 12 the list of windows is kept until the next event, also when it was old by the time it came. */
    static void oldListComing() {
        ready();
        Phone.front(OTHER);
        until("only a dot is left", () -> bar().width() <= 10);
        Phone.sleep(300);
        android.accessibilityservice.AccessibilityService.between = () -> {      // the phone has answered: the other app is in front
            Phone.front(GAME);                                                  // now you come back to the game
            Phone.sleep(30);
        };
        android.accessibilityservice.AccessibilityService.clearCache12();
        new Thread(() -> bridge.front(), "python").start();
        Phone.sleep(3000);
        must(bridge.front() && bar().width() > 10, "the game is in front, and there is no bar");
    }

    static void oldListLeaving() {
        ready();
        android.accessibilityservice.AccessibilityService.between = () -> {      // the phone has answered: the game is in front
            Phone.front(OTHER);
            Phone.sleep(30);
        };
        android.accessibilityservice.AccessibilityService.clearCache12();
        new Thread(() -> bridge.front(), "python").start();
        Phone.sleep(3000);
        must(!bridge.front(), "something else is in front, and it takes that for the game");
    }

    static void pictures() {
        open();
        on();
        until("Python is there", () -> Brain.ready);
        must(bridge.picture() == null && !bridge.front() && bridge.over() == null, "nothing of the home screen");
        long came = Phone.now();
        Phone.front(GAME);
        shot();
        must(Phone.pictures.get(0) - came >= 1200, "the app before it can still be seen, " + (Phone.pictures.get(0) - came) + " ms after that");
        Phone.scene = 1;
        long late = Long.MAX_VALUE, apart = Long.MAX_VALUE;                      // in the best case: the PC may be busy in between, but not each time
        for (int i = 0; i < 4 || i < 30 && (late >= 100 || apart >= 450); i++) {
            Shot s = shot();
            int n = Phone.pictures.size();
            long real = Phone.now() - Phone.pictures.get(n - 1);
            must(s.wide == 2340 && s.high == 1080 && s.row == 4 * 2340 && s.left == 0 && s.top == 0 && "".equals(s.over), "picture " + i);
            must(s.age >= 20 && s.age <= real, "its age: " + s.age + ", but really " + real);
            late = Math.min(late, real - s.age);
            apart = Math.min(apart, Phone.pictures.get(n - 1) - Phone.pictures.get(n - 2));
            int at = 700 * s.row + 4 * 1500;
            must((s.pixels[at] & 255) == (1500 & 255) && (s.pixels[at + 2] & 255) == (700 & 255) && s.pixels[at + 3] == 1, "its pixels");
        }
        must(late < 100 && apart >= 333 && apart < 450, "three a second, and their right age, but " + apart + " and " + late);
        int asks = android.view.accessibility.AccessibilityWindowInfo.asked.get();
        for (int i = 0; i < 50; i++) bridge.front();
        must(android.view.accessibility.AccessibilityWindowInfo.asked.get() == asks, "it asks Roblox again and again what it is");
        must(log().contains("pictures: 2340 x 1080, SRGB"), "the log says what they are like");
        Phone.front(OTHER);
        must(bridge.picture() == null && !bridge.front() && bridge.covered(100, 100), "nothing of another app");
    }

    static void somethingOnTop() {
        ready();
        must("".equals(bridge.over()) && !bridge.covered(1000, 500) && !bridge.covered(bar().left + 5, bar().top + 5), "its own bar doesn't count");
        Phone.Window message = Phone.above(3, "com.android.systemui", 600, 0, 1700, 200);
        must(bridge.front() && bridge.covered(700, 100) && !bridge.covered(700, 300) && !bridge.covered(500, 100), "a message at the top");
        must("600 0 1700 200".equals(bridge.over()) && "600 0 1700 200".equals(shot().over), "where it is: " + bridge.over());
        Phone.gone(message);
        must("".equals(shot().over), "it is gone");
        Phone.above(3, "com.samsung.android.app.cocktailbarservice", 2310, 300, 2340, 640);
        must("".equals(bridge.over()) && "".equals(shot().over) && bridge.covered(2320, 400), "nobody can read anything on a handle at the edge, but a tap there isn't for the game");
        Phone.Window chat = Phone.above(1, "com.example.chat", 100, 500, 250, 650);
        must("100 500 250 650".equals(bridge.over()), "the head of a chat");
        chat.touches = new Rect(80, 520, 250, 700);
        must("80 500 250 700".equals(bridge.over()) && bridge.covered(90, 690) && !bridge.covered(110, 510), "it can be seen where it can't be touched, and the other way round: " + bridge.over());
        until("the log tells of the chat", () -> log().contains("on top of the game: another app, kind 1, [100,500][250,650]"));
        must(log().contains("on top of the game: com.android.systemui, kind 3, [600,0][1700,200]") && log().split("on top of the game", -1).length == 4
                && !log().contains("example"), "the log says it once for each");
        Phone.above(3, "com.example.dark", 0, 0, 2340, 1080).touches = new Rect(0, 0, 2340, 300);
        must(bridge.front() && bridge.over() == null && shot().over == null, "nobody knows where something can be seen in a window as large as the screen");
        Phone.above(2, "keyboard", 0, 500, 2340, 1080);
        must(!bridge.front() && bridge.over() == null, "somebody is typing");
    }

    /** Something comes up while the picture is taken. */
    static void somethingComes() {
        ready();
        must("".equals(shot().over), "nothing there");
        Phone.screen = () -> {
            Phone.screen = null;
            Phone.above(3, "com.android.systemui", 600, 0, 1700, 200);
            return Bitmap.drawn(Phone.wide, Phone.high, 0);
        };
        Shot s = bridge.picture();
        must(s == null || s.over == null, "nobody knows whether it can be seen on that one");
        must("600 0 1700 200".equals(shot().over), "but on the next one it can");
    }

    /** Some keep it to themselves whose they are, and the app before it was the game. */
    static void somethingSecret() {
        ready();
        Phone.Window secret = Phone.secret("com.example.bank");
        must(!bridge.front() && bridge.picture() == null && bridge.covered(500, 600), "that isn't the game");
        until("only a dot over that", () -> bar().width() <= 1);
        must(log().split("the window in front doesn't say whose it is", -1).length == 2 && !log().contains("example"), "the log says it once");
        Phone.gone(secret);
        Phone.windows.removeIf(w -> !Bar.NAME.equals(w.title));
        Phone.Window game = Phone.secret(GAME);
        must(!bridge.front(), "nothing says that this is the game");
        Phone.tell(android.view.accessibility.AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED, GAME, game.id);
        until("the game has said so itself", bridge::front);
    }

    /** With another app beside it, it only has a part of the screen. */
    static void besideAnotherApp() {
        open();
        on();
        until("Python is there", () -> Brain.ready);
        Phone.windows.add(new Phone.Window(1, 0, OTHER, OTHER, new Rect(0, 0, 1160, 1080)));
        Phone.windows.get(Phone.windows.size() - 1).focused = false;
        Phone.windows.add(new Phone.Window(1, 0, GAME, GAME, new Rect(1180, 60, 2340, 1080)));
        until("in front", bridge::front);
        Shot s = shot();
        must(s.wide == 1160 && s.high == 1020 && s.left == 1180 && s.top == 60 && s.row == 4 * 1160, "only the game: " + s.wide + " x " + s.high);
        must((s.pixels[0] & 255) == (1180 & 255) && s.pixels[2] == 60, "and from the right place");
        must(bridge.covered(500, 500) && !bridge.covered(1200, 500), "a tap on the other app isn't for the game");
    }

    /** A folding phone that is open: half of its screen is higher than it is wide, and still where Android says it is. */
    static void besideAnotherAppOnAFold() {
        Phone.wide = 2176;
        Phone.high = 1812;
        open();
        on();
        until("Python is there", () -> Brain.ready);
        Phone.front(GAME, 1100, 0, 2176, 1812);
        until("in front", bridge::front);
        Shot s = shot();
        must(s.wide == 1076 && s.high == 1812 && s.left == 1100 && s.top == 0, "only the game: " + s.left + ", " + s.wide + " x " + s.high);
    }

    static void otherColours() {
        Phone.colours = ColorSpace.get(ColorSpace.Named.DISPLAY_P3);
        ready();
        must((shot().pixels[4 * 77] & 255) == 77, "a picture all the same");
    }

    // ---- Android 9 to 11 give an app one picture a second at most, or none. There it records the screen, and the player has to allow that
    /** What the player says to Android's question. */
    static void answer(boolean yes) {
        until("it asks whether it may record the screen", () -> !Phone.opened.isEmpty() && Phone.opened.get(Phone.opened.size() - 1).kind == Allow.class);
        Phone.opened.clear();
        Allow page = new Allow();
        main(page::open);
        must(page.question != null && page.question.action.equals("may it record"), "that is Android's own question");
        main(() -> page.answer(yes ? Allow.RESULT_OK : Allow.RESULT_CANCELED));
        must(page.finished, "there is nothing else on that page");
    }

    static void starts(int times) {
        until("it plays", () -> asked.stream().filter("play [true]"::equals).count() == times && see(window().root, "STOP") != null);
        drawn();
    }

    private static void recorded() {
        ready();
        bar("START");
        answer(true);
        starts(1);
    }

    /** Each pixel of the pretend screen says where it is. */
    static void right(Shot s, int x, int y) {
        int i = y * s.row + 4 * x;
        must((s.pixels[i] & 255) == (x & 255) && (s.pixels[i + 2] & 255) == (y & 255), "that isn't the pixel at " + x + " " + y);
    }

    static void android9() {
        ready();
        must(bridge.picture() == null && Phone.film == null, "nothing is recorded before START");
        bar("START");
        until("it asks", () -> !Phone.opened.isEmpty());
        quiet(100);
        must(!asked.contains("play [true]") && see(window().root, "STOP") == null, "it can't see anything yet");
        answer(true);
        starts(1);
        Shot s = shot();
        must(s.wide == 2340 && s.high == 1080 && s.left == 0 && s.top == 0 && s.age < 1000, "the game: " + s.wide + " x " + s.high + ", " + s.age + " ms old");
        must(s.pixels.length >= s.high * s.row, "Python reads whole lines");
        right(s, 0, 0);
        right(s, 2339, 0);
        right(s, 1200, 500);
        right(s, 2339, 1079);
        Phone.sleep(300);
        must(goes(() -> bridge.tap(500, 600, 60)) && bridge.touched() > 250, "its own taps aren't yours");
        bar("STOP");
        until("STOP", () -> asked.contains("play [false]") && see(window().root, "START") != null);
        drawn();
        bar("START");
        starts(2);
        must(Phone.opened.isEmpty(), "it only asks once");
        shot();
    }

    /** Android 10 wants to see its notification before it lets an app record. */
    static void android11() {
        android9();
    }

    static void android9BesideAnotherApp() {
        recorded();
        Phone.front(GAME, 1180, 60, 2340, 1080);
        Shot[] it = new Shot[1];
        until("only the game", () -> (it[0] = bridge.picture()) != null && it[0].wide == 1160);
        Shot s = it[0];
        must(s.high == 1020 && s.left == 1180 && s.top == 60 && s.pixels.length >= s.high * s.row, "its place: " + s.high + ", " + s.left + " " + s.top);
        must((s.pixels[0] & 255) == (1180 & 255) && s.pixels[2] == 60 && (s.pixels[1019 * s.row + 4 * 1159 + 2] & 255) == (1079 & 255), "and from the right place");
    }

    /** A Galaxy S8+ shows games with fewer dots, to be faster, and says that their window is larger than the screen by as much, or that it has no height at all.
     *  There the bar came up outside of the screen, and nobody could press START. */
    static void android9LargerThanTheScreen() {
        Phone.wide = 2220;
        Phone.said = r -> new Rect(r.left, r.top, r.left + r.width() * 3 / 2, r.top + r.height() * 3 / 2);
        ready();
        must(bar().left >= 0 && bar().right == 2220 && bar().bottom < 1080, "nobody can see the bar at " + bar().left + " " + bar().top);
        bar("START");
        answer(true);
        starts(1);
        Phone.said = r -> new Rect(0, 0, 3300, 0);
        quiet(1000);
        must(bar().right == 2220 && bar().top >= 0.12 * 1080 && bridge.front(), "it has gone to " + bar().left + " " + bar().top);
        for (boolean larger : new boolean[] {false, true}) {
            if (larger) Phone.said = r -> new Rect(r.left, r.top, r.left + r.width() * 3 / 2, r.top + r.height() * 3 / 2);
            Shot s = shot();
            must(s.wide == 2220 && s.high == 1080 && s.left == 0 && s.top == 0, "the game: " + s.wide + " x " + s.high);
            right(s, 2219, 1079);
            must(!bridge.covered(1900, 1000), "a tap there is one on the game");
        }
        Phone.front(GAME, 1120, 60, 2220, 1080);
        Shot[] it = new Shot[1];
        until("beside another app", () -> (it[0] = bridge.picture()) != null && it[0].left == 1120);
        must(it[0].wide == 1100 && it[0].high == 1020 && it[0].top == 60 && bridge.covered(500, 500), "its place: " + it[0].wide + " x " + it[0].high);
        Phone.front(GAME);
        Phone.turn();
        until("upright, as Roblox opens", () -> bar().right == 1080 && bar().width() > 10 && bar().top >= 0.12 * 2220);
    }

    static void android9Refused() {
        ready();
        bar("START");
        answer(false);
        until("it says why it doesn't play", () -> see(window().root, "needs your OK") != null);
        quiet(100);
        must(!asked.contains("play [true]") && Phone.film == null && see(window().root, "START") != null, "it can't see the game");
        drawn();
        bar("START");
        answer(true);
        starts(1);
        must(see(window().root, "needs your OK") == null, "now it has that");
        shot();
    }

    /** Android draws nothing while nothing on the screen changes. So the last picture is how it looks now, and nobody has to wait for another one. */
    static void android9Still() {
        recorded();
        Phone.moving = false;
        Phone.sleep(300);
        for (int i = 0; i < 3; i++) {
            long began = Phone.now();
            Shot s = shot();
            must(s.age < 1000 && Phone.now() - began < 2000, "it took " + (Phone.now() - began) + " ms, and is " + s.age + " ms old");
        }
        for (int i = 1; i < 6; i++) {
            Phone.scene = i;
            Phone.sleep(150);
            must(shot().pixels[3] == i, "it shows what was there before");
        }
    }

    /** Roblox opens upright, and the game is sideways. */
    static void android9Turns() {
        recorded();
        shot();
        Phone.turn();
        Shot[] it = new Shot[1];
        until("it is upright", () -> (it[0] = bridge.picture()) != null && it[0].wide == 1080 && it[0].high == 2340);
        right(it[0], 1000, 2000);
        Phone.turn();
        until("and sideways again", () -> (it[0] = bridge.picture()) != null && it[0].wide == 2340 && it[0].high == 1080);
        right(it[0], 2000, 1000);
    }

    /** By you, or because you record something with another app. */
    static void android9Stopped() {
        recorded();
        shot();
        Phone.film.stop();
        until("then it can't play on", () -> asked.contains("play [false]") && Fingers.stopped && see(window().root, "START") != null);
        until("and it says why", () -> see(window().root, "needs your OK") != null);
        must(bridge.picture() == null && Phone.opened.isEmpty(), "nor does it take that away from the other app");
        drawn();
        bar("START");
        answer(true);
        starts(2);
        shot();
    }

    /** Drawing everything a second time makes the phone warm, so it only does that while somebody wants pictures. */
    static void android9Rests() {
        Film.rest = 700;
        recorded();
        shot();
        bar("STOP");
        until("nothing is drawn any more", () -> {
            int before = Phone.frames.get();
            Phone.sleep(300);
            return Phone.frames.get() == before;
        });
        must(Phone.film != null, "it may still record");
        bar("START");
        starts(2);
        must(Phone.opened.isEmpty(), "so it doesn't ask again");
        shot();
    }

    static void android9Over() {
        recorded();
        must("".equals(shot().over), "nothing there");
        Phone.above(3, "com.android.systemui", 600, 0, 1700, 200);
        until("the message", () -> "600 0 1700 200".equals(shot().over));
        must(bridge.covered(700, 100) && !bridge.covered(700, 500), "and a tap there would go to it");
    }

    /** It had too little memory, for example. These phones don't tell afterwards what has closed an app, and since when it is gone. */
    static void android9GoesOn() {
        recorded();
        until("it writes down that it is there", () -> App.kept().getLong("alive", 0) > 0);
        long alive = App.kept().getLong("alive", 0);
        must(Math.abs(System.currentTimeMillis() - alive) < 60_000 && App.kept().getBoolean("playing", false), "that is all it knows later");
        main(() -> LooterService.on.onUnbind(null));
        asked.clear();
        Phone.front(OTHER);
        Phone.prefs.put("playing", true);                                       // as if nothing had told it that it ends
        Phone.prefs.put("alive", alive);
        open();
        on();
        quiet(300);
        must(Phone.opened.isEmpty() && !asked.contains("play [true]"), "that question only belongs over the game");
        Phone.front(GAME);
        answer(true);
        starts(1);
        must(log().contains("it was playing, so it goes on"), "in the log");
        shot();
    }

    /** Whoever closes it in the settings also has to switch it on again. That takes a while, and then it isn't Android that brings it back. */
    static void android9ClosedByYou() {
        Phone.prefs.put("playing", true);
        Phone.prefs.put("alive", System.currentTimeMillis() - 20_000);
        open();
        App.opened -= 15_000;
        on();
        until("Python is there", () -> Brain.ready);
        Phone.front(GAME);
        until("the bar", () -> bar() != null && bar().width() > 10);
        quiet(300);
        must(Phone.opened.isEmpty() && !asked.contains("play [true]"), "it waits for START");
    }

    /** They don't tell that either. Else such a phone couldn't even open the page any more. */
    static void android9EndsWhileLoading() {
        Phone.prefs.put("loading", true);
        open();
        on();
        quiet(100);
        must(Brain.broken != null && !Brain.ready && !App.kept().getBoolean("loading", true), "this time without Python, and the next time it tries again");
        must(log().contains("while it was loading"), "in the log");
        page();
        must(see(page.root, "Send a report") != null, "the page is there");
    }

    static void android9Tells() {
        ready();
        must(bridge.log().contains("now: switched on, may not record the screen"), "a report says so: " + App.now());
        bar("START");
        answer(true);
        starts(1);
        must(bridge.log().contains("now: switched on, records the screen"), "and that it may: " + App.now());
        page();
        must(see(page.root, "Don't show again") != null, "and the page says how that goes");
    }

    /** ChromeOS puts a window of its own there: one with a picture of each screen, and Share. */
    static void android9OnAChromebook() {
        Phone.chromebook = true;
        ready();
        page();
        must(see(page.root, "press Share") != null && see(page.root, "Start now") == null, "the page says how that goes there");
    }

    /** It is switched off in the middle of that. */
    static void android9SwitchedOff() {
        recorded();
        shot();
        main(() -> LooterService.on.onUnbind(null));
        until("then nothing records the screen", () -> Phone.film == null);
    }

    static void android9TurnedOff() {
        recorded();
        shot();
        bar("STOP");
        until("STOP", () -> asked.contains("play [false]") && see(window().root, "Turn off") != null);
        must(Phone.film != null, "not yet: you may press START again soon");
        drawn();
        bar("Turn off");
        until("now nothing records the screen", () -> Phone.film == null);
        must(see(window().root, "needs your OK") == null, "nobody has taken that away");
    }

    static void noPictures() {
        ready();
        Phone.failWith = 1;
        for (int i = 0; i < 3; i++) must(bridge.picture() == null, "there is none");
        must(log().split("no picture: 1", -1).length == 2, "it says so once");
        Phone.failWith = 0;
        shot();
        Phone.screen = () -> null;                                              // one that can't be read: there is too little memory for it, for example
        must(bridge.picture() == null, "there is nothing on it");
        Phone.screen = null;
        shot();
        Phone.silent = true;
        long began = Phone.now();
        must(bridge.picture() == null && log().contains("Android didn't answer") && Phone.now() - began < 10_000, "it doesn't wait forever");
    }

    /** Android gives three a second at most, by its own clock. When it refuses one the game is still there, so it is asked again. */
    static void tooSoon() {
        ready();
        boolean got = false;
        for (int i = 0; i < 10 && !got; i++) {                                  // the PC may be busy, but not each time
            Phone.soon = 3;
            got = bridge.picture() != null;
        }
        must(got, "it takes that for something else in front, and waits");
        Phone.soon = 1000;
        until("it doesn't ask forever", () -> bridge.picture() == null && log().contains("Android gives no pictures for a while"));
        Phone.soon = 0;
        shot();
    }

    // ---- taps
    static void taps() {
        ready();
        must(!bridge.tap(500, 600, 60) && Phone.did.stream().noneMatch(d -> d.startsWith("tap")), "none before START");
        Brain.play(true);
        busy(600);                                                              // it hears of the first one when the second is on already
        long began = Phone.now();
        must(goes(() -> bridge.tap(500, 600, 60)) && Phone.now() - began >= 60, "it waits until it is over");
        must(Phone.did.contains("tap 500 600 on " + GAME), "a tap");
        must(goes(() -> bridge.swipe(1400, 500, 1200, 500, 300)) && Phone.did.contains("swipe 1400 500 1200 500 on " + GAME), "a swipe");
        quiet(150);
        must(bridge.touched() > 1000, "its own ones aren't the player's: " + bridge.touched());

        int x = bar().left + 30, y = bar().top + 90;
        must(goes(() -> bridge.tap(x, y, 60)) && Phone.did.contains("tap " + x + " " + y + " on " + GAME), "it taps through its own bar");
        quiet(100);
        must(asked.stream().filter(a -> a.startsWith("play")).count() == 1, "and doesn't press STOP");
        until("the bar takes touches again", () -> (window().now.flags & WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE) == 0);
        bar("STOP");
        until("it has stopped", () -> asked.contains("play [false]"));
        must(!bridge.tap(500, 600, 60), "none after STOP");
    }

    /** You walk as long as a finger is on the left of the screen, a bit away from where it began. */
    static void walks() {
        ready();
        must(!bridge.walk(400, 700, 400, 500, 900), "not before START");
        Brain.play(true);
        until("it plays", () -> !Fingers.stopped);
        for (int[] to : new int[][] {{400, 500}, {200, 700}, {541, 841}}) {
            long began = Phone.now();
            must(goes(() -> bridge.walk(400, 700, to[0], to[1], 900)) && Phone.now() - began >= 900, "it waits until it is over");
            must(Phone.asked.stroke.ms == 900 && Phone.where(0)[0] == 400 && Phone.where(0)[1] == 700, "where it begins");
            double far = Math.hypot(to[0] - 400, to[1] - 700);
            for (int ms = 40; ms <= 900; ms += 5) {
                float[] at = Phone.where(ms);
                double x = at[0] - 400, y = at[1] - 700, out = Math.hypot(x, y) / far;
                must(out <= 1.001 && out >= (ms < 100 ? 0.3 : 0.7), "after " + ms + " ms it is so far out: " + out);
                must(Math.abs(x * (to[1] - 700) - y * (to[0] - 400)) < far, "it goes straight there");
            }
        }
        quiet(150);
        must(bridge.touched() > 1500, "that wasn't the player: " + bridge.touched());
        bar("STOP");
        until("it has stopped", () -> asked.contains("play [false]"));
        must(!bridge.walk(400, 700, 400, 500, 900), "none after STOP");
    }

    /** Up to Android 10 a finger of the app only moves every tenth of a second, and that is all a short step takes. Until it has moved you don't walk. */
    static void android9ShortSteps() {
        ready();
        Brain.play(true);
        until("it plays", () -> !Fingers.stopped);
        for (int ms : new int[] {60, 100, 130, 170, 300, 900}) {
            must(goes(() -> bridge.walk(400, 700, 400, 500, ms)), "it walks");
            long all = Phone.asked.stroke.ms, at = 0;
            while (at < all && 700 - Phone.where(at)[1] < 140) at += 100;
            must(Math.abs(all - at - (ms - 30)) <= 10, "with " + ms + " ms you walk for " + (all - at) + " ms, and on newer phones for about " + (ms - 30));
        }
    }

    /** The bar lets those through, but only a moment later. They never press its STOP, also when it gets another text or the phone is busy. */
    static void tapsBelowTheBar() throws Exception {
        ready();
        Brain.play(true);
        until("it plays", () -> asked.contains("play [true]") && button(window().root, "STOP") != null);
        int x = bar().left + 30, y = bar().top + 90;
        bridge.show("Waits: something is in front", true);
        must(goes(() -> bridge.tap(x, y, 60)) && Phone.did.contains("tap " + x + " " + y + " on " + GAME), "with a new text it goes to the game: " + Phone.did);
        busy(400);
        bridge.tap(x, y, 60);
        whileItWaits(x, y, () -> Phone.sleep(1500));                            // it can't as long as the phone is that busy, and gives up
        quiet(200);
        must(!Fingers.stopped && !asked.contains("play [false]"), "it has pressed its own STOP: " + Phone.did);

        whileItWaits(x, y, () -> Phone.front(OTHER));
        until("only a dot over that", () -> bar().width() <= 1);
        Phone.front(GAME);
        until("the game is back", () -> bar().width() > 10 && LooterService.on.settled());
        drawn();
        Phone.older = true;                                                     // your finger is on STOP just then, and up to Android 14 a tap takes it away
        float[] stop = on("STOP");
        Thread finger = new Thread(() -> Phone.press(stop[0], stop[1]));
        whileItWaits(x, y, () -> {
            finger.start();
            until("your finger is there", () -> finger.getState() == Thread.State.TIMED_WAITING);
        });
        finger.join();
        Phone.lift();
        Is takesTouches = () -> button(window().root, "START") != null && (window().now.flags & WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE) == 0;
        until("STOP counts", () -> Fingers.stopped && takesTouches.so());       // nobody presses START in the moment before the bar takes touches again
        bar("START");
        until("it plays again", () -> !Fingers.stopped && button(window().root, "STOP") != null);
        whileItWaits(x, y, () -> Brain.play(false));                            // you press STOP just then
        until("the bar takes touches again", takesTouches);
        bar("START");
        until("your press counts", () -> !Fingers.stopped);
        drawn();

        Phone.late = 10_000;                                                    // the rest of the phone can be slow, too, and then the bar gets the tap itself
        must(goes(() -> bridge.tap(x, y, 60)) && Phone.did.contains("tap " + x + " " + y + " on the bar"), "so late: " + Phone.did);
        quiet(0);
        must(!Fingers.stopped, "that has pressed STOP");
    }

    /** The phone is busy when it wants to tap below the bar, and that happens before it can. Then it doesn't tap any more. */
    private static void whileItWaits(int x, int y, Runnable that) throws Exception {
        Semaphore free = new Semaphore(0);
        new android.os.Handler(Looper.getMainLooper()).post(free::acquireUninterruptibly);
        int had = Phone.did.size();
        Thread it = new Thread(() -> bridge.tap(x, y, 60));
        it.start();
        until("it waits for the bar", () -> it.getState() == Thread.State.TIMED_WAITING || !it.isAlive());
        that.run();
        free.release();
        it.join();
        must(Phone.did.size() == had, "it taps all the same: " + Phone.did);
    }

    static void thePlayer() {
        ready();
        Brain.play(true);
        until("it plays", () -> !Fingers.stopped);
        must(bridge.touched() > 1000, "nobody has touched it: " + bridge.touched());
        long before = Phone.now();
        Phone.finger(900, 700);
        until("it knows", () -> bridge.touched() <= Phone.now() - before);
        Phone.sleep(1200);
        must(bridge.touched() > 1000, "that is a while ago");
        busy(800);
        bridge.tap(500, 600, 60);
        Phone.sleep(100);
        long between = Phone.now();
        Phone.finger(900, 700);
        Phone.sleep(100);
        bridge.tap(500, 600, 60);
        quiet(0);
        must(bridge.touched() <= Phone.now() - between, "also in between, on a busy phone");
        Phone.cancel = 1;
        long again = Phone.now();
        until("a finger got in the way", () -> shot() != null && !bridge.tap(500, 600, 60) && bridge.touched() <= Phone.now() - again);
        Phone.refuse = true;
        until("Android can refuse it", () -> shot() != null && !bridge.tap(500, 600, 60) && log().contains("Android refused a touch"));
    }

    static void aFingerMeanwhile() throws Exception {
        ready();
        Brain.play(true);
        until("it plays", () -> !Fingers.stopped);
        boolean went = true;
        for (int i = 0; i < 5 && went; i++) {                                   // on a busy PC the finger may be too late, but not each time
            long before = Phone.now();
            Thread finger = new Thread(() -> { Phone.sleep(200); Phone.finger(900, 700); });
            finger.start();
            went = bridge.swipe(1400, 500, 1200, 500, 500);
            finger.join();
            quiet(0);
            must(bridge.touched() < Phone.now() - before, "the finger that came during the swipe went unnoticed");
        }
        must(!went, "and the swipe counts as done");
    }

    static void aRemoteControl() {
        ready();
        Brain.play(true);
        until("it plays", () -> !Fingers.stopped && button(window().root, "STOP") != null);
        drawn();
        Rect at = bar();
        TextView stop = button(window().root, "STOP");
        float x = at.left + 20, y = at.top + stop.top + stop.high / 2f;
        for (int what : new int[] {android.view.MotionEvent.ACTION_DOWN, android.view.MotionEvent.ACTION_UP})
            main(() -> window().root.dispatch(new android.view.MotionEvent(what, x, y, x - at.left, y - at.top, Phone.now(), -1)));
        until("STOP works from a PC as well", () -> asked.contains("play [false]"));
    }

    // ---- when the phone does something to it
    static void switchedOff() {
        ready();
        Brain.play(true);
        until("it plays", () -> asked.contains("play [true]"));
        main(() -> Phone.service.onUnbind(null));
        until("it stops", () -> asked.contains("play [false]"));
        must(window() == null && LooterService.on == null && Fingers.stopped, "nothing is left");
        must(bridge.picture() == null && !bridge.front() && bridge.over() == null && bridge.covered(5, 5) && !bridge.tap(5, 5, 50) && bridge.touched() == 0 && bridge.density() == 1, "Python can go on asking");
        bridge.show("", false);
        bridge.awake(false);
        until("its threads end", () -> Thread.getAllStackTraces().keySet().stream().noneMatch(t -> t.getName().equals("fingers")));
        on();
        until("the bar again", () -> bar().width() > 10);
        shot();
        must(log().contains("switched off"), "in the log");
    }

    /** Somebody switches it on and off again within seconds. Android takes its right to a bar away first, and only tells it so a moment later. */
    static void switchedOffAtOnce() {
        ready();
        Phone.front(OTHER);
        until("only a dot", () -> bar().width() <= 1);
        Phone.leaving = true;
        Phone.front(GAME);
        until("the game is in front again", () -> LooterService.on.settled());
        quiet(1500);
        must(window() == null && !bridge.covered(Phone.wide - 20, Phone.high / 4), "there is no bar then");
        Phone.leaving = false;
        until("it comes up as soon as it may", () -> window() != null && bar().width() > 10);
        Phone.front(OTHER);
        until("only a dot again", () -> bar().width() <= 1);
        Phone.leaving = true;
        Phone.front(GAME);
        quiet(1500);
        main(() -> Phone.service.onUnbind(null));
        on();                                                   // this time Android has changed its mind before the app hears of it
        quiet(1500);
        main(() -> Phone.service.onUnbind(null));
        Phone.leaving = false;
        on();
        until("the bar again", () -> bar().width() > 10);
        shot();
        bar("START");
        until("it plays", () -> asked.contains("play [true]"));
    }

    /** In the middle of a night you look at something else and come back. The game may even have been opened anew. */
    static void youLookElsewhere() {
        ready();
        bar("START");
        until("it plays", () -> !Fingers.stopped && see(window().root, "Wave 1 of 15") != null);
        bridge.awake(true);
        int keep = WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON, through = WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE, had = Phone.pictures.size();
        Phone.finger(1100, 1075);
        Phone.front(OTHER);
        must(!bridge.front() && bridge.picture() == null && bridge.covered(500, 600) && Phone.pictures.size() == had, "none of it is for the other app");
        until("only a dot over it", () -> bar().width() <= 1 && (window().now.flags & (keep | through)) == through);
        long came = Phone.now();
        Phone.front(GAME);
        until("the bar is back as it was", () -> bar().width() > 10 && button(window().root, "STOP") != null && see(window().root, "Wave 1 of 15") != null
                && (window().now.flags & (keep | through)) == keep);
        shot();
        must(Phone.pictures.get(had) - came >= 1200, "the other app can still be seen");
        must(goes(() -> bridge.tap(500, 600, 60)) && !asked.contains("play [false]"), "it goes on by itself");
    }

    static void heldUp() {
        ready();
        Brain.play(true);
        until("it plays", () -> asked.contains("play [true]") && Brain.playing);
        new android.os.Handler(Looper.getMainLooper()).post(() -> Phone.sleep(4200));
        Phone.sleep(3900);
        must(!bridge.tap(500, 600, 60), "no tap while STOP doesn't work");
        until("it notices", () -> asked.contains("wrong [the phone held the app up]") && log().matches("(?s).*the phone held this app up for ([4-9]|\\d\\d) seconds.*"));
        Phone.sleep(200);
        must(!bridge.tap(500, 600, 60), "not before it has seen what is there now");
        shot();
        must(goes(() -> bridge.tap(500, 600, 60)), "then it goes on");
    }

    /** You do something else, and it waits until you are back. Nothing gets lost then, so nobody has to hear of it. */
    static void heldUpWhileYouAreAway() {
        ready();
        Brain.play(true);
        until("it plays", () -> asked.contains("play [true]") && Brain.playing);
        Phone.finger(500, 600);
        Phone.front(OTHER);
        until("the game is away", () -> log().contains("something else is in front: another app"));
        busy(4200);
        until("the log says it", () -> log().contains("the phone held this app up for "));
        quiet(300);
        must(!asked.contains("wrong [the phone held the app up]"), "that is no problem: " + asked);
        Phone.front(GAME);
        until("it has seen that the game is back", () -> LooterService.on.settled());
        LooterService.opens = 1000;
        Phone.front(OTHER);
        until("now it has gone away by itself", () -> log().contains("something else has come to the front by itself: another app"));
        busy(4200);                                                             // and it can't open the game again
        until("that is one", () -> asked.contains("wrong [the phone held the app up]"));
    }

    static void closedWhilePlaying() {
        Phone.prefs.put("playing", true);
        Phone.ends.add(new ApplicationExitInfo(ApplicationExitInfo.REASON_LOW_MEMORY, 77, null));
        open();
        until("it tells", () -> asked.contains("wrong [the app was closed while it played: too little memory]"));
        must(log().matches("(?s).* \\d+ s ago Android closed this app while it played: too little memory.*") && !App.kept().getBoolean("playing", true), "in the log");
        asked.clear();
        open();
        quiet(300);
        must(asked.isEmpty(), "but only once: " + asked);
    }

    /** Nobody is there: Android has closed the app in the middle of a night, and opens it again by itself. */
    static void goesOnByItself() {
        Phone.prefs.put("playing", true);
        Phone.ends.add(new ApplicationExitInfo(ApplicationExitInfo.REASON_LOW_MEMORY, System.currentTimeMillis() - 3000, null));
        open();
        on();
        Phone.front(GAME);
        until("the screen stays on until Python is there", () -> window() != null && (window().now.flags & WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) != 0);
        must(!Brain.ready && asked.isEmpty(), "that was too late: " + asked);
        loaded.countDown();
        until("it plays again", () -> asked.contains("play [true]") && Brain.playing && !Fingers.stopped);
        must(asked.indexOf("again []") == asked.indexOf("play [true]") - 1, "and counts on: " + asked);
        until("the bar says so", () -> see(window().root, "STOP") != null);
        must(App.kept().getBoolean("playing", false) && log().contains("it was playing, so it goes on") && goes(() -> bridge.tap(500, 600, 60)), "also the next time");
        main(() -> Phone.service.onUnbind(null));
        until("it stops", () -> asked.contains("play [false]"));
        asked.clear();
        on();
        quiet(600);
        must(!asked.contains("play [true]") && (window().now.flags & WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) == 0, "only once: " + asked);
    }

    /** Android can have closed Roblox as well by then, or something has come up, or the screen went dark. Only the log can tell that in the morning. */
    static void theGameIsAwayWhenItIsBack() {
        LooterService.opens = LooterService.first = 1000;
        Phone.front("com.sec.android.app.launcher");
        Phone.prefs.put("playing", true);
        Phone.ends.add(new ApplicationExitInfo(ApplicationExitInfo.REASON_LOW_MEMORY, System.currentTimeMillis() - 3000, null));
        open();
        on();
        until("the log says what is there instead", () -> log().contains("but the game isn't in front: the home screen, kind 1, "));
        must(log().matches("(?s).*it was playing, so it goes on\\R\\S+ \\S+  now: switched on.* MB free.*"), "and how the phone is: " + log());
        until("it waits for the game", () -> asked.contains("play [true]") && Brain.playing);
        Phone.sleep(3000);
        must(log().split("but the game isn't in front", -1).length == 2, "only once: " + log());
        must(Phone.opened.isEmpty(), "you may have opened that yourself before: " + Phone.opened.size());
        Phone.front(GAME);
        until("it goes on", bridge::front);
    }

    /** Short of memory, Android can close it once more before it is switched on again. */
    static void closedTwiceInARow() {
        long now = System.currentTimeMillis();
        Phone.prefs.put("playing", true);
        Phone.ends.add(new ApplicationExitInfo(ApplicationExitInfo.REASON_LOW_MEMORY, now - 9000, null));
        open();
        must(!App.kept().getBoolean("playing", true), "it doesn't play yet");
        Phone.ends.add(0, new ApplicationExitInfo(ApplicationExitInfo.REASON_LOW_MEMORY, now - 2000, null));
        open();
        on();
        until("it plays again", () -> asked.contains("play [true]") && Brain.playing);
    }

    /** But not if the second time was you, nor after five minutes, and never after STOP. */
    static void theSecondTimeWasYou() {
        long now = System.currentTimeMillis();
        for (ApplicationExitInfo one : new ApplicationExitInfo[] {new ApplicationExitInfo(ApplicationExitInfo.REASON_USER_REQUESTED, now - 2000, null),
                new ApplicationExitInfo(ApplicationExitInfo.REASON_LOW_MEMORY, now + 1, null)}) {
            boolean you = one.getReason() == ApplicationExitInfo.REASON_USER_REQUESTED;
            Phone.prefs.put("playing", true);
            Phone.prefs.put("ended", 0L);
            Phone.ends.clear();
            Phone.ends.add(new ApplicationExitInfo(ApplicationExitInfo.REASON_LOW_MEMORY, now - (you ? 9000 : 6 * 60_000), null));
            open();
            Phone.ends.add(0, one);
            open();
            must(!App.goesOn(), you ? "you have closed it" : "nobody was there for five minutes");
        }
        Phone.prefs.put("playing", true);
        Phone.ends.add(0, new ApplicationExitInfo(ApplicationExitInfo.REASON_LOW_MEMORY, now + 2, null));
        open();
        on();
        until("it plays again", () -> asked.contains("play [true]") && Brain.playing);
        main(() -> Brain.play(false));
        until("you have pressed STOP", () -> !Brain.playing);
        Phone.ends.add(0, new ApplicationExitInfo(ApplicationExitInfo.REASON_LOW_MEMORY, now + 3, null));
        open();
        must(!App.goesOn(), "it was you who stopped it");
    }

    /** What the player has done himself, or what was long ago, starts nothing. */
    static void waitsAfterYouClosedIt() {
        long now = System.currentTimeMillis();
        for (ApplicationExitInfo one : new ApplicationExitInfo[] {new ApplicationExitInfo(ApplicationExitInfo.REASON_USER_REQUESTED, now - 3000, null),
                new ApplicationExitInfo(16, now - 2000, null), new ApplicationExitInfo(ApplicationExitInfo.REASON_CRASH_NATIVE, now - 31 * 60_000, null)}) {
            Phone.prefs.clear();
            Phone.prefs.put("playing", true);
            Phone.ends.clear();
            Phone.ends.add(one);
            open();
            must(!App.goesOn(), "it would go on after " + one.getReason());
        }
        Phone.prefs.put("playing", false);
        Phone.prefs.put("ended", 0L);
        Phone.ends.clear();
        Phone.ends.add(new ApplicationExitInfo(ApplicationExitInfo.REASON_LOW_MEMORY, now - 1000, null));
        open();
        must(!App.goesOn(), "it wasn't playing");
        Phone.prefs.put("playing", true);
        Phone.prefs.put("ended", 0L);
        Phone.ends.clear();
        Phone.ends.add(new ApplicationExitInfo(ApplicationExitInfo.REASON_CRASH_NATIVE, System.currentTimeMillis() - 5 * 60_000 + 500, null));
        open();                                                                 // its page was opened in time,
        Phone.sleep(600);
        on();                                                                   // and it is switched on too late
        quiet(300);
        must(!asked.contains("play [true]"), "it began long after that: " + asked);
    }

    /** OpenCV and Python can end the app without a word. Android keeps where that was. */
    static void crashedOutsideOfJava() {
        byte[] frame = join(field(1, 0x1f2a40), field(4, "cv::Something::run()"), field(6, "/data/app/x/lib/arm64/cv2.so"));
        byte[] other = field(16, join(field(1, 7), field(2, join(field(2, "main"), field(4, join(field(1, 1), field(4, "poll")))))));
        byte[] stone = join(field(6, 1234), field(10, join(field(1, 11), field(2, "SIGSEGV"), field(4, "SEGV_MAPERR"))), other,
                field(16, join(field(1, 1234), field(2, join(field(2, "looter"), field(3, new byte[300]), field(4, frame))))));
        Phone.prefs.put("playing", true);
        Phone.ends.add(new ApplicationExitInfo(ApplicationExitInfo.REASON_CRASH_NATIVE, 77, "crash", stone));
        open();
        must(log().contains("while it played: a crash (crash)\nSIGSEGV SEGV_MAPERR , in looter\n  cv2.so 1f2a40 cv::Something::run()\n") && !log().contains("poll"), "where it was");
        until("it tells", () -> asked.contains("wrong [the app was closed while it played: a crash (crash)]"));
    }

    static void didNotAnswer() {
        String text = "----- pid 1 -----\nand much more\n\"Signal Catcher\" daemon prio=10\n\"main\" prio=5 tid=1 Blocked\n  at fntd.looter.Bar.place(Bar.java:1)\n";
        Phone.ends.add(new ApplicationExitInfo(6, 77, "input dispatching timed out", text.getBytes(StandardCharsets.UTF_8)));
        open();
        must(log().contains("it didn't answer any more (input dispatching timed out)\n\"main\" prio=5 tid=1 Blocked\n  at fntd.looter.Bar.place(") && !log().contains("Catcher"), "what it did");
    }

    static void brokenTrace() {
        Phone.ends.add(new ApplicationExitInfo(ApplicationExitInfo.REASON_CRASH_NATIVE, 77, null, new byte[] {(byte) 0x82, (byte) 0x81}));
        open();
        must(log().contains("closed this app: a crash\nits trace can't be read"), "it goes on all the same");
    }

    /** One field of a protobuf message: a number, a text, or another message. */
    private static byte[] field(int number, Object value) {
        java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream();
        byte[] many = value instanceof byte[] ? (byte[]) value : value instanceof String ? ((String) value).getBytes(StandardCharsets.UTF_8) : null;
        varint(out, (long) number << 3 | (many == null ? 0 : 2));
        varint(out, many == null ? ((Number) value).longValue() : many.length);
        if (many != null) out.writeBytes(many);
        return out.toByteArray();
    }

    private static void varint(java.io.ByteArrayOutputStream out, long value) {
        for (; value > 127; value >>>= 7) out.write((int) (value & 127 | 128));
        out.write((int) value);
    }

    private static byte[] join(byte[]... all) {
        java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream();
        for (byte[] one : all) out.writeBytes(one);
        return out.toByteArray();
    }

    /** When no bar comes, a report has to tell whether the game was ever found, and what the phone lets the app do. */
    static void whatIsAllowed() {
        ready();
        must(log().split("Roblox is in front", -1).length == 2, "found once, also while it doesn't play");
        Phone.saves = true;
        must(bridge.log().endsWith("\nnow: switched on, with battery limits, power saving, heat 0, 2048 MB free"), bridge.log());
        Phone.front(OTHER);
        Phone.sleep(1500);
        Phone.front(GAME);
        Phone.sleep(1500);
        must(log().split("Roblox is in front", -1).length == 2 && !log().contains("something else"), "but not each time");
    }

    static void notInFront() {
        Phone.frontRefused = true;
        ready();
        shot();
        must(log().contains("it can't stay in front"), "it works all the same");
    }

    static void aMistake() throws Exception {
        CountDownLatch closed = new CountDownLatch(1);
        Thread.setDefaultUncaughtExceptionHandler((thread, mistake) -> closed.countDown());                  // Android's own
        open();
        new android.os.Handler(Looper.getMainLooper()).post(() -> {
            throw new IllegalStateException("something new");
        });
        must(closed.await(20, TimeUnit.SECONDS), "Android closes the app after that, else it would hang");
        must(log().contains("a mistake on main closes the app: java.lang.IllegalStateException: something new"), "in the log");
        Phone.crash = null;
    }

    static void theLog() throws Exception {
        open();
        String words = " with a few more words in it".repeat(20);
        for (int i = 0; i < 3_000; i++) Notes.add("line " + i + words);
        long size = new File(Phone.files, "log.txt").length();
        must(size < 1_100_000 && size > 400_000, "how long it is: " + size);
        String end = Notes.end(2000);
        must(end.length() <= 2000 && end.matches("(?s)\\d\\d-\\d\\d .*line 2999" + words + "\n"), "whole lines: " + end);
    }

    // ---- Python doesn't run there
    static Map<String, String> got = new ConcurrentHashMap<>();
    static volatile int answers = 204;

    static HttpServer server(Map<String, byte[]> files) throws Exception {
        HttpServer s = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        s.createContext("/", e -> {
            if (e.getRequestMethod().equals("POST")) got.put("report", new String(e.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
            got.put("agent", String.valueOf(e.getRequestHeaders().getFirst("User-Agent")));
            byte[] file = files.get(e.getRequestURI().getPath().substring(1));
            if (e.getRequestMethod().equals("POST")) e.sendResponseHeaders(answers, -1);
            else if (file == null) e.sendResponseHeaders(404, -1);
            else {
                e.sendResponseHeaders(200, file.length);
                e.getResponseBody().write(file);
            }
            e.close();
        });
        s.start();
        return s;
    }

    static void noPython() throws Exception {
        Python.broken = new UnsatisfiedLinkError("dlopen failed: empty/missing DT_HASH");
        Sender.to = "http://127.0.0.1:" + server(Map.of()).getAddress().getPort() + "/";
        open();
        on();
        Phone.front(GAME);
        until("the bar says so", () -> see(window().root, "can't run it") != null);
        must(see(window().root, "START") == null, "nothing to press there");
        reportsItself("dlopen failed");
    }

    /** Otherwise it would crash again and again, and nobody could do anything about it. */
    static void crashedWhileLoading() throws Exception {
        Phone.prefs.put("loading", true);
        Phone.ends.add(new ApplicationExitInfo(ApplicationExitInfo.REASON_CRASH_NATIVE, 5, "signal 4"));
        Sender.to = "http://127.0.0.1:" + server(Map.of()).getAddress().getPort() + "/";
        open();
        reportsItself("it crashed while it was loading");
        must(!Python.isStarted() && !App.kept().getBoolean("loading", true), "it tries again the next time");
    }

    private static void reportsItself(String why) {
        page();
        until("the page says so", () -> see(page.root, "This phone can't run it yet: " + why) != null);
        press("Send a report");
        until("it is sent", () -> see(page.root, "Sent. Thank you!") != null);
        String r = got.get("report");
        must(r.contains("name=\"what\"\r\n\r\nsent by hand: " + why) && r.contains("name=\"about\"\r\n\r\nAndroid app 0.5, samsung SM-A556B, Android 17 (36), 2340 x 1080 at 450, 8192 MB, pages of 4 KB, Roblox 2.700\r\n")
                && r.contains("name=\"log\"; filename=\"log\"\r\n\r\n") && r.contains("==== opened") && r.endsWith("--\r\n"), "what is in it: " + r);
        must(got.get("agent").equals("fntd-looter"), "it doesn't say more about the phone than the text does");
        answers = 429;
        press("Send a report");
        until("it says that there were too many", () -> see(page.root, "Too many at once. Try it again in a minute.") != null);
        answers = 500;
        press("Send a report");
        until("it says that it was lost", () -> see(page.root, "It couldn't be sent. Is the phone online?") != null);
    }

    static boolean fails;

    /** A mistake in the macro while it puts a report together: that one has to go out all the more. */
    static void aReportThatFails() throws Exception {
        fails = true;
        Sender.to = "http://127.0.0.1:" + server(Map.of()).getAddress().getPort() + "/";
        open();
        page();
        shows("Difficulty");
        press("Send a report");
        until("it says how that went", () -> see(page.root, "Sent. Thank you!") != null || see(page.root, "It couldn't be sent") != null);
        must(got.get("report") != null, "nothing has arrived, and the page says: " + (see(page.root, "Is the phone online") != null ? "It couldn't be sent. Is the phone online?" : "?"));
        must(got.get("report").contains("sent by hand: ") && got.get("report").contains("too many values to unpack"), got.get("report"));
    }

    // ---- the page
    /** Then a report can take a minute, and be lost after all. Nothing else waits for it. */
    static void badConnection() {
        ready();
        page();
        shows("Difficulty");
        sending = new CountDownLatch(1);
        press("Send a report");
        until("it is on its way", () -> asked.contains("report [sent by hand]") && see(page.root, "Sending") != null);
        bar("START");
        until("START works", () -> asked.contains("play [true]"));
        choose("Difficulty", "Hard", "change [level, \"Hard\"]");
        bar("STOP");
        until("STOP works", () -> asked.contains("play [false]"));
        press("Send a report");
        quiet(100);
        must(asked.stream().filter(a -> a.startsWith("report")).count() == 1 && see(page.root, "Sending") != null, "it is still on its way, and only once");
        sending.countDown();
        until("it says that it was lost", () -> see(page.root, "It couldn't be sent. Is the phone online?") != null);
        went = "too many";
        press("Send a report");
        until("it doesn't ask for the connection when there were only too many", () -> see(page.root, "Too many at once. Try it again in a minute.") != null);
        sending = null;
        press("Send a report");
        until("the next one arrives", () -> see(page.root, "Sent. Thank you!") != null);
    }

    /** Until it is set up, that comes first. After that only what you need for each night stands there: players found it crowded. */
    static void thePage() {
        open();
        page();
        shows("Difficulty");
        must(see(page.root, "Set it up") != null && see(page.root, "It will play") == null, "it can't play yet");
        must(see(page.root, "not Tap to Move") != null, "with that a tap on the floor makes you walk there");
        must(see(page.root, "screen timeout to 10 minutes") != null, "in the dark it can't go on after the phone has closed it");
        must(see(page.root, "A win pays 100 tokens") != null, "what that night pays");
        press("Open Accessibility");
        press("Open App info");
        press("Let it run");
        press("Open Roblox");
        must(Phone.opened.stream().map(i -> i.action).toList().equals(List.of("ACCESSIBILITY_SETTINGS", "APPLICATION_DETAILS_SETTINGS", "REQUEST_IGNORE_BATTERY_OPTIMIZATIONS", "open " + GAME)), "" + Phone.opened);
        must(Phone.opened.get(1).extras.get("uId").equals(10234) && Phone.opened.get(1).data.toString().equals("package:fntd.looter"), "without that number there is no Allow restricted settings");
        must(button(page.root, "Turn off") == null && button(page.root, "Turn on") == null, "that is for later");
        on();
        Phone.battery = true;
        until("both are done", () -> see(page.root, "\u2713 It is switched on") != null && see(page.root, "\u2713 It may run") != null);
        must(button(page.root, "Open Accessibility") == null && see(page.root, "Restricted setting") == null && button(page.root, "Let it run") == null, "nothing left to do there");
        until1("how it goes", "It will play Game 1, Night 1 on Easy.\nNights won: 3, lost: 1");
        must(see(page.root, "Can't see the money. Move it away.") != null, "what was wrong, and what to do about it");
        must(see(page.root, "Endless runs") == null, "there was none yet");
        endless = 2;
        until("how far they went", () -> see(page.root, "Endless runs: 2, the best until wave 151") != null);

        until("it asks for it", () -> see(page.root, "Please say yes or no to problem reports") != null);
        press("Got it");
        until("what you have read is gone", () -> see(page.root, "Tap to Move") == null);
        must(see(page.root, "Set it up") != null, "it still wants to know something");
        press("Yes");
        until("yes, and that was all", () -> asked.contains("change [reports, true]") && see(page.root, "Set it up") == null && button(page.root, "Yes") == null);
        until("no more of that", () -> see(page.root, "Please say yes or no") == null);
        must(see(page.root, "\u2713") == null && see(page.root, "It is turned on") != null && button(page.root, "Turn off") != null, "only whether it is on");
        for (String rare : new String[] {"unit slots", "Upgrade units", "Preferred placement", "Reconnect", "Walk to the elevator", "Which elevator", "Naughty", "Souls",
                "Share the log", "==== opened"}) must(see(page.root, rare) == null, rare + " belongs on another page");
        choose("Night", "3", "change [night, 3]");
        choose("Difficulty", "Hard", "change [level, \"Hard\"]");
        press("Send a report");
        until("it is sent", () -> asked.contains("report [sent by hand]") && see(page.root, "Sent. Thank you!") != null);

        main(() -> Phone.service.onUnbind(null));
        until("that step is back when the phone has switched it off", () -> see(page.root, "Set it up") != null && button(page.root, "Open Accessibility") != null);
        must(see(page.root, "Tap to Move") == null && button(page.root, "Yes") == null, "but not what you have read and answered");
        main(page::leave);
        quiet(0);
        int many = asked.size();
        quiet(1500);
        must(asked.size() == many, "it asks nothing while nobody looks");
    }

    /** Whoever says no isn't asked again either, and what was read once stays away the next time. */
    static void setUpOnlyOnce() throws Exception {
        settings.put("reports", false);
        Phone.battery = true;
        open();
        on();
        page();
        until("only that is left", () -> button(page.root, "Got it") != null && button(page.root, "Yes") == null);
        press("Got it");
        until("nothing is left", () -> see(page.root, "Set it up") == null);
        main(page::leave);
        page();
        shows("Difficulty");
        must(see(page.root, "Set it up") == null, "the next time it isn't there");
    }

    /** The other page opens from the first one, and that one knows what has changed there. */
    static void theOtherPage() throws Exception {
        settings.put("elevator", false);
        open();
        on();
        page();
        shows("Difficulty");
        until("it doesn't do that by itself", () -> see(page.root, "then walk into an elevator") != null);
        must(see(page.root, "nchant") == null, "the game does that itself");
        press("Settings");
        must(Phone.opened.stream().map(i -> i.kind).toList().equals(List.of(SettingsPage.class)), "" + Phone.opened);
        Page first = page;
        main(first::leave);
        settingsPage();
        flip("Walk to the elevator", "change [elevator, true]");
        main(page::leave);
        press("Back");
        must(page.finished, "then the first page is there again");
        page = first;
        main(first::back);
        until("the first page knows", () -> see(page.root, "goes to an elevator by itself") != null && see(page.root, "then walk into an elevator") == null);
    }

    static void theSettings() throws Exception {
        settings.put("elevator", false).put("reports", JSONObject.NULL);
        open();
        settingsPage();
        must(!isOn("Walk to the elevator") && see(page.root, "Which elevator") == null, "you walk there yourself, so it doesn't matter which");
        flip("Walk to the elevator", "change [elevator, true]");
        choose("Which elevator", "Christmas Endless", "change [lift, \"christmas endless\"]");
        choose("Which elevator", "Last played", "change [lift, \"\"]");
        flip("Walk to the elevator", "change [elevator, false]");
        until("it is gone again", () -> see(page.root, "Which elevator") == null);
        must(isOn("Upgrade units") && isOn("1.5x speed") && isOn("Reconnect") && !isOn("Vote Naughty") && !isOn("Problem reports"), "how they are at first");
        flip("Upgrade units", "change [upgrade, false]");
        flip("1.5x speed", "change [speed, false]");
        choose("Preferred placement", "Exit", "change [place, \"end\"]");
        choose("Preferred placement", "Entrance", "change [place, \"start\"]");
        choose("Preferred placement", "Automatic", "change [place, \"\"]");
        flip("Reconnect", "change [reconnect, false]");
        flip("Vote Naughty", "change [naughty, true]");
        flip("Problem reports", "change [reports, true]");
        flip("Problem reports", "change [reports, false]");
        choose("Sell everything at wave", "Never", "change [endless_end, 0]");
        must(see(page.root, "not Tap to Move") != null, "what to know can be read here again");
        until("the log", () -> see(page.root, "==== opened") != null);
        press("Share the log");
        Intent last = Phone.opened.get(Phone.opened.size() - 1);
        must(last.action.equals("SEND") && last.getStringExtra(Intent.EXTRA_TEXT).contains("samsung SM-A556B") && last.getStringExtra(Intent.EXTRA_TEXT).contains("==== opened"), "the log");
        long changes = asked.stream().filter(a -> a.startsWith("change")).count();
        quiet(1500);
        must(asked.stream().filter(a -> a.startsWith("change")).count() == changes, "what it shows by itself changes nothing");
    }

    /** All of them is the norm. Who doesn't want that sees a button for each. */
    static void theSlots() {
        open();
        settingsPage();
        must(isOn("All unit slots") && see(page.root, "Units on nights") == null && see(page.root, "Units on Endless") == null, "nothing to choose");
        main(see(page.root, "All unit slots")::performClick);
        must(!isOn("All unit slots") && asked.stream().noneMatch(a -> a.startsWith("change")), "that alone takes none away");
        choose("Units on nights", "2", "change [slots, [\"1\",\"3\",\"4\",\"5\"]]");
        choose("Units on Endless", "6", "change [endless_slots, [\"1\",\"2\",\"3\",\"4\",\"5\",\"6\"]]");
        choose("Units on nights", "2", "change [slots, [\"1\",\"3\",\"4\",\"5\",\"2\"]]");
        must(see(page.root, "Units on nights") != null, "they don't go away under your finger");
        choose("Units on nights", "4", "change [slots, [\"1\",\"3\",\"5\",\"2\"]]");
        main(page::leave);
        page(new SettingsPage());
        until("the next time they are there at once", () -> see(page.root, "Units on nights") != null && !isOn("All unit slots"));
        main(see(page.root, "All unit slots")::performClick);
        until("all of them again", () -> asked.contains("change [slots, [\"1\",\"2\",\"3\",\"4\",\"5\"]]") && isOn("All unit slots") && see(page.root, "Units on nights") == null);
        must(settings.getJSONArray("endless_slots").toString().equals("[\"1\",\"2\",\"3\",\"4\",\"5\",\"6\"]"), "a sixth one stays, for those who have it: " + settings);
    }

    /** A tester took on for off: the phone's own colours had made what is on nearly as dark as the page. */
    static void switchesLookOnOrOff() {
        open();
        settingsPage();
        Switch one = (Switch) see(page.root, "All unit slots");
        for (boolean on : new boolean[]{true, false}) {
            main(() -> one.setChecked(on));
            for (int colour : new int[]{one.thumbNow(), one.trackNow()}) {
                must(contrast(colour, Page.BACK) >= 3, (on ? "on" : "off") + " is hard to see: " + Integer.toHexString(colour));
                must((colour & 255) - (colour >> 16 & 255) > 90 == on, "what is on is blue, and what is off is grey: " + on + " " + Integer.toHexString(colour));
            }
        }
    }

    /** How well one colour can be seen on another: 1 is not at all, 21 is black on white. */
    private static double contrast(int a, int b) {
        double x = light(a) + 0.05, y = light(b) + 0.05;
        return Math.max(x, y) / Math.min(x, y);
    }

    private static double light(int colour) {
        double sum = 0;
        for (int k = 0; k < 3; k++) {
            double c = (colour >> 16 - 8 * k & 255) / 255.0;
            sum += new double[]{0.2126, 0.7152, 0.0722}[k] * (c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4));
        }
        return sum;
    }

    private static void settingsPage() {
        page(new SettingsPage());
        shows("All unit slots");
    }

    private static boolean isOn(String title) {
        return ((Switch) see(page.root, title)).isChecked();
    }

    /** Presses that switch. */
    private static void flip(String title, String asks) {
        boolean was = isOn(title);
        main(see(page.root, title)::performClick);
        until(asks, () -> asked.contains(asks) && isOn(title) != was);
    }

    private static boolean until1(String what, String words) {
        until(what, () -> see(page.root, words) != null);
        return true;
    }

    /** The button in the row below that title. */
    private static void choose(String title, String button, String asks) {
        shows(title);                                           // some only come with the answer to the change before
        ViewGroup in = (ViewGroup) see(page.root, title).parent;
        int at = in.kids.indexOf(see(in, title)) + 1;
        TextView b = null;
        while (b == null) b = button(in.kids.get(at++), button);
        TextView it = b;
        boolean was = it.selected;
        main(it::performClick);
        until(asks, () -> asked.contains(asks) && it.selected != was);
    }

    /** It is in front then, and not the game. */
    static void thePageWhileItPlays() {
        runs = true;
        open();
        on();
        page();
        until("it says that nothing is played now", () -> see(page.root, "It only plays while the game is in front") != null && see(page.root, "STOP is on its bar") != null);
    }

    /** Android only offers "Allow restricted settings" after somebody has tapped the grey entry, so that has to come first. */
    static void greyUnderAccessibility() {
        open();
        page();
        must(see(page.root, "Restricted setting") != null, "it says what that is");
        String says = see(page.root, "Restricted setting").text.toString();
        must(says.contains("grey") && says.indexOf("Tap FNTD Looter 2 there all the same") >= 0
                && says.indexOf("Tap FNTD Looter 2 there all the same") < says.indexOf("Allow restricted settings"), "first the grey entry, then the menu: " + says);
        must(!says.contains("goes off again at once"), "only OnePlus, OPPO and realme do that: " + says);
        must(says.contains("at the bottom of that page"), "Xiaomi with Android 13 and some Samsungs have it there, and no three dots: " + says);
    }

    /** Some phones close it for good when you clear the recent apps. It is still switched on in the settings then, and only off and on brings it back. */
    static void closedByThePhone() {
        open();
        page();
        until("nothing is switched on yet", () -> see(page.root, "Switch it on under Accessibility") != null);
        Phone.enabled = "com.other/.Reader:fntd.looter/fntd.looter.LooterService";
        long since = Phone.now();
        View no = see(page.root, "Restricted setting");
        until("it says what to do", () -> see(page.root, "Switch it off there and on again") != null && see(page.root, "restart your phone") != null);
        must(Phone.now() - since > 2500, "a phone may need a moment to start it");
        must(no.getVisibility() == View.GONE && button(page.root, "Open Accessibility") != null, "and not what doesn't help");
        press("Open Roblox");
        must(Phone.did.stream().anyMatch(d -> d.startsWith("says: It isn't running")), "nobody waits for a bar that can't come: " + Phone.did);
        must(log().contains("switched on in the phone's settings, but it isn't running"), "in the log");
        on();
        until("it is back", () -> see(page.root, "\u2713 It is switched on") != null);
        must(see(page.root, "Autostart") == null, "only some phones have that");
    }

    /** Some phones switch it off by themselves, seconds after another app has come to the front. */
    static void switchedOffByThePhone() {
        open();
        page();
        until("the first time it says nothing about that", () -> see(page.root, "Switch it on under Accessibility") != null && see(page.root, "It was switched off at") == null);
        on();
        until("it is on", () -> see(page.root, "\u2713 It is switched on") != null);
        main(() -> Phone.service.onUnbind(null));
        until("it says when that was", () -> see(page.root, "It was switched off at") != null && see(page.root, "Switch it on under Accessibility") != null);
        must(see(page.root, "Phone Manager") == null, "only OnePlus, OPPO and realme have that");
        on();
        until("it is back", () -> see(page.root, "\u2713 It is switched on") != null && see(page.root, "It was switched off at") == null);
    }

    static void onASamsung() {
        open();
        page();
        must(see(page.root, "Touch protection") != null, "it can lock the game at night");
    }

    static void onAXiaomi() {
        open();
        page();
        must(see(page.root, "Touch protection") == null, "only a Samsung has that");
        press("Open Autostart");
        must(Phone.opened.get(0).action.equals("miui.intent.action.OP_AUTO_START"), "the phone's own page: " + Phone.opened);
        Phone.prefs.put("missing page", "miui.intent.action.OP_AUTO_START");
        press("Open Autostart");
        must(Phone.opened.get(1).action.equals("APPLICATION_DETAILS_SETTINGS"), "App info has it, too: " + Phone.opened);
    }

    static void onAOnePlus() {
        open();
        on();
        page();
        until("nothing is left of the first step", () -> see(page.root, "\u2713 It is switched on") != null);
        press("Open App info");
        must(Phone.opened.get(0).action.equals("APPLICATION_DETAILS_SETTINGS") && see(page.root, "auto launch") != null && see(page.root, "Autostart") == null, "" + Phone.opened);
        must(see(page.root, "Phone Manager") == null, "only if it was switched off");
        main(() -> Phone.service.onUnbind(null));
        until("it says where that phone lets it", () -> see(page.root, "It was switched off at") != null && see(page.root, "Block suspicious app activities") != null);
        must(see(page.root, "goes off again at once") != null, "with Android 15 some of them say nothing at all, and App info has no such entry");
    }

    static void onAnHonor() {
        open();
        page();
        must(see(page.root, "App launch") != null && see(page.root, "Autostart") == null, "what it is called on that phone");
        press("Open the settings");
        must(Phone.opened.get(0).action.equals("SETTINGS"), "" + Phone.opened);
    }

    static void onATecno() {
        open();
        page();
        must(see(page.root, "Autostart") != null && see(page.root, "App launch") == null, "what it is called on that phone");
        press("Open the settings");
        must(Phone.opened.get(0).action.equals("SETTINGS"), "" + Phone.opened);
    }

    static void missingPages() {
        open();
        page();
        for (String[] one : new String[][] {{"Open Accessibility", "ACCESSIBILITY_SETTINGS"}, {"Let it run", "REQUEST_IGNORE_BATTERY_OPTIMIZATIONS"}}) {
            Phone.prefs.put("missing page", one[1]);
            press(one[0]);
            must(Phone.did.get(Phone.did.size() - 1).startsWith("says: Your phone doesn't have that page"), "it says so: " + Phone.did);
        }
    }

    // ---- updates
    static final byte[] APK = new byte[300_000];

    /** version.json and the APK, as android/release.py puts them on GitHub. */
    static void published(int code, byte[] apk, byte[] announced) throws Exception {
        published(code, apk, announced, true);
    }

    static void published(int code, byte[] apk, byte[] announced, boolean page) throws Exception {
        for (int i = 0; i < APK.length; i++) APK[i] = (byte) (i * 7);
        StringBuilder sum = new StringBuilder();
        for (byte b : MessageDigest.getInstance("SHA-256").digest(announced)) sum.append(String.format("%02x", b));
        JSONObject v = new JSONObject().put("code", code).put("name", "0.6").put("size", announced.length).put("sha256", sum.toString()).put("news", "It turns better.");
        Updater.from = "http://127.0.0.1:" + server(Map.of("version.json", v.toString().getBytes(StandardCharsets.UTF_8), "FNTD-Looter-2.apk", apk)).getAddress().getPort() + "/";
        if (!page) return;
        open();
        page();
    }

    /** As long as nothing is published for phones, GitHub answers that there is no such page. */
    static void nothingPublished() throws Exception {
        Updater.from = "http://127.0.0.1:" + server(Map.of()).getAddress().getPort() + "/";
        open();
        on();
        page();
        until("it has looked", () -> log().contains("nothing is published for phones yet"));
        nothingNew();
        must(log().split("nothing is published", -1).length == 2, "it asks once an hour, not all the time");
        must(Brain.ready && see(page.root, "\u2713 It is switched on") != null, "the rest works");
    }

    static void newer() throws Exception {
        published(6, APK, APK);
        until("the page says so", () -> see(page.root, "Version 0.6 is there. It turns better.") != null && button(page.root, "Update") != null);
        on();
        until("Python is there", () -> Brain.ready);
        Phone.front(GAME);
        until("the bar says so, too", () -> see(window().root, "Update: see the app") != null);
        bar("START");
        until("not while it plays", () -> see(window().root, "Wave 1 of 15") != null);
        press("Update");
        until("it warns", () -> see(page.root, "an update ends that night") != null && button(page.root, "Update") != null);
        must(PackageInstaller.sessions.isEmpty() && Brain.playing, "it goes on playing");
        press("Update");
        until("Android asks", () -> Phone.opened.stream().anyMatch(i -> i.action.equals("install?")));
        must(Arrays.equals(PackageInstaller.given.apk.toByteArray(), APK), "it got the right one");
        must(see(page.root, "Your phone will ask") != null || until1("what comes now", "Your phone will ask whether to install it."), "it says what comes now");
        must(see(page.root, "The app closes then. Open it again afterwards.") != null, "and what comes after that");
        PackageInstaller.given.say(PackageInstaller.STATUS_FAILURE_ABORTED, "INSTALL_FAILED_ABORTED: User rejected permissions");
        until("you said no", () -> see(page.root, "The update wasn't installed.") != null && button(page.root, "Update") != null);
        must(got.get("agent").equals("fntd-looter"), "it doesn't tell GitHub which phone this is");
    }

    /** Most people only see the bar. */
    static void newerWithoutThePage() throws Exception {
        published(6, APK, APK, false);
        ready();
        until("the bar says so", () -> see(window().root, "Update: see the app") != null);
    }

    static void newerWhileItPlays() throws Exception {
        Brain.playing = true;
        published(6, APK, APK, false);
        ready();
        until("it looks all the same", () -> got.containsKey("agent"));
        quiet(300);
        must(see(window().root, "Update: see the app") == null, "but the bar has other things to say");
        bridge.show("", false);
        until("until it doesn't play any more", () -> see(window().root, "Update: see the app") != null);
    }

    /** Android's own window belongs to the page, it never comes up over the game. */
    static void newerButYouLeft() throws Exception {
        published(6, APK, APK);
        until("the page says so", () -> see(page.root, "Version 0.6") != null);
        main(() -> {
            button(page.root, "Update").performClick();
            page.leave();
        });
        until("it is there", () -> PackageInstaller.given != null);
        quiet(300);
        must(Phone.opened.isEmpty(), "nothing comes up");
        main(page::back);
        until("Android asks", () -> Phone.opened.size() == 1);
    }

    static void same() throws Exception {
        published(5, APK, APK);
        nothingNew();
    }

    static void older() throws Exception {
        published(4, APK, APK);
        nothingNew();
    }

    private static void nothingNew() {
        until("it has looked", () -> got.containsKey("agent"));
        quiet(1500);                                                            // the page is drawn once a second
        must(see(page.root, "Version 0.6") == null && button(page.root, "Update") == null, "nothing new");
    }

    static void wrongFile() throws Exception {
        byte[] other = APK.clone();
        for (int i = 0; i < other.length; i++) other[i] = (byte) (i * 7);
        other[1000]++;
        published(6, other, APK);
        until("the page says so", () -> see(page.root, "Version 0.6") != null);
        press("Update");
        until("it isn't used", () -> see(page.root, "isn't the update that was announced") != null);
        must(PackageInstaller.given == null && PackageInstaller.sessions.isEmpty(), "Android doesn't get it");
    }

    static void halfAFile() throws Exception {
        byte[] whole = new byte[APK.length];
        for (int i = 0; i < whole.length; i++) whole[i] = (byte) (i * 7);
        published(6, Arrays.copyOf(whole, 1000), APK);
        until("the page says so", () -> see(page.root, "Version 0.6") != null);
        press("Update");
        until("it isn't used", () -> see(page.root, "isn't the update that was announced") != null);
        must(PackageInstaller.given == null, "Android doesn't get it");
    }

    static void noInternet() throws Exception {
        published(6, APK, APK);
        until("the page says so", () -> see(page.root, "Version 0.6") != null);
        Updater.from = "http://127.0.0.1:9/";
        press("Update");
        until("it says so", () -> see(page.root, "The download stopped. Is the phone online?") != null && button(page.root, "Update") != null);
        must(PackageInstaller.sessions.isEmpty(), "nothing is left of it");
    }

    static void noRoom() throws Exception {
        PackageInstaller.free = 1000;
        published(6, APK, APK);
        until("the page says so", () -> see(page.root, "Version 0.6") != null);
        press("Update");
        until("it says so", () -> see(page.root, "There isn't enough room on your phone.") != null);
    }

    /** What is announced is the phones' app, and Android there takes none from this app. */
    static void updateOnAChromebook() throws Exception {
        Phone.chromebook = true;
        published(6, APK, APK);
        until("the page says so", () -> see(page.root, "Version 0.6") != null);
        press("Update");
        until("it says how to do it by hand", () -> see(page.root, "adb install -r") != null);
        must(Phone.opened.isEmpty() && PackageInstaller.given == null && PackageInstaller.sessions.isEmpty(), "and it neither downloads anything nor opens a page");
    }

    static void mayNotInstall() throws Exception {
        Phone.mayInstall = false;
        published(6, APK, APK);
        until("the page says so", () -> see(page.root, "Version 0.6") != null);
        press("Update");
        until("it says what to do", () -> see(page.root, "Allow FNTD Looter 2 to install apps") != null && see(page.root, "Unknown app blocked") != null);
        must(Phone.opened.get(0).action.equals("MANAGE_UNKNOWN_APP_SOURCES") && button(page.root, "Update") != null, "and opens the page for it");
        Phone.mayInstall = true;
        press("Update");
        until("Android asks", () -> Phone.opened.size() == 2);
        PackageInstaller.given.say(PackageInstaller.STATUS_FAILURE_ABORTED, "INSTALL_FAILED_VERIFICATION_FAILURE: Install not allowed");
        until("Play Protect", () -> see(page.root, "If that was Play Protect") != null && see(page.root, "If it has no such button") != null);
        PackageInstaller.given.more.put("android.content.pm.extra.DEVELOPER_VERIFICATION_FAILURE_REASON", 2);
        PackageInstaller.given.say(PackageInstaller.STATUS_FAILURE_ABORTED, "INSTALL_FAILED_VERIFICATION_FAILURE: Developer verification failed");
        until("Google's list of makers", () -> see(page.root, "registered with Google") != null && see(page.root, "Play Protect") == null);
        PackageInstaller.given.more.put("android.content.pm.extra.DEVELOPER_VERIFICATION_FAILURE_REASON", 1);
        PackageInstaller.given.say(PackageInstaller.STATUS_FAILURE_ABORTED, "INSTALL_FAILED_VERIFICATION_FAILURE: Verification cannot be completed because of unavailable network.");
        until("it only couldn't look that up", () -> see(page.root, "couldn't check who made the update") != null && see(page.root, "registered with Google") == null);
        PackageInstaller.given.more.clear();
        PackageInstaller.given.say(PackageInstaller.STATUS_FAILURE_CONFLICT, "INSTALL_FAILED_UPDATE_INCOMPATIBLE: signatures do not match");
        until("another key", () -> see(page.root, "Delete this app, and install it again") != null);
    }

    // ---- updates that don't go straight
    static final Map<String, byte[]> there = new ConcurrentHashMap<>();
    static final AtomicInteger apks = new AtomicInteger();

    static byte[] apk(int salt) {
        byte[] a = new byte[APK.length];
        for (int i = 0; i < a.length; i++) a[i] = (byte) (i * 7 + salt);
        return a;
    }

    static void put(int code, String name, byte[] apk) throws Exception {
        StringBuilder sum = new StringBuilder();
        for (byte b : MessageDigest.getInstance("SHA-256").digest(apk)) sum.append(String.format("%02x", b));
        there.put("version.json", new JSONObject().put("code", code).put("name", name).put("size", apk.length).put("sha256", sum.toString()).put("news", "News of " + name + ".").toString().getBytes(StandardCharsets.UTF_8));
        there.put("FNTD-Looter-2.apk", apk);
    }

    static volatile long slow;                                                  // ms until the internet answers

    private static void serve() throws Exception {
        HttpServer s = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        s.createContext("/", e -> {
            String path = e.getRequestURI().getPath().substring(1);
            if (slow > 0) Phone.sleep(slow);
            if (path.endsWith(".apk")) apks.incrementAndGet();
            byte[] file = there.get(path);
            if (file == null) e.sendResponseHeaders(404, -1);
            else {
                e.sendResponseHeaders(200, file.length);
                e.getResponseBody().write(file);
            }
            e.close();
        });
        s.start();
        Updater.from = "http://127.0.0.1:" + s.getAddress().getPort() + "/";
    }

    /** The line under the title. The log further down has much of it, too, but in small letters. */
    static String news() {
        View line = ((ViewGroup) see(page.root, "Plays nights and Endless of Five Nights TD Legacy by itself.").parent).kids.get(2);
        return line.getVisibility() == View.VISIBLE ? ((TextView) line).text.toString() : "";
    }

    static int asked() {
        return (int) Phone.opened.stream().filter(i -> i.action.equals("install?")).count();
    }

    static void begin(boolean service) throws Exception {
        put(6, "0.6", apk(0));
        serve();
        open();
        page();
        if (service) on();
        until("the page says so", () -> see(page.root, "Version 0.6") != null);
        if (service) until("Python is there", () -> Brain.ready);
    }

    static void askedAgain() throws Exception {
        begin(true);
        press("Update");
        until("Android asks", () -> asked() == 1);
        main(page::leave);
        Phone.sleep(700);
        main(page::back);
        quiet(700);
        must(asked() == 1, "not by itself: you may be saying no at this moment");
        press("Update");
        until("Android asks again", () -> asked() == 2);
        must(apks.get() == 1, "and it was not downloaded again: " + apks);
        PackageInstaller.given.say(PackageInstaller.STATUS_FAILURE_ABORTED, "INSTALL_FAILED_ABORTED: User rejected permissions");
        until("you said no", () -> see(page.root, "The update wasn't installed.") != null);
        press("Update");
        until("a new one after a no", () -> asked() == 3 && apks.get() == 2);
        PackageInstaller.sessions.clear();                                      // Android has thrown it away, after three days for example
        press("Update");
        until("a new one then, too", () -> asked() == 4 && apks.get() == 3);
    }

    static void publishedMeanwhile() throws Exception {
        begin(true);
        put(7, "0.7", apk(1));
        press("Update");
        until("Android asks", () -> asked() == 1);
        must(apks.get() == 1 && Arrays.equals(PackageInstaller.given.apk.toByteArray(), apk(1)), "it is the newest, and only that was downloaded");
    }

    static void wrongFileStays() throws Exception {
        begin(true);
        there.put("FNTD-Looter-2.apk", apk(1));
        press("Update");
        until("it isn't used", () -> news().contains("isn't the update that was announced"));
        Phone.sleep(3000);
        must(news().contains("isn't the update that was announced") && button(page.root, "Update") != null, "it stays there");
    }

    /** Many never press STOP, they just close the game. The bar isn't there then, so everything has to go from the page. */
    static void closedWithoutStop() throws Exception {
        put(5, "0.5", apk(0));
        serve();
        ready();
        bar("START");
        until("it plays", () -> Brain.playing);
        Phone.front(OTHER);                                                     // the night is over, and nobody comes back to the game
        put(6, "0.6", apk(1));
        java.lang.reflect.Field next = Updater.class.getDeclaredField("next");
        next.setAccessible(true);
        next.set(null, 0L);                                                     // an hour later
        page();
        until("the page says so", () -> news().startsWith("Version 0.6 is there.") && button(page.root, "Update") != null);
        press("Update");
        until("it warns first", () -> news().contains("an update ends that night"));
        press("Update");
        until("Android asks", () -> asked() == 1);
        must(!Brain.playing && !App.kept().getBoolean("playing", true), "it doesn't play any more, so nobody hears that something went wrong");
    }

    static void autoBlocker() throws Exception {
        begin(true);
        for (String what : new String[] {"INSTALL_FAILED_ABORTED: Self update is blocked by unknown source package", "INSTALL_FAILED_ABORTED: User rejected installing unknown source package"}) {
            int n = asked();
            press("Update");
            until("Android asks", () -> asked() == n + 1 && see(page.root, "Your phone will ask") != null);
            PackageInstaller.given.say(PackageInstaller.STATUS_FAILURE_ABORTED, what);
            until("it says who it was", () -> see(page.root, "Samsung's Auto Blocker has stopped the update.") != null);
        }
        PackageInstaller.given.say(PackageInstaller.STATUS_FAILURE_ABORTED, "INSTALL_FAILED_ABORTED: User rejected permissions");
        until("a no is a no", () -> see(page.root, "The update wasn't installed.") != null);
    }

    /** From the published 0.3, which played when you pressed Update. */
    static void updatedFromPublished() throws Exception {
        put(5, "0.5", apk(0));
        serve();
        Phone.prefs.put("loading", false);                                      // 0.3 writes that down, but not which version it is
        Phone.prefs.put("playing", true);
        Phone.ends.add(new ApplicationExitInfo(16, 77, "installPackageLI"));
        open();
        on();
        page();
        until("Python is there", () -> Brain.ready);
        quiet(2000);
        must(see(page.root, "This is version 0.5 now.") != null, "it says so");
        must(asked.stream().noneMatch(a -> a.startsWith("wrong")), "that is no problem to report: " + asked);
    }

    /** The very first time it is opened. */
    static void openedTheFirstTime() throws Exception {
        put(5, "0.5", apk(0));
        serve();
        open();
        on();
        page();
        until("Python is there", () -> Brain.ready);
        quiet(1500);
        must(see(page.root, "This is version") == null, "nothing about an update: " + news());
    }

    /** You hear of a new version and open the page, but it has looked for one a few minutes ago. */
    static void heardOfItToday() throws Exception {
        put(5, "0.5", apk(0));
        serve();
        open();
        page();
        Phone.sleep(2000);
        must(news().isEmpty(), "nothing new yet: " + news());
        main(page::leave);
        put(6, "0.6", apk(1));                                                  // now it is out
        twoMinutes();
        main(page::back);
        Phone.sleep(4000);
        must(news().startsWith("Version 0.6 is there.") && button(page.root, "Update") != null, "the page says so");
    }

    /** They pass for the updater. */
    private static void twoMinutes() throws Exception {
        for (String name : new String[] {"next", "looked"}) {
            java.lang.reflect.Field f = Updater.class.getDeclaredField(name);
            f.setAccessible(true);
            f.set(null, (long) f.get(null) - 120_000);
        }
    }

    /** You can only read it once you are back from the phone's settings, and that takes a while. */
    static void whatToDoStays() throws Exception {
        begin(true);
        Phone.mayInstall = false;
        press("Update");
        until("the phone's settings are open", () -> Phone.opened.size() == 1);
        main(page::leave);
        twoMinutes();
        main(page::back);
        Phone.sleep(3000);
        must(news().startsWith("Allow FNTD Looter 2 to install apps") && news().contains("Auto Blocker"), "it still says what to do: " + news());
        Phone.mayInstall = true;
        press("Update");
        until("Android asks", () -> asked() == 1);
        PackageInstaller.given.say(PackageInstaller.STATUS_FAILURE_ABORTED, "INSTALL_FAILED_ABORTED: Self update is blocked by unknown source package");
        until("it says who it was", () -> news().startsWith("Samsung's Auto Blocker has stopped the update."));
        main(page::leave);
        twoMinutes();
        put(7, "0.7", apk(1));
        main(page::back);
        until("but it says when there is an even newer one", () -> news().startsWith("Version 0.7 is there."));
    }

    /** The page has begun to look when you press Update, and the answer comes in after that. */
    static void theWarningStays() throws Exception {
        begin(true);
        Phone.front(GAME);
        bar("START");
        until("it plays", () -> Brain.playing);
        main(page::leave);
        twoMinutes();
        slow = 1500;
        main(page::back);
        Phone.sleep(300);
        press("Update");
        Phone.sleep(3500);
        must(Brain.playing && news().contains("an update ends that night"), "the next press ends the night, so that has to stand there: " + news());
    }

    /** Android's window comes as soon as the file is there. Behind it the page isn't drawn any more, and after it this app is gone. */
    static void saysWhatComesAfterTheUpdate() throws Exception {
        begin(true);
        slow = 1500;
        press("Update");
        until("it says so before that", () -> asked() == 0 && news().startsWith("Downloading") && news().contains("Open it again afterwards."));
        until("Android asks", () -> asked() == 1);
    }

    static void updated() throws Exception {
        put(5, "0.5", apk(0));
        serve();
        Phone.prefs.put("version", 4L);
        Phone.prefs.put("playing", true);
        Phone.ends.add(new ApplicationExitInfo(16, 77, "installPackageLI"));
        open();
        on();
        page();
        until("Python is there", () -> Brain.ready);
        until("the page is there", () -> see(page.root, "This is version 0.5 now.") != null);
        quiet(2000);
        must(see(page.root, "This is version 0.5 now.") != null && button(page.root, "Update") == null, "it says so");
        must(asked.stream().noneMatch(a -> a.startsWith("wrong")), "that is no problem to report: " + asked);
        must(Long.valueOf(5).equals(Phone.prefs.get("version")), "it knows this one now");
        must(log().contains("it is another version than before"), "in the log");
    }
}
